# mitmproxy / mitmcap 项目记忆

本目录是 mitmcap / mitmproxy 相关代码与记忆的唯一本地工作目录。

- **代码根目录**：`/Users/elio/tern/mitmproxy`（Git 仓库：`origin` = `baoeig/openwrt-mitmcap-u60pro` 独立仓库，`fork` = `baoeig/cve-2026-114015-openwrt-mitmcap` 保持原样，`upstream` = `sionnx/CVE-2026-114015-openwrt-mitmcap`；含 U60 Pro 适配改动）
- **完整文档/记忆**：`memory/notion-doc.md`（本地镜像）；Notion 原文：https://app.notion.com/p/CVE-2026-114015-OpenWrt-mitmcap-4400a6c26e7580e8afb7d2ae5b44e5bb
- **整理日期**：2026-12-24
- **状态**：已适配 ZTE U60 Pro（OpenWrt 25.12.6，aarch64_generic），已部署 `luci-app-mitmcap 2.0.0-r19`（V2，含 Apple 定位改写 Reloc 与客户端选择抓包，AGPL-3.0-or-later）与 `mitmcap-runtime 13.0.0_pre20261218-r3`

## 设备与环境

- 路由器：`root@192.168.0.1`（hostname `U60Pro-OpenWrt`），OpenWrt 25.12.6 r33311-981c978eff，Linux 5.15.170-perf，Cortex-A55，约 1.6 GB 内存，overlay 可用约 774 MB
- 包管理：apk-tools 3.0.5（aarch64）
- 本地编译：macOS x86_64，Python 3.13 + uv，Rust 1.98.0，ziglang 0.17.1（uvx），Homebrew openssl@3 / zlib / pkg-config
- 本地依赖设置：`export PATH="$HOME/.cargo/bin:$PATH"`；`export UV_CACHE_DIR=/tmp/uv-cache`（若 `~/.cache/uv` 权限异常）
- 完整源码与补丁：仓库 `git diff` + 未跟踪的 `luci-app-mitmcap/root/etc/init.d/mitmcap-wifi`、`luci-app-mitmcap/root/usr/libexec/mitmcap/ap`

## 当前路由器状态（2026-12-24 整理时实测）

- 已安装包：
  - `luci-app-mitmcap 2.0.0-r19`（noarch，AGPL-3.0-or-later；含 `reloc.py` Apple 定位改写、客户端选择抓包 `capture_all`/`capture_clients` + `rules` nft 热更新）
  - `mitmcap-runtime 13.0.0_pre20261218-r3`（aarch64_generic，依赖 `python3`、`libgcc1`）
- 2026-12-25 当前运行态：WiFi Public 开启（1 个客户端，`clients` 通过 `hostapd_cli status num_sta[0]` 获取，不产生内核报错）；抓包当前停止（`enabled=0`）；`mitmcap.reloc.enabled=0`；`capture_all=1`（默认抓全部客户端）
- 抓包服务（启动时）：`mitmcap.main.enabled=1`；`ubus call mitmcap status` → `enabled=true, running=true, capturing=true, configured=true, ssid=Public, wifi=on, clients=1, setup=ok`
- 抓包 WiFi：当前 SSID **Public**，无密码开放网络；`wireless.poclab.encryption='none'`；`wireless.poclab.disabled` 未设置（开启）；2.4 GHz 信道 6，接口 `wlan0`，`ap_isolate=1`
- 无线接口：`wlan0` 为 AP `Public`（master `br-poclab`）；`wlan2` 为原固件 5 GHz 热点 `ylm`
- 服务：`mitmcap-wifi` running；`mitmcap` running（当前 enabled=0 时无实例）；`S99mitmcap`、`S99mitmcap-wifi` 等已 enable
- 端口：抓包运行时监听 `192.168.50.1:18080`（mitmproxy）与 `192.168.0.1:8081`（mitmweb）
- nft：抓包运行时存在 `table inet mitmcap`（`guard priority -170` + `capture nat priority -160`；由 `/usr/libexec/mitmcap/rules` 生成，支持客户端白名单 set `capture_clients` 热更新）
- OpenClash：`openclash.config.lan_ac_mode=0`；`lan_ac_black_ips` 包含 `192.168.50.0/24`
- 注意：SSID 曾从教程示例 `PoC-Lab` 改过 `aaa`，后又改为 `Public`；当前以 `Public` 为准
- Notion 附件：最新 r25：`luci-app-mitmcap-1.0.0-r25.apk.zip`、`mitmcap-patched-src-r25.zip`、`mitmcap-runtime-13.0.0_pre20261218-r2.apk.zip`；历史 r24/r20 附件在文档第 7.2/7.3 节（已用 Notion MCP 同步 r25 文档）

## 核心架构与配置

- 抓包网桥：`br-poclab`（`192.168.50.1/24`）；DHCP 地址池 `192.168.50.100–149`
- 抓包 WiFi DHCP DNS：`223.5.5.5`、`119.29.29.29`（避免 OpenClash fake-IP `198.18.0.0/15` 抢先拦截）
- 透明代理：`192.168.50.1:18080`（mitmproxy transparent）；mitmweb：`http://192.168.0.1:8081`，token 用 `ubus call mitmcap token` 读取
- CA：`/etc/mitmcap/ca/mitmproxy-ca-cert.pem`（客户端需信任 CA 才能解密 HTTPS）
- LuCI 菜单：Services → EXP 114015（Traffic Capture / Capture Settings）
- 防火墙：`poclab` zone 默认 `REJECT`，仅放行 DNS 53、DHCP 67/udp、代理端口 18080、到 `192.168.0.1` 的 80/8081；直接访问代理端口会被 nft guard 丢弃
- nft 适配：本机内核无 nft_fib，原 `fib daddr type local` 替换为显式 `ip daddr 192.168.50.1 tcp dport 18080 drop`
- OpenClash 共存：`guard -170` / `capture nat -160` 早于 OpenClash mangle `-150`；`lan_ac_mode=0` + 黑名单 `192.168.50.0/24`

## 关键设计/适配决定（r14→r25）

- **U60 固件无线**：`/etc/config/u60_wifi` + 自定义 hostapd 管理无线，无标准 UCI `wireless.*=wifi-device`；抓包 AP 使用独立 hostapd 在 `wlan0` 2.4 GHz ch6，合成 radio 名 `u60_2g`（设置页显示“2.4 GHz（wlan0，抓包专用）”）
- **前提**：`u60_wifi.radio_2g.enabled` 必须为 0；若启用 2.4G 主 WiFi，`ap` 启动脚本会记录警告并退出，不抢占
- **r21**：新增 WiFi 开关按钮与 `rpcd set_wifi_enabled`；`ap` 检查 `wireless.poclab.disabled`，关闭后重启路由器不自动开启
- **r22**：按钮颜色随状态变化：WiFi 关闭 → 绿色“开启 WiFi”（`cbi-button-positive`）；WiFi 开启/启动中 → 红色“关闭 WiFi”（`cbi-button-negative`）
- **r23**：支持无密码开放 WiFi（密码留空 → `encryption='none'`、删除 key、hostapd 无 wpa 配置）；有密码仍要求 8–63 位、WPA2-PSK
- **r24**：保存 WiFi 设置时若原本关闭，只更新配置并保留 `disabled=1`，不启动 hostapd、不 reload mitmcap-wifi/mitmcap；原本开启则正常重启 AP
- **r25**：修正 `setup` 注释（空密码=开放网络）；补全 i18n（`Wireless interface not found: %s`、2.4G 冲突提示）；`set_wifi_enabled` 开启前校验 `u60_wifi.radio_2g.enabled=0`；settings 轮询不再覆盖开关按钮禁用态；`remove` 清理空的 `/etc/config/wireless`；`deploy.sh check` 架构改为 `aarch64_generic`

## 常用命令（从新目录执行）

```sh
cd /Users/elio/tern/mitmproxy
export PATH="$HOME/.cargo/bin:$PATH"
export UV_CACHE_DIR=/tmp/uv-cache

./build.sh             # 仅重新打包（秒级）
./build.sh all         # 全量编译（约 8–10 分钟）
ROUTER=root@192.168.0.1 ./deploy.sh check
ROUTER=root@192.168.0.1 ./deploy.sh app    # 仅更新插件
ROUTER=root@192.168.0.1 ./deploy.sh install
```

路由器上（或 ssh 后）：

```sh
ubus call mitmcap status
ubus call mitmcap set_enabled '{"enabled":true}'
ubus call mitmcap set_wifi_enabled '{"enabled":true}'
ubus call mitmcap wifi_set '{"ssid":"Public","key":"","radio":"u60_2g"}'
cat /var/run/mitmcap/setup.state
```

## 已知限制/注意

- 抓包 WiFi 与 U60 2.4G 主 WiFi 冲突；保持 `u60_wifi.radio_2g.enabled=0`
- OpenClash 必须保持 `lan_ac_mode=0`（黑名单模式），改白名单可能导致抓包流量被 OpenClash 劫持
- 客户端手动把 DNS 指向 `192.168.50.1` 可能经 dnsmasq→OpenClash 拿到 fake-IP，属于当前配置边界
- HTTPS 解密需客户端信任 CA；`launcher.py` 强制启用 boringfail=true（上游 PR #8731）
- 已执行路由器重启验证：约 65 秒恢复，r25 保持安装，WiFi 保持 off（disabled=1），br-poclab 与 OpenClash 配置正常（/var/run/mitmcap/setup.state 为 tmpfs，重启后 status.setup 为空）
- 已执行卸载/重装验证：`deploy.sh remove` 清理完整（包、依赖、UCI poclab、OpenClash 黑名单、wlan0、用户/组、文件）；`install` + 重设 WiFi（Public 开放 u60_2g）+ 恢复原 CA 后状态与卸载前一致（r25，wifi=off、enabled=0、setup=ok）
- 历史状态（r25 卸载/重装验证后）：WiFi 关闭且抓包停止；需要抓包时先开 WiFi，再点 Start capture
- 定位改写（V2）：`mitmcap.reloc` UCI 段 + `reloc.py` addon（host 用 `pretty_host`/SNI 匹配，透明模式下 `request.host` 是目标 IP，不能用于匹配）；LuCI 菜单 EXP 114015 → Location；rpcd `set_reloc`；`reloc-status.json` 记录 rewrites/errors/last_rewrite
- mitmweb 静态页面（runtime r3）：`build.sh` assemble 阶段删除上游 `index.html` 中失效的 `src/css/vendor.less` 链接（正确样式由 `static/index-*.css` 提供），修复浏览器 404。
- 自动过滤同步到不解密列表（r19）：`rpcd status` 的 `sync_auto_passthrough()` 把待处理文件中的域名去重校验后写入 UCI `mitmcap.main.ignore_host` 并清空 pending 文件（不重启抓包）；Settings 的“不解密的域名”可见可编辑，Capture 页卡片读取 `ignore_host` 显示全部不解密域名。
- 自动过滤列表展示（r18）：`rpcd status` 新增 `auto_passthrough` 数组（直接读 `/etc/mitmcap/auto-passthrough/hosts`，抓包停止时也返回）；Capture 页面用始终可见的卡片展示域名列表（不再折叠，也不再依赖 status.json）。
- 自动过滤失败域名（r17）：`addon.py` `Passthrough` 监听 `tls_failed_client`（仅对已有成功握手记录的 trusted 客户端）与 `tls_failed_server`（上游证书校验/握手失败），首次失败即把 host 写入持久文件 `/etc/mitmcap/auto-passthrough/hosts`（目录由 `run` 创建，mitmcap 用户可写），后续 `tls_clienthello` 命中即 `ignore_connection=True` 原样透传；开关 `mitmcap.main.auto_passthrough` 默认 1；状态 `status.json.passthrough` 展示列表；清除需删除 hosts 文件并重载抓包。
- 客户端选择抓包：`mitmcap.main.capture_all`（默认 1=全部）+ `capture_clients` MAC 列表；`capture_all=0` 时仅列表内 MAC 被 nft 重定向，其余客户端正常直连；rpcd `wifi_clients`/`set_capture_clients`；UI 在 Traffic Capture 页面按钮行的下拉框（选项“全部客户端”+已连接客户端；空/全部=抓全部，选单个=仅抓该 MAC；选择即热更新 nft 规则，不重启 mitmproxy）；`hostapd_cli list_sta` 仅在页面加载/客户端数变化/WiFi 重新开启时调用（会触发 2 条驱动 invalid-rate warning，属 U60 驱动固有）

## 外部记录

- Notion 文档（完整安装教程、当前完整代码、验证记录、安装包与附件）：https://app.notion.com/p/CVE-2026-114015-OpenWrt-mitmcap-4400a6c26e7580e8afb7d2ae5b44e5bb
- 本地镜像：`memory/notion-doc.md`
- 原仓库：https://github.com/sionnx/CVE-2026-114015-openwrt-mitmcap
