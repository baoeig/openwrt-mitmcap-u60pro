"""Placeholder module.

mitmproxy_rs requires mitmproxy_linux to be importable during initialization, but only calls it in
local mode (capturing traffic from processes on this machine). The router uses transparent proxy mode,
so the corresponding eBPF program is not included; using local mode by mistake raises a clear error.
"""

from pathlib import Path


def executable_path() -> Path:
    raise RuntimeError("This package does not support mitmproxy's local mode")
