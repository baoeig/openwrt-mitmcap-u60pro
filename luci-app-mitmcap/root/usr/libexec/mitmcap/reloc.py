"""Apple network-location response rewriting for mitmcap.

The protobuf frame/location rewriting logic is a Python port of Reloc2
(https://github.com/Reukix/Reloc2, AGPL-3.0). Only the response rewriting and
configuration state are needed here: mitmcap already provides the capture WiFi,
transparent redirect and CVE-2026-114015 TLS compatibility mode.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import os
import random
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

RELOC_HOSTS = frozenset(
    {
        "gs-loc.apple.com",
        "gs-loc-cn.apple.com",
        "gsp-ssl.ls.apple.com",
        "bluedot.is.autonavi.com",
        "bluedot.is.autonavi.com.gds.alibabadns.com",
    }
)
RELOC_PATH_PREFIX = "/clls/wloc"
EARTH_RADIUS_METERS = 6378137.0
RELOC_FIELD_WIFI = 2
RELOC_FIELD_CELL_A = 22
RELOC_FIELD_CELL_B = 24
_MAC_RE = re.compile(rb"^[0-9a-fA-F]{1,2}(?::[0-9a-fA-F]{1,2}){5}$")


class RelocError(ValueError):
    """The response is not a patchable location payload."""


@dataclass(frozen=True)
class Target:
    latitude: float
    longitude: float
    accuracy: int = 25
    random_radius: float = 0.0


@dataclass
class PatchStats:
    wifi: int = 0
    cell: int = 0
    locations: int = 0
    skipped: int = 0

    @property
    def total(self) -> int:
        return self.wifi + self.cell + self.locations

    def as_dict(self) -> dict[str, int]:
        return {
            "wifi": self.wifi,
            "cell": self.cell,
            "locations": self.locations,
            "skipped": self.skipped,
        }


@dataclass
class _ProtoField:
    field_no: int
    wire_type: int
    raw: bytes
    value: bytes | None = None
    num: int | None = None


def _round8(value: float) -> float:
    # Go math.Round rounds half away from zero.
    if value >= 0:
        return math.floor(value * 1e8 + 0.5) / 1e8
    return math.ceil(value * 1e8 - 0.5) / 1e8


def jitter_target(target: Target, rng: random.Random | None = None) -> tuple[Target, float]:
    if not (target.random_radius > 0):
        return target, 0.0
    rand = rng or random
    dist = math.sqrt(rand.random()) * target.random_radius
    bearing = 2 * math.pi * rand.random()
    d = dist / EARTH_RADIUS_METERS
    lat1 = math.radians(target.latitude)
    lon1 = math.radians(target.longitude)
    lat2 = math.asin(
        math.sin(lat1) * math.cos(d)
        + math.cos(lat1) * math.sin(d) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(d) * math.cos(lat1),
        math.cos(d) - math.sin(lat1) * math.sin(lat2),
    )
    lon2 = (lon2 + 3 * math.pi) % (2 * math.pi) - math.pi
    return (
        Target(
            latitude=_round8(math.degrees(lat2)),
            longitude=_round8(math.degrees(lon2)),
            accuracy=target.accuracy,
            random_radius=target.random_radius,
        ),
        dist,
    )


def _is_gzip(body: bytes) -> bool:
    return len(body) >= 2 and body[0] == 0x1F and body[1] == 0x8B


def _read_uvarint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    for index in range(10):
        if pos >= len(buf):
            raise RelocError(f"truncated varint at {pos}")
        byte = buf[pos]
        pos += 1
        if index == 9 and byte > 1:
            raise RelocError(f"varint overflow at {pos - 1}")
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, pos
        shift += 7
    raise RelocError(f"varint overflow at {pos}")


def _parse_protobuf(buf: bytes) -> list[_ProtoField]:
    fields: list[_ProtoField] = []
    pos = 0
    while pos < len(buf):
        start = pos
        key, pos = _read_uvarint(buf, pos)
        field_no = key >> 3
        wire_type = key & 7
        if field_no == 0:
            raise RelocError(f"invalid protobuf field 0 at {start}")
        field = _ProtoField(field_no=field_no, wire_type=wire_type, raw=b"")
        if wire_type == 0:
            field.num, pos = _read_uvarint(buf, pos)
        elif wire_type == 1:
            if pos + 8 > len(buf):
                raise RelocError(f"truncated fixed64 at {pos}")
            field.value = buf[pos : pos + 8]
            pos += 8
        elif wire_type == 2:
            length, pos = _read_uvarint(buf, pos)
            if length > len(buf) - pos:
                raise RelocError(f"truncated length-delimited field at {pos}")
            field.value = buf[pos : pos + length]
            pos += length
        elif wire_type == 5:
            if pos + 4 > len(buf):
                raise RelocError(f"truncated fixed32 at {pos}")
            field.value = buf[pos : pos + 4]
            pos += 4
        else:
            raise RelocError(f"unsupported wire type {wire_type}")
        field.raw = buf[start:pos]
        fields.append(field)
    return fields


def _append_uvarint(dst: bytearray, value: int) -> None:
    value &= (1 << 64) - 1
    while value >= 0x80:
        dst.append((value & 0x7F) | 0x80)
        value >>= 7
    dst.append(value)


def _append_varint_field(dst: bytearray, field_no: int, value: int) -> None:
    _append_uvarint(dst, field_no << 3)
    _append_uvarint(dst, value)


def _append_bytes_field(dst: bytearray, field_no: int, wire_type: int, value: bytes) -> None:
    _append_uvarint(dst, (field_no << 3) | wire_type)
    _append_uvarint(dst, len(value))
    dst.extend(value)


def _patch_location(loc: bytes, target: Target, stats: PatchStats) -> bytes:
    fields = _parse_protobuf(loc)
    has_lat = any(f.field_no == 1 and f.wire_type == 0 for f in fields)
    has_lon = any(f.field_no == 2 and f.wire_type == 0 for f in fields)
    if not has_lat or not has_lon:
        return loc

    lat = int(math.floor(1e8 * target.latitude + 0.5))
    lon = int(math.floor(1e8 * target.longitude + 0.5))
    acc = max(0, int(target.accuracy))
    out = bytearray()
    for field in fields:
        if field.field_no == 1 and field.wire_type == 0:
            _append_varint_field(out, 1, lat)
        elif field.field_no == 2 and field.wire_type == 0:
            _append_varint_field(out, 2, lon)
        elif field.field_no == 3 and field.wire_type == 0:
            _append_varint_field(out, 3, acc)
        else:
            out.extend(field.raw)
    stats.locations += 1
    return bytes(out)


def _patch_wifi(entry: bytes, target: Target, stats: PatchStats) -> bytes:
    fields = _parse_protobuf(entry)
    is_wifi = False
    for field in fields:
        if field.field_no == 1 and field.wire_type == 2:
            is_wifi = bool(_MAC_RE.match(field.value or b""))
    if not is_wifi:
        return entry

    changed = False
    out = bytearray()
    for field in fields:
        if field.field_no == 2 and field.wire_type == 2:
            try:
                patched = _patch_location(field.value or b"", target, stats)
            except RelocError:
                stats.skipped += 1
                out.extend(field.raw)
                continue
            if patched != field.value:
                changed = True
                _append_bytes_field(out, field.field_no, field.wire_type, patched)
            else:
                out.extend(field.raw)
        else:
            out.extend(field.raw)
    if changed:
        stats.wifi += 1
    return bytes(out)


def _patch_cell(entry: bytes, target: Target, stats: PatchStats) -> bytes:
    fields = _parse_protobuf(entry)
    changed = False
    out = bytearray()
    for field in fields:
        if field.field_no == 5 and field.wire_type == 2:
            try:
                patched = _patch_location(field.value or b"", target, stats)
            except RelocError:
                stats.skipped += 1
                out.extend(field.raw)
                continue
            if patched != field.value:
                changed = True
                _append_bytes_field(out, field.field_no, field.wire_type, patched)
            else:
                out.extend(field.raw)
        else:
            out.extend(field.raw)
    if changed:
        stats.cell += 1
    return bytes(out)


def _patch_payload(payload: bytes, target: Target) -> tuple[bytes, PatchStats]:
    fields = _parse_protobuf(payload)
    stats = PatchStats()
    out = bytearray()
    for field in fields:
        if field.wire_type == 2 and field.field_no == RELOC_FIELD_WIFI:
            patched = _patch_wifi(field.value or b"", target, stats)
            if patched != field.value:
                _append_bytes_field(out, field.field_no, field.wire_type, patched)
            else:
                out.extend(field.raw)
        elif field.wire_type == 2 and field.field_no in (
            RELOC_FIELD_CELL_A,
            RELOC_FIELD_CELL_B,
        ):
            patched = _patch_cell(field.value or b"", target, stats)
            if patched != field.value:
                _append_bytes_field(out, field.field_no, field.wire_type, patched)
            else:
                out.extend(field.raw)
        else:
            out.extend(field.raw)
    return bytes(out), stats


def _patch_frame(
    body: bytes, offset: int, target: Target
) -> tuple[bytes, PatchStats]:
    if len(body) < offset + 10:
        raise RelocError(f"body too short: {len(body)}, base={offset}")
    length = (body[offset + 8] << 8) | body[offset + 9]
    if length <= 0:
        raise RelocError(f"invalid empty frame length at {offset}")
    if offset + 10 + length > len(body):
        raise RelocError(
            f"invalid frame length {length} at {offset} for {len(body)}"
        )
    prefix = body[: offset + 8]
    payload = body[offset + 10 : offset + 10 + length]
    suffix = body[offset + 10 + length :]
    patched, stats = _patch_payload(payload, target)
    if stats.total <= 0:
        raise RelocError(f"frame parsed but no patchable reloc payload at {offset}")
    if len(patched) > 65535:
        raise RelocError(f"patched payload too large: {len(patched)}")
    out = prefix + bytes([(len(patched) >> 8) & 0xFF, len(patched) & 0xFF]) + patched + suffix
    return out, stats


def _patch_body(body: bytes, target: Target) -> tuple[bytes, PatchStats]:
    if len(body) < 10:
        raise RelocError(f"body too short: {len(body)}")

    offsets = [0, 2, 4, 6, 8, 10, 12, 14, 16]
    seen = set(offsets)
    max_offset = min(max(len(body) - 10, -1), 96)
    for offset in range(max_offset + 1):
        if offset not in seen:
            seen.add(offset)
            offsets.append(offset)

    attempts: list[str] = []
    for offset in offsets:
        try:
            out, stats = _patch_frame(body, offset, target)
            return out, stats
        except RelocError as exc:
            if len(attempts) < 6:
                attempts.append(f"@{offset}:{exc}")

    limit = min(len(body), 256)
    for offset in range(limit + 1):
        try:
            patched, stats = _patch_payload(body[offset:], target)
        except RelocError as exc:
            if len(attempts) < 6:
                attempts.append(f"raw@{offset}:{exc}")
            continue
        if stats.total > 0:
            return body[:offset] + patched, stats

    raise RelocError("no patchable reloc payload found; " + " | ".join(attempts))


def patch_reloc_response(
    body: bytes, target: Target, rng: random.Random | None = None
) -> tuple[bytes, PatchStats, bool]:
    """Patch a /clls/wloc response body. Raises RelocError on foreign payloads."""
    was_gzip = _is_gzip(body)
    if was_gzip:
        try:
            body = gzip.decompress(body)
        except (OSError, EOFError) as exc:
            raise RelocError(f"gzip: {exc}") from exc
    jittered, _ = jitter_target(target, rng)
    out, stats = _patch_body(body, jittered)
    return out, stats, was_gzip


def _normalize_host(host: str | None) -> str:
    value = (host or "").strip().lower()
    if ":" in value and value.count(":") == 1:
        name, port = value.rsplit(":", 1)
        if port.isdigit():
            value = name
    return value[:-1] if value.endswith(".") else value


def _flow_host(flow) -> str:
    """Match the Host header or TLS SNI: in transparent mode request.host is the destination IP."""
    request = getattr(flow, "request", None)
    if request is None:
        return ""
    for attr in ("pretty_host", "host"):
        host = _normalize_host(getattr(request, attr, None))
        if host in RELOC_HOSTS:
            return host
    conn = getattr(flow, "client_conn", None)
    sni = _normalize_host(getattr(conn, "sni", None))
    if sni in RELOC_HOSTS:
        return sni
    return _normalize_host(getattr(request, "pretty_host", None))


def _env_float(env: dict[str, str], name: str, default: float | None) -> float | None:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if math.isfinite(value) else default


def _env_int(env: dict[str, str], name: str, default: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(float(raw))
    except ValueError:
        return default


def target_from_env(env: dict[str, str]) -> tuple[Target | None, str | None]:
    lat = _env_float(env, "MITMCAP_RELOC_LAT", None)
    lon = _env_float(env, "MITMCAP_RELOC_LON", None)
    if lat is None or lon is None:
        return None, "missing or invalid latitude/longitude"
    if not (-90 <= lat <= 90):
        return None, "latitude out of range"
    if not (-180 <= lon <= 180):
        return None, "longitude out of range"
    acc = _env_int(env, "MITMCAP_RELOC_ACC", 25)
    if acc <= 0:
        acc = 25
    radius = _env_float(env, "MITMCAP_RELOC_RADIUS", 0.0)
    if radius is None or radius < 0:
        radius = 0.0
    return Target(latitude=lat, longitude=lon, accuracy=acc, random_radius=radius), None


class Reloc:
    """mitmproxy addon that rewrites Apple location responses."""

    def __init__(
        self,
        enabled: bool = False,
        target: Target | None = None,
        log: logging.Logger | None = None,
        rng: random.Random | None = None,
        status_path: str | Path | None = None,
    ) -> None:
        self.enabled = bool(enabled and target is not None)
        self.target = target
        self.log = log or logging.getLogger("mitmcap")
        self.rng = rng or random.Random()
        if status_path is None:
            status_path = Path(os.environ.get("MITMCAP_RUN_DIR", "/var/run/mitmcap")) / "reloc-status.json"
        self.status_path = Path(status_path)
        self.rewrites = 0
        self.errors = 0
        self.last_rewrite: dict | None = None
        self.last_error: dict | None = None
        self._write_status()

    @classmethod
    def from_env(
        cls,
        env: dict[str, str] | None = None,
        log: logging.Logger | None = None,
        status_path: str | Path | None = None,
    ) -> "Reloc":
        env = os.environ if env is None else env
        log = log or logging.getLogger("mitmcap")
        enabled = env.get("MITMCAP_RELOC_ENABLED", "0").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        target: Target | None = None
        if enabled:
            target, error = target_from_env(env)
            if target is None:
                log.warning("RELOC 已启用但坐标无效，保持透传: %s", error)
                enabled = False
        instance = cls(
            enabled=enabled,
            target=target,
            log=log,
            status_path=status_path,
        )
        if enabled and target:
            log.info(
                "RELOC 已启用: lon=%.6f lat=%.6f acc=%dm radius=%.1fm",
                target.longitude,
                target.latitude,
                target.accuracy,
                target.random_radius,
            )
        return instance

    def response(self, flow) -> None:
        if not self.enabled or self.target is None:
            return
        request = getattr(flow, "request", None)
        response = getattr(flow, "response", None)
        if request is None or response is None:
            return
        host = _flow_host(flow)
        if host not in RELOC_HOSTS:
            return
        path = getattr(request, "path", "") or ""
        if not path.startswith(RELOC_PATH_PREFIX):
            return
        if getattr(response, "status_code", None) != 200:
            return
        try:
            try:
                body = response.content
            except ValueError:
                body = response.raw_content
            if body is None:
                return
            patched, stats, was_gzip = patch_reloc_response(body, self.target, self.rng)
            # Keep the output uncompressed like Reloc2; mitmproxy then recalculates Content-Length.
            try:
                del response.headers["content-encoding"]
            except KeyError:
                pass
            response.content = patched
            self.rewrites += 1
            self.last_rewrite = {
                "host": host,
                "path": path,
                "was_gzip": was_gzip,
                "stats": stats.as_dict(),
                "time": int(time.time()),
            }
            self.log.info(
                "RELOC 已改写 %s%s: lon=%.6f lat=%.6f acc=%dm %s",
                host,
                path,
                self.target.longitude,
                self.target.latitude,
                self.target.accuracy,
                stats.as_dict(),
            )
            self._write_status()
        except Exception as exc:
            self.errors += 1
            self.last_error = {"host": host, "path": path, "error": str(exc), "time": int(time.time())}
            self.log.warning("RELOC 改写失败，保持原响应 %s%s: %s", host, path, exc)
            self._write_status()

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "target": asdict(self.target) if self.target else None,
            "rewrites": self.rewrites,
            "errors": self.errors,
            "last_rewrite": self.last_rewrite,
            "last_error": self.last_error,
        }

    def _write_status(self) -> None:
        try:
            self.status_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.status_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.status(), ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.status_path)
        except OSError:
            pass
