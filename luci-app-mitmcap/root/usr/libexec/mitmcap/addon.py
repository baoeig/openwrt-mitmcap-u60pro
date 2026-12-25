"""Limit memory usage, automatically pass through certificate-pinned domains, and report status to LuCI."""

import asyncio
import json
import logging
import os
import signal
import sys
import time
from collections import deque
from pathlib import Path

from mitmproxy import ctx, flow, http, tcp, udp
from mitmproxy.addons.view import View

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reloc import Reloc

log = logging.getLogger("mitmcap")

MB = 1024 * 1024
STREAM_LIMIT = 2 * MB  # Maximum amount of message data kept per WebSocket/TCP/UDP connection
FLOW_OVERHEAD = 8 * 1024  # Rough per-flow overhead excluding the body
FAIL_WINDOW = 60
FAIL_COUNT = 2
PASS_SECONDS = 600


def env_int(name: str, default: int, minimum: int) -> int:
    try:
        return max(minimum, int(os.environ.get(name, "")))
    except ValueError:
        return default


def messages_of(f: flow.Flow) -> list | None:
    if isinstance(f, (tcp.TCPFlow, udp.UDPFlow)):
        return f.messages
    if isinstance(f, http.HTTPFlow) and f.websocket:
        return f.websocket.messages
    return None


def body_size(f: flow.Flow) -> int:
    if not isinstance(f, http.HTTPFlow):
        return 0
    return sum(len(m.raw_content or b"") for m in (f.request, f.response) if m)


class Retention:
    """Keep only the most recent flows. Manually marked flows and those still in progress are never evicted."""

    def __init__(self) -> None:
        self.max_flows = env_int("MITMCAP_MAX_FLOWS", 2000, 50)
        self.max_bytes = env_int("MITMCAP_MAX_MEM", 64, 8) * MB
        self.stream_bytes: dict[str, int] = {}
        self.total = 0

    @property
    def view(self) -> View:
        return ctx.master.view

    def add_message(self, f: flow.Flow) -> None:
        messages = messages_of(f)
        if not messages:
            return
        size = self.stream_bytes.get(f.id, 0) + len(messages[-1].content)
        if size > STREAM_LIMIT:
            drop = 0
            while size > STREAM_LIMIT // 2 and drop < len(messages) - 1:
                size -= len(messages[drop].content)
                drop += 1
            del messages[:drop]
        self.stream_bytes[f.id] = size

    def size(self, f: flow.Flow) -> int:
        return FLOW_OVERHEAD + body_size(f) + self.stream_bytes.get(f.id, 0)

    def enforce(self) -> None:
        flows = list(self.view._store.values())
        sizes = [self.size(f) for f in flows]
        self.total = sum(sizes)
        count = len(flows)
        for f, size in zip(flows, sizes):
            if count <= self.max_flows and self.total <= self.max_bytes:
                break
            if f.live or f.marked or f.intercepted:
                continue
            self.view.remove([f])
            count -= 1
            self.total -= size
        known = self.view._store.keys()
        self.stream_bytes = {k: v for k, v in self.stream_bytes.items() if k in known}


class Passthrough:
    """If a device trusts the certificate but handshakes for a domain keep failing, the app pins its certificate; temporarily pass that combination through."""

    def __init__(self) -> None:
        self.enabled = os.environ.get("MITMCAP_AUTO_PASSTHROUGH", "0") == "1"
        self.trusted: set[str] = set()
        self.failures: dict[tuple[str, str], deque[float]] = {}
        self.allowed: dict[tuple[str, str], float] = {}

    @staticmethod
    def key(context, sni: str | None) -> tuple[str, str]:
        address = context.server.address
        return context.client.peername[0], sni or (address[0] if address else "?")

    def client_hello(self, data) -> None:
        if self.allowed.get(self.key(data.context, data.client_hello.sni), 0) > time.time():
            data.ignore_connection = True

    def established(self, data) -> None:
        key = self.key(data.context, data.conn.sni)
        self.trusted.add(key[0])
        self.failures.pop(key, None)

    def failed(self, data) -> None:
        key = self.key(data.context, data.conn.sni)
        now = time.time()
        if not self.enabled or key[0] not in self.trusted:
            return
        recent = self.failures.setdefault(key, deque(maxlen=FAIL_COUNT))
        recent.append(now)
        if len(recent) == FAIL_COUNT and now - recent[0] <= FAIL_WINDOW:
            self.allowed[key] = now + PASS_SECONDS
            del self.failures[key]
            log.info(f"{key[0]} rejected the certificate for {key[1]}, passing it through for 10 minutes")

    def expire(self) -> None:
        now = time.time()
        self.allowed = {k: t for k, t in self.allowed.items() if t > now}
        self.failures = {k: q for k, q in self.failures.items() if now - q[-1] <= FAIL_WINDOW}


class MitmCap:
    def __init__(self) -> None:
        self.retention = Retention()
        self.passthrough = Passthrough()
        self.status_file = Path(os.environ["MITMCAP_RUN_DIR"]) / "status.json"
        self.save_dir = os.environ.get("MITMCAP_SAVE_DIR", "")
        self.save_max = env_int("MITMCAP_SAVE_MAX", 1024, 16) * MB
        self.task: asyncio.Task | None = None

    def running(self) -> None:
        if self.task:
            return
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGUSR1, self.clear)
        self.task = loop.create_task(self.loop())

    def done(self) -> None:
        if self.task:
            self.task.cancel()

    def clear(self) -> None:
        self.retention.view.clear()
        self.retention.stream_bytes.clear()

    async def loop(self) -> None:
        tick = 0
        while True:
            # Wait first: mitmproxy treats any error logged during startup as a startup failure and exits.
            await asyncio.sleep(2)
            try:
                self.retention.enforce()
                self.passthrough.expire()
                self.write_status()
                if tick % 30 == 0:
                    self.prune_saved()
            except Exception:
                log.exception("Background maintenance failed")
            tick += 1

    def prune_saved(self) -> None:
        if not ctx.options.save_stream_file:
            return
        files = sorted(Path(self.save_dir).glob("mitmcap-*.mitm"))
        total = sum(f.stat().st_size for f in files)
        for f in files[:-1]:  # The last one is still being written
            if total <= self.save_max:
                break
            total -= f.stat().st_size
            f.unlink()

    def write_status(self) -> None:
        try:
            rss = int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        except OSError:
            rss = 0
        data = {
            "flows": len(self.retention.view._store),
            "bytes": self.retention.total,
            "rss": rss,
            "saving": bool(ctx.options.save_stream_file),
            "passthrough": [
                {"client": c, "host": h, "until": int(t)}
                for (c, h), t in sorted(self.passthrough.allowed.items())
            ],
        }
        tmp = self.status_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(self.status_file)

    def tcp_message(self, f) -> None:
        self.retention.add_message(f)

    def udp_message(self, f) -> None:
        self.retention.add_message(f)

    def websocket_message(self, f) -> None:
        self.retention.add_message(f)

    def tls_clienthello(self, data) -> None:
        self.passthrough.client_hello(data)

    def tls_established_client(self, data) -> None:
        self.passthrough.established(data)

    def tls_failed_client(self, data) -> None:
        self.passthrough.failed(data)


addons = [MitmCap(), Reloc.from_env()]
