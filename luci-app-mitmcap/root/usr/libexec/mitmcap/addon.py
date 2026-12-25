"""Limit memory usage, automatically pass through certificate-pinned domains, and report status to LuCI."""

import asyncio
import json
import logging
import os
import signal
import sys
from pathlib import Path

from mitmproxy import ctx, flow, http, tcp, udp
from mitmproxy.addons.view import View

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reloc import Reloc

log = logging.getLogger("mitmcap")

MB = 1024 * 1024
STREAM_LIMIT = 2 * MB  # Maximum amount of message data kept per WebSocket/TCP/UDP connection
FLOW_OVERHEAD = 8 * 1024  # Rough per-flow overhead excluding the body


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
    """Persistently pass through a host after its first TLS failure (certificate pinning or upstream TLS verification)."""

    def __init__(self) -> None:
        self.enabled = os.environ.get("MITMCAP_AUTO_PASSTHROUGH", "1") == "1"
        self.file = Path(os.environ.get("MITMCAP_PASSTHROUGH_FILE", "/etc/mitmcap/auto-passthrough/hosts"))
        self.trusted: set[str] = set()
        self.hosts: set[str] = self.load()

    @staticmethod
    def normalize_host(host: str | None, address=None) -> str:
        value = (host or (address[0] if address else "") or "").strip().lower()
        if value.startswith("[") and "]" in value:
            value = value[:value.index("]") + 1]
        elif value.count(":") == 1:
            name, port = value.rsplit(":", 1)
            if port.isdigit():
                value = name
        value = value.rstrip(".")
        return value or "?"

    def load(self) -> set[str]:
        try:
            lines = self.file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return set()
        return {h for line in lines if (h := self.normalize_host(line)) != "?"}

    def save(self, host: str) -> None:
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with self.file.open("a", encoding="utf-8") as f:
                f.write(host + "\n")
        except OSError as e:
            log.warning(f"Failed to save auto-passthrough host {host}: {e}")

    def add(self, host: str, detail: str) -> None:
        if not self.enabled or host == "?" or host in self.hosts:
            return
        self.hosts.add(host)
        log.warning(f"Auto passthrough {host}: {detail}")
        self.save(host)

    def client_hello(self, data) -> None:
        if not self.enabled:
            return
        host = self.normalize_host(data.client_hello.sni, data.context.server.address)
        if host in self.hosts:
            data.ignore_connection = True

    def established(self, data) -> None:
        self.trusted.add(data.context.client.peername[0])

    def failed_client(self, data) -> None:
        client = data.context.client.peername[0]
        if client not in self.trusted:
            return
        sni = getattr(data.conn, "sni", None) or getattr(data.context.client, "sni", None)
        host = self.normalize_host(sni, data.context.server.address)
        self.add(host, f"client {client} rejected the certificate")

    def failed_server(self, data) -> None:
        sni = (
            getattr(data.context.server, "sni", None)
            or getattr(data.conn, "sni", None)
            or getattr(data.context.client, "sni", None)
        )
        host = self.normalize_host(sni, data.context.server.address)
        client = data.context.client.peername[0]
        self.add(host, f"upstream TLS handshake failed for client {client}")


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
                {"client": "*", "host": h}
                for h in sorted(self.passthrough.hosts)
            ] if self.passthrough.enabled else [],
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
        self.passthrough.failed_client(data)

    def tls_failed_server(self, data) -> None:
        self.passthrough.failed_server(data)


addons = [MitmCap(), Reloc.from_env()]
