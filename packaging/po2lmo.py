"""Compile a .po file into the .lmo format used by LuCI. Usage: po2lmo.py input.po output.lmo"""

import ast
import re
import struct
import sys

M = 0xFFFFFFFF


def sfh(data: bytes) -> int:
    """SuperFastHash as used by LuCI, seeded with the length."""
    if not data:
        return 0
    h = len(data)
    words, rem = divmod(len(data), 4)
    for i in range(words):
        a, b = struct.unpack_from("<HH", data, i * 4)
        h = (h + a) & M
        h = ((h << 16) & M) ^ (((b << 11) & M) ^ h)
        h = (h + (h >> 11)) & M
    tail = data[words * 4 :]
    signed = lambda c: c - 256 if c > 127 else c
    if rem == 3:
        h = (h + struct.unpack_from("<H", tail)[0]) & M
        h ^= (h << 16) & M
        h ^= (signed(tail[2]) << 18) & M
        h = (h + (h >> 11)) & M
    elif rem == 2:
        h = (h + struct.unpack_from("<H", tail)[0]) & M
        h ^= (h << 11) & M
        h = (h + (h >> 17)) & M
    elif rem == 1:
        h = (h + signed(tail[0])) & M
        h ^= (h << 10) & M
        h = (h + (h >> 1)) & M
    for left, n in ((1, 3), (0, 5), (1, 4), (0, 17), (1, 25), (0, 6)):
        h = (h ^ ((h << n) & M)) if left else ((h + (h >> n)) & M)
    return h


def parse(path: str) -> dict[str, str]:
    entries, field, cur = {}, None, {}
    for line in [*open(path, encoding="utf-8"), ""]:
        line = line.strip()
        if m := re.match(r'(msgid|msgstr) (".*")$', line):
            field = m[1]
            if field == "msgid":
                cur = {"msgid": ""}
            cur[field] = ast.literal_eval(m[2])
        elif line.startswith('"'):
            cur[field] += ast.literal_eval(line)
        if cur.get("msgid") and cur.get("msgstr"):
            entries[cur["msgid"]] = cur["msgstr"]
    return entries


def build(entries: dict[str, str]) -> bytes:
    data, index = b"", []
    for key, value in entries.items():
        raw = value.encode()
        index.append((sfh(key.encode()), 1, len(data), len(raw)))
        data += raw + b"\0" * (-len(raw) % 4)
    if len({e[0] for e in index}) != len(index):
        sys.exit("Translation key hash collision")
    return data + b"".join(struct.pack(">4I", *e) for e in sorted(index)) + struct.pack(">I", len(data))


if __name__ == "__main__":
    with open(sys.argv[2], "wb") as f:
        f.write(build(parse(sys.argv[1])))
