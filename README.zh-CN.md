# CVE-2026-114015 EXP on OpenWrt

[English](README.md)

本项目为 OpenWrt 上 CVE-2026-114015 的漏洞利用程序（EXP），仅供学习和研究使用。严禁未经授权或恶意使用。

本仓库仅提供源码，你需要将你的 OpenWrt 路由器设备信息提供给你的 agent，让它为你编译。**项目不提供安装包。**

预览：<https://x.com/sionbuilds/status/2135671230963515846>

## V2 定位改写

- 连接抓包 WiFi 后，对 5 个 Apple 定位域名的 `/clls/wloc` 响应改写坐标和精度。
- LuCI「EXP 114015 → 定位」支持 Google Maps 瓦片选点、地点搜索、地址显示。
- 右上角开关：开启后保存并启用定位，关闭后自动清除坐标并停用。
- 响应改写逻辑移植自 [Reukix/Reloc2](https://github.com/Reukix/Reloc2)（AGPL-3.0）；本项目分发需遵守 AGPL-3.0。

## 一键安装（U60 Pro）

在 macOS 上本地构建（或复用 `dist/` 中已有的安装包），通过 SSH 安装到路由器并创建抓包 WiFi：

```sh
./install.sh                                  # 默认 SSID Public（开放）、radio u60_2g、ROUTER root@192.168.0.1
./install.sh --ssid Home --key secret123      # 创建 WPA2 WiFi（密码 8–63 位）
./install.sh --no-wifi                        # 只安装插件，不创建 WiFi
./install.sh --build                          # 先执行 ./build.sh all 全量重建
ROUTER=root@192.168.0.1 ./install.sh          # 覆盖路由器地址
```

前提：已配置 SSH 密钥登录；路由器可访问外网以安装 python3 依赖；U60 主板 2.4G WiFi 已关闭（`u60_wifi.radio_2g.enabled=0`）。在缺少 `build/` 的机器上运行会自动执行 `./build.sh all`。

## 致谢

感谢上游项目的维护者和贡献者。 

* [mitmproxy](https://github.com/mitmproxy/mitmproxy) 
* [PR #8731](https://github.com/mitmproxy/mitmproxy/pull/8731)