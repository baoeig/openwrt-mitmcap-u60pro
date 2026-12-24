# Project context

This directory contains the mitmcap / mitmproxy code and memory for the ZTE U60 Pro OpenWrt router.

Read these before working on the project:

- `memory/MEMORY.md` — durable project memory: current router state, versions, constraints, commands, design decisions.
- `memory/notion-doc.md` — full mirrored documentation (install tutorial, current r24 code, verification, packages and attachment references) from Notion.

Key anchors:

- Router: `root@192.168.0.1` (U60Pro-OpenWrt, OpenWrt 25.12.6, aarch64_generic)
- Installed: `luci-app-mitmcap 1.0.0-r24`, `mitmcap-runtime 13.0.0_pre20261218-r2`
- Current capture WiFi: SSID `Public`, open (no password), 2.4 GHz ch6 on `wlan0`, currently OFF (`wireless.poclab.disabled=1`)
- Capture service currently stopped (`mitmcap.main.enabled=0`); no `table inet mitmcap`, no 18080/8081 listeners
- Notion: https://app.notion.com/p/CVE-2026-114015-OpenWrt-mitmcap-4400a6c26e7580e8afb7d2ae5b44e5bb
