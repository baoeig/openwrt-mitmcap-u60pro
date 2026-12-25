# CVE-2026-114015 EXP on OpenWrt

[简体中文](README.zh-CN.md)

This project is a CVE-2026-114015 exploit for OpenWrt, provided for education and research only. Unauthorized or malicious use is prohibited.

The repository provides source code only. You need to provide your OpenWrt router device information to your agent, and let it compile it for you. **No installation packages are provided.**

Preview: <https://x.com/sionbuilds/status/2135671230963515846>

## V2 location rewriting

- After joining the capture WiFi, `/clls/wloc` responses for the five Apple location hosts are rewritten to the configured coordinates and accuracy.
- LuCI "EXP 114015 -> Location" provides Google Maps tile selection, place search and address display.
- The top-right toggle saves/enables the selected location; disabling clears and disables it.
- Response rewriting logic is ported from [Reukix/Reloc2](https://github.com/Reukix/Reloc2) (AGPL-3.0); distribution must comply with AGPL-3.0.

## One-click install (U60 Pro)

Builds locally on macOS (or reuses existing `dist/` packages), installs over SSH, and creates the capture WiFi:

```sh
./install.sh                                  # defaults: SSID Public (open), radio u60_2g, ROUTER root@192.168.0.1
./install.sh --ssid Home --key secret123      # create a WPA2 WiFi (key 8-63 chars)
./install.sh --no-wifi                        # install packages only
./install.sh --build                          # run ./build.sh all first (full rebuild)
ROUTER=root@192.168.0.1 ./install.sh          # override the router address
```

Requirements: SSH key login, router internet access for python3 dependencies, and the U60 main 2.4 GHz WiFi disabled (`u60_wifi.radio_2g.enabled=0`). On a machine without `build/`, the script runs `./build.sh all` automatically.

## Acknowledgments

Thanks to the upstream maintainers and contributors.

* [mitmproxy](https://github.com/mitmproxy/mitmproxy) 
* [PR #8731](https://github.com/mitmproxy/mitmproxy/pull/8731)