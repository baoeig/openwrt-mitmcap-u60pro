from __future__ import annotations

import gzip
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "luci-app-mitmcap" / "root" / "usr" / "libexec" / "mitmcap"))

import reloc  # noqa: E402


def uvarint(value: int) -> bytes:
    value &= (1 << 64) - 1
    out = bytearray()
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def varint_field(field_no: int, value: int) -> bytes:
    return uvarint(field_no << 3) + uvarint(value)


def bytes_field(field_no: int, wire_type: int, value: bytes) -> bytes:
    return uvarint((field_no << 3) | wire_type) + uvarint(len(value)) + value


def location(lat: float, lon: float, acc: int) -> bytes:
    return (
        varint_field(1, int(math.floor(lat * 1e8 + 0.5)))
        + varint_field(2, int(math.floor(lon * 1e8 + 0.5)))
        + varint_field(3, acc)
    )


def wifi_entry(mac: str, *locs: bytes) -> bytes:
    out = bytes_field(1, 2, mac.encode())
    for loc in locs:
        out += bytes_field(2, 2, loc)
    return out


def cell_entry(*locs: bytes) -> bytes:
    out = b""
    for loc in locs:
        out += bytes_field(5, 2, loc)
    return out


def payload(wifi: bytes | None = None, cell_a: bytes | None = None, cell_b: bytes | None = None) -> bytes:
    out = b""
    if wifi is not None:
        out += bytes_field(2, 2, wifi)
    if cell_a is not None:
        out += bytes_field(22, 2, cell_a)
    if cell_b is not None:
        out += bytes_field(24, 2, cell_b)
    return out


def frame(prefix: bytes = b"", body: bytes = b"", suffix: bytes = b"", header: bytes | None = None) -> bytes:
    if header is None:
        header = bytes(range(0xA0, 0xA8))
    return prefix + header + bytes([(len(body) >> 8) & 0xFF, len(body) & 0xFF]) + body + suffix


def signed(v: int) -> int:
    return v - (1 << 64) if v >= (1 << 63) else v


def decode_locations(body: bytes, offset: int = 0) -> tuple[list[tuple[float, float, int]], list[tuple[float, float, int]]]:
    length = (body[offset + 8] << 8) | body[offset + 9]
    fields = reloc._parse_protobuf(body[offset + 10 : offset + 10 + length])
    wifi_locs: list[tuple[float, float, int]] = []
    cell_locs: list[tuple[float, float, int]] = []

    def parse_loc(data: bytes) -> tuple[float, float, int]:
        values = {f.field_no: signed(f.num) for f in reloc._parse_protobuf(data) if f.wire_type == 0}
        return values[1] / 1e8, values[2] / 1e8, values[3]

    for field in fields:
        if field.wire_type != 2:
            continue
        if field.field_no == 2:
            for entry_field in reloc._parse_protobuf(field.value):
                if entry_field.field_no == 2 and entry_field.wire_type == 2:
                    wifi_locs.append(parse_loc(entry_field.value))
        elif field.field_no in (22, 24):
            for entry_field in reloc._parse_protobuf(field.value):
                if entry_field.field_no == 5 and entry_field.wire_type == 2:
                    cell_locs.append(parse_loc(entry_field.value))
    return wifi_locs, cell_locs


class RelocCoreTests(unittest.TestCase):
    def test_wifi_frame(self) -> None:
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(10.5, 20.25, 100)))
        input_frame = frame(body=body, suffix=b"TAIL")
        target = reloc.Target(22.544577, 113.94114, 25)
        out, stats, was_gzip = reloc.patch_reloc_response(input_frame, target)
        self.assertFalse(was_gzip)
        self.assertEqual((stats.locations, stats.wifi, stats.cell, stats.skipped), (1, 1, 0, 0))
        self.assertEqual(out[:8], input_frame[:8])
        self.assertTrue(out.endswith(b"TAIL"))
        self.assertIn(b"aa:bb:cc:dd:ee:ff", out)
        wifi_locs, _ = decode_locations(out)
        self.assertEqual(len(wifi_locs), 1)
        lat, lon, acc = wifi_locs[0]
        self.assertAlmostEqual(lat, target.latitude, places=7)
        self.assertAlmostEqual(lon, target.longitude, places=7)
        self.assertEqual(acc, target.accuracy)

    def test_cell_and_multi_locations_with_negative_target(self) -> None:
        body = payload(
            wifi_entry("11:22:33:44:55:66", location(1, 2, 10), location(3, 4, 20)),
            cell_entry(location(5, 6, 30)),
            cell_entry(location(7, 8, 40)),
        )
        target = reloc.Target(-33.8688, -70.6693, 30)
        out, stats, _ = reloc.patch_reloc_response(frame(body=body), target)
        self.assertEqual((stats.locations, stats.wifi, stats.cell, stats.skipped), (4, 1, 2, 0))
        wifi_locs, cell_locs = decode_locations(out)
        self.assertEqual((len(wifi_locs), len(cell_locs)), (2, 2))
        for lat, lon, acc in wifi_locs + cell_locs:
            self.assertAlmostEqual(lat, target.latitude, places=7)
            self.assertAlmostEqual(lon, target.longitude, places=7)
            self.assertEqual(acc, 30)

    def test_non_wifi_entry_is_not_patchable(self) -> None:
        entry = bytes_field(1, 2, b"not-a-mac") + bytes_field(2, 2, location(1, 2, 3))
        body = payload(wifi=entry)
        with self.assertRaises(reloc.RelocError):
            reloc.patch_reloc_response(frame(body=body), reloc.Target(22.5, 113.9, 25))

    def test_gzip_response_is_patched_and_decompressed(self) -> None:
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(10, 20, 50)))
        compressed = gzip.compress(frame(body=body))
        target = reloc.Target(37.7749, -122.4194, 15)
        out, stats, was_gzip = reloc.patch_reloc_response(compressed, target)
        self.assertTrue(was_gzip)
        self.assertFalse(reloc._is_gzip(out))
        self.assertEqual((stats.locations, stats.wifi), (1, 1))
        wifi_locs, _ = decode_locations(out)
        self.assertEqual(len(wifi_locs), 1)
        self.assertAlmostEqual(wifi_locs[0][0], target.latitude, places=7)
        self.assertAlmostEqual(wifi_locs[0][1], target.longitude, places=7)

    def test_prefixed_frame_offset(self) -> None:
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(10, 20, 50)))
        prefix = b"\x55\x66"
        input_frame = frame(prefix=prefix, body=body, suffix=b"\x77")
        target = reloc.Target(51.5074, -0.1278, 25)
        out, stats, _ = reloc.patch_reloc_response(input_frame, target)
        self.assertEqual(stats.locations, 1)
        self.assertTrue(out.startswith(prefix))
        self.assertTrue(out.endswith(b"\x77"))
        wifi_locs, _ = decode_locations(out, 2)
        self.assertEqual(len(wifi_locs), 1)
        self.assertAlmostEqual(wifi_locs[0][0], target.latitude, places=7)
        self.assertAlmostEqual(wifi_locs[0][1], target.longitude, places=7)

    def test_invalid_bodies(self) -> None:
        cases = [
            b"",
            b"short",
            b"this is definitely not a reloc frame at all, just some text",
            frame(body=bytes([0x08, 0x01, 0x10, 0x02])),
        ]
        for index, body in enumerate(cases):
            with self.subTest(index=index):
                with self.assertRaises(reloc.RelocError):
                    reloc.patch_reloc_response(body, reloc.Target(22.5, 113.9, 25))

    def test_jitter_target(self) -> None:
        base = reloc.Target(22.544577, 113.94114, 25, 50)
        out, dist = reloc.jitter_target(base, random.Random(7))
        self.assertGreater(dist, 0)
        self.assertLessEqual(dist, 50)
        self.assertNotEqual((out.latitude, out.longitude), (base.latitude, base.longitude))
        self.assertEqual(out.accuracy, 25)
        self.assertEqual(out.random_radius, 50)

        same, zero = reloc.jitter_target(reloc.Target(22.544577, 113.94114, 25, 0), random.Random(1))
        self.assertEqual(same, reloc.Target(22.544577, 113.94114, 25, 0))
        self.assertEqual(zero, 0.0)


class FakeHeaders(dict):
    pass


class FakeResponse:
    def __init__(self, content: bytes, status_code: int = 200, headers: dict | None = None) -> None:
        self.content = content
        self.raw_content = content
        self.status_code = status_code
        self.headers = FakeHeaders(headers or {})


class FakeRequest:
    def __init__(self, host: str, path: str, pretty_host: str | None = None) -> None:
        self.host = host
        self.pretty_host = host if pretty_host is None else pretty_host
        self.path = path


class FakeConn:
    def __init__(self, sni: str | None = None) -> None:
        self.sni = sni


class FakeFlow:
    def __init__(self, host: str, path: str, response: FakeResponse, pretty_host: str | None = None, sni: str | None = None) -> None:
        self.request = FakeRequest(host, path, pretty_host)
        self.response = response
        self.client_conn = FakeConn(sni)


class RelocAddonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.status_path = Path(self.tmp.name) / "reloc-status.json"
        self.target = reloc.Target(22.544577, 113.94114, 25)
        self.addon = reloc.Reloc(
            enabled=True,
            target=self.target,
            status_path=self.status_path,
            rng=random.Random(1),
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_matching_response_is_rewritten(self) -> None:
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(10, 20, 50)))
        original = frame(body=body)
        response = FakeResponse(original, headers={"content-encoding": "gzip"})
        flow = FakeFlow("gs-loc.apple.com", "/clls/wloc?foo=1", response)
        self.addon.response(flow)
        self.assertEqual(self.addon.rewrites, 1)
        self.assertEqual(self.addon.errors, 0)
        self.assertNotIn("content-encoding", response.headers)
        wifi_locs, _ = decode_locations(response.content)
        self.assertEqual(len(wifi_locs), 1)
        self.assertAlmostEqual(wifi_locs[0][0], self.target.latitude, places=7)
        self.assertTrue(self.status_path.exists())

    def test_other_host_or_path_or_status_is_untouched(self) -> None:
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(10, 20, 50)))
        original = frame(body=body)
        cases = [
            ("example.com", "/clls/wloc", 200),
            ("gs-loc.apple.com", "/other", 200),
            ("gs-loc.apple.com", "/clls/wloc", 404),
        ]
        for host, path, status in cases:
            with self.subTest(host=host, path=path, status=status):
                response = FakeResponse(original, status_code=status)
                flow = FakeFlow(host, path, response)
                self.addon.response(flow)
                self.assertEqual(response.content, original)
        self.assertEqual(self.addon.rewrites, 0)
        self.assertEqual(self.addon.errors, 0)

    def test_parse_failure_preserves_response(self) -> None:
        original = b"not a location frame"
        response = FakeResponse(original)
        flow = FakeFlow("gs-loc.apple.com", "/clls/wloc", response)
        self.addon.response(flow)
        self.assertEqual(response.content, original)
        self.assertEqual(self.addon.rewrites, 0)
        self.assertEqual(self.addon.errors, 1)

    def test_transparent_mode_matches_pretty_host(self) -> None:
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(10, 20, 50)))
        response = FakeResponse(frame(body=body))
        flow = FakeFlow("59.82.17.33", "/clls/wloc", response, pretty_host="gs-loc-cn.apple.com", sni="gs-loc-cn.apple.com")
        self.addon.response(flow)
        self.assertEqual(self.addon.rewrites, 1)
        self.assertEqual(self.addon.errors, 0)
        wifi_locs, _ = decode_locations(response.content)
        self.assertAlmostEqual(wifi_locs[0][0], self.target.latitude, places=7)
        self.assertAlmostEqual(wifi_locs[0][1], self.target.longitude, places=7)

    def test_transparent_mode_matches_sni_without_hostname_header(self) -> None:
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(10, 20, 50)))
        response = FakeResponse(frame(body=body))
        flow = FakeFlow("59.82.17.33", "/clls/wloc", response, pretty_host="59.82.17.33", sni="bluedot.is.autonavi.com")
        self.addon.response(flow)
        self.assertEqual(self.addon.rewrites, 1)
        self.assertEqual(self.addon.errors, 0)

    def test_already_target_location_is_not_an_error(self) -> None:
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(self.target.latitude, self.target.longitude, self.target.accuracy)))
        response = FakeResponse(frame(body=body))
        flow = FakeFlow("gs-loc.apple.com", "/clls/wloc", response)
        self.addon.response(flow)
        self.assertEqual(self.addon.rewrites, 1)
        self.assertEqual(self.addon.errors, 0)

    def test_disabled_addon_is_noop(self) -> None:
        addon = reloc.Reloc(enabled=False, target=self.target, status_path=self.status_path)
        body = payload(wifi_entry("aa:bb:cc:dd:ee:ff", location(10, 20, 50)))
        original = frame(body=body)
        response = FakeResponse(original)
        addon.response(FakeFlow("gs-loc.apple.com", "/clls/wloc", response))
        self.assertEqual(response.content, original)
        self.assertEqual(addon.rewrites, 0)

    def test_from_env(self) -> None:
        env = {
            "MITMCAP_RELOC_ENABLED": "1",
            "MITMCAP_RELOC_LAT": "22.5",
            "MITMCAP_RELOC_LON": "113.9",
            "MITMCAP_RELOC_ACC": "30",
            "MITMCAP_RELOC_RADIUS": "10",
        }
        addon = reloc.Reloc.from_env(env, status_path=self.status_path)
        self.assertTrue(addon.enabled)
        self.assertEqual(addon.target, reloc.Target(22.5, 113.9, 30, 10))

        invalid = reloc.Reloc.from_env({"MITMCAP_RELOC_ENABLED": "1", "MITMCAP_RELOC_LAT": "91"}, status_path=self.status_path)
        self.assertFalse(invalid.enabled)
        self.assertIsNone(invalid.target)


if __name__ == "__main__":
    unittest.main()
