## 1. 概览

本文记录在 <b>ZTE U60 Pro OpenWrt 路由器</b> 上安装并运行 mitmcap（mitmproxy 透明代理抓包 + LuCI 插件）的完整过程、当前适配代码与安装包；当前适配代码独立仓库为 [baoeig/openwrt-mitmcap-u60pro](https://github.com/baoeig/openwrt-mitmcap-u60pro)，上游原仓库为 [sionnx/CVE-2026-114015-openwrt-mitmcap](https://github.com/sionnx/CVE-2026-114015-openwrt-mitmcap)。

项目名称中的 CVE-2026-114015 为仓库作者命名，功能是“为专用 WiFi 用 mitmproxy 抓包”（仅供学习研究）。

<b>文档状态（2026-12-24 整理）</b>：已按最新版本 luci-app-mitmcap 1.0.0-r25 与路由器当前实际状态审核整理（r25 为小修：注释、i18n、2.4G 冲突校验、轮询竞态等）；第 4 节为 r25 完整代码；安装包信息见第 6 节，附件文件见第 7 节。

### 设备与环境

- <b>路由器</b>：root@192.168.0.1（hostname：U60Pro-OpenWrt），OpenWrt 25.12.6 r33311-981c978eff，armsr/armv8，DISTRIB\_ARCH=aarch64\_generic
- <b>内核</b>：Linux 5.15.170-perf aarch64；CPU part 0xd05（Cortex-A55）；内存约 1.6 GB；overlay 可用约 774 MB
- <b>包管理</b>：apk-tools 3.0.5（aarch64）
- <b>本地编译机</b>：macOS x86\_64（x86\_64-apple-darwin），Python 3.13、uv、Rust 1.98.0、ziglang 0.17.1（uvx 安装）、Homebrew openssl@3 / zlib / pkg-config
- <b>适配仓库</b>：[baoeig/openwrt-mitmcap-u60pro](https://github.com/baoeig/openwrt-mitmcap-u60pro)（独立仓库，非 fork；本地路径 /Users/elio/tern/mitmproxy）
- <b>原仓库（upstream）</b>：[sionnx/CVE-2026-114015-openwrt-mitmcap](https://github.com/sionnx/CVE-2026-114015-openwrt-mitmcap)
- <b>记录日期</b>：2026-12-24

### 当前安装与运行状态（2026-12-24 实测）

- <b>mitmcap-runtime</b>：13.0.0\_pre20261218-r2（mitmproxy main 70c61f8c + 依赖，musllinux aarch64，约 49 MiB 安装体积）
- <b>luci-app-mitmcap</b>：1.0.0-r25（noarch）
- <b>当前抓包 WiFi</b>：SSID <b>Public</b>，无密码开放网络，2.4 GHz 信道 6，接口 wlan0，ap\_isolate=1；当前关闭（wireless.poclab.disabled=1）。注：SSID 后续由用户改为 Public（教程示例使用 PoC-Lab）
- <b>抓包网桥</b>：br-poclab，192.168.50.1/24；DHCP 100–149；DNS 下发 223.5.5.5、119.29.29.29
- <b>mitmproxy 代理</b>：192.168.50.1:18080（transparent）；<b>mitmweb</b>：http://192.168.0.1:8081
- <b>LuCI 菜单</b>：Services → EXP 114015（Traffic Capture / Capture Settings）
- <b>nftables 表</b>：未加载（抓包服务停止时 table inet mitmcap 会被删除）；启动后为 guard priority -170、capture nat priority -160
- <b>OpenClash 共存</b>：openclash.config.lan\_ac\_mode=0，lan\_ac\_black\_ips 包含 192.168.50.0/24
- <b>CA 证书</b>：/etc/mitmcap/ca/mitmproxy-ca-cert.pem（客户端需信任该 CA 才能解密 HTTPS）
- <b>服务状态</b>：ubus call mitmcap status → enabled=false、running=false、capturing=false、configured=true、ssid=Public、wifi=off、clients=0、setup=ok
- <b>无线状态</b>：wlan0 为 managed/DOWN；wlan2 为原固件 5 GHz 热点 ylm；mitmcap-wifi 为 inactive；mitmcap 为 active with no instances；S99mitmcap 与 S99mitmcap-wifi 已 enable
- <b>端口</b>：当前无 18080 / 8081 监听（抓包服务停止）

> <b>安全提示</b>：抓包 WiFi 上所有 HTTP/HTTPS/TCP 会被 mitmproxy 捕获；仅用于自有设备与授权测试。此前测试中 iPhone（192.168.50.128）的流量曾出现在 mitmweb 中。

---

## 2. 安装教程

### 2.1 前置条件

路由器：开启 SSH 并配置 root 密钥登录；可访问 OpenWrt apk 源与外网。本地：macOS 安装 Xcode Command Line Tools、Homebrew、uv 与 Rust 工具链。

```txt
# 本地依赖（macOS）
brew install openssl@3 zlib pkg-config
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain 1.98.0 --profile minimal
export PATH="$HOME/.cargo/bin:$PATH"
rustup target add aarch64-unknown-linux-musl --toolchain 1.98.0
export UV_CACHE_DIR=/tmp/uv-cache   # 若 ~/.cache/uv 权限异常时使用
python3.13 --version

# 路由器连通性
ssh root@192.168.0.1 'cat /etc/openwrt_release; apk --version; cat /etc/apk/arch'
```

### 2.2 获取源码与适配补丁

```txt
git clone https://github.com/baoeig/openwrt-mitmcap-u60pro.git /Users/elio/tern/mitmproxy
cd /Users/elio/tern/mitmproxy
# 适配改动（r21–r25）已包含在该独立仓库中；上游原仓库为 sionnx/CVE-2026-114015-openwrt-mitmcap，补丁见第 7 节附件
```

适配仓库基于原仓库（针对标准 OpenWrt 编写），在本 U60Pro 固件上做了以下适配：

- <code>build.sh</code>：目标包架构从 aarch64\_cortex-a53 改为 aarch64\_generic；PKG\_CONFIG\_PATH 改为按 brew --prefix 探测；chmod 列表加入新文件；APP\_VERSION 升至 1.0.0-r25。
- <code>deploy.sh</code>：<code>check</code> 架构校验从 aarch64\_cortex-a53 改为 aarch64\_generic（r25）。
- <b>setup</b>：新增 is\_u60 检测（存在 /etc/config/u60\_wifi 且无标准 wifi-device）；生成合成 radio u60\_2g；为 wlan0 写 /etc/mitmcap/hostapd.conf 并通过 mitmcap-wifi 服务启动；写入 dhcp.poclab 的 DNS 选项；配置 OpenClash 绕过；修正网络/防火墙配置提交顺序；支持无密码开放 WiFi；保存 WiFi 设置时保留关闭状态；r25 修正头部注释（空密码=开放网络）并在 remove 时清理空的 /etc/config/wireless。
- <b>rpcd</b>：wifi\_get 在 U60 模式下返回合成 radio u60\_2g；wifi\_state 通过 iw dev wlan0 状态与 station dump 统计客户端；新增 set\_wifi\_enabled 控制抓包 WiFi 开关；r25 开启前校验 <code>u60_wifi.radio_2g.enabled=0</code>，冲突时返回错误。
- <b>run</b>：guard 链优先级 -170、capture nat 链优先级 -160（早于 OpenClash mangle -150）；用显式 ip daddr 192.168.50.1 替代不可用的 fib daddr type local。
- <b>init.d/mitmcap-wifi、usr/libexec/mitmcap/ap</b>：新增独立 hostapd 抓包 AP 服务；ap 启动前检查 wireless.poclab.disabled 与 <code>u60_wifi.radio_2g.enabled</code>。
- <b>LuCI</b>：Capture Settings 与 Traffic Capture 增加 WiFi 开关按钮（颜色随状态变化）；密码可留空创建开放 WiFi；u60\_2g 显示为“2.4 GHz（wlan0，抓包专用）”；新增中文翻译；r25 修复开关按钮轮询竞态，并补全 messages.js 动态模板与中文翻译。

### 2.3 编译

```txt
cd /Users/elio/tern/mitmproxy
export PATH="$HOME/.cargo/bin:$PATH"
export UV_CACHE_DIR=/tmp/uv-cache

# 首次全量编译（约 8–10 分钟）
./build.sh all

# 仅改动 UI / 脚本后重新打包（秒级）
./build.sh
```

<code>build.sh</code> all 依次执行：build\_rs（下载并校验 mitmproxy\_rs 0.12.16 sdist，用 Rust 1.98 + ziglang 0.17.1/maturin 交叉编译到 aarch64-unknown-linux-musl）→ fetch\_wheels（按 runtime/requirements.lock 的 sha256 下载 musllinux\_1\_2\_aarch64 wheels）→ build\_mitm（GitHub mitmproxy commit 70c61f8，PR #8731）→ assemble（解包 wheel、编译 pyc、删除 .py 源文件）→ 编译 apk-tools 3.0.5 → pack 生成两个 .apk。

产物：

- dist/luci-app-mitmcap-1.0.0-r25.apk（25484 bytes，noarch）
- dist/mitmcap-runtime-13.0.0\_pre20261218-r2.apk（18079442 bytes，aarch64\_generic，依赖 python3、libgcc1）

### 2.4 预检与部署

```txt
cd /Users/elio/tern/mitmproxy
ROUTER=root@192.168.0.1 ./deploy.sh check     # 只读预检
ROUTER=root@192.168.0.1 ./deploy.sh install   # 上传 /tmp 并 apk add --allow-untrusted
ROUTER=root@192.168.0.1 ./deploy.sh app       # 仅更新插件（升级时用）
ROUTER=root@192.168.0.1 ./deploy.sh runtime   # 仅更新 mitmproxy 运行时
```

<code>deploy.sh</code> 默认 ROUTER=root@192.168.2.1，必须用 ROUTER 环境变量覆盖。install 过程中会自动安装 python3 及其子包（本次新增约 24 个包），最终 OK: 136.3 MiB in 329 packages。post-install 创建 mitmcap 用户/组、清理 LuCI 缓存、reload rpcd、enable 并启动 mitmcap。

### 2.5 创建抓包 WiFi

方式 A（LuCI）：登录 [http://192.168.0.1/](http://192.168.0.1/) → <b>Services → EXP 114015 → Capture Settings</b>，填写 WiFi 名称，密码可留空（开放 WiFi）或填 8–63 位（WPA2-PSK），频段选择 <b>2.4 GHz（wlan0，抓包专用）</b>（内部值 u60\_2g），点击 <b>Create WiFi</b>。页面会轮询 setup.state，完成后显示 WiFi 状态。

方式 B（命令行）：

```txt
# 在路由器上（或 ssh root@192.168.0.1 后）执行

# 创建 WPA2 加密 WiFi
ubus call mitmcap wifi_set '{"ssid":"PoC-Lab","key":"HcWGXxUPy77GK9XO","radio":"u60_2g"}'

# 或创建无密码开放 WiFi（key 为空字符串）
ubus call mitmcap wifi_set '{"ssid":"Public","key":"","radio":"u60_2g"}'

sleep 12
ubus call mitmcap status
cat /var/run/mitmcap/setup.state      # 应为 ok
```

setup apply 会依次：创建 network.poclab\_dev / network.poclab / dhcp.poclab / firewall.poclab\*（UCI batch）→ 提交 network/dhcp/firewall 并 reload network、dnsmasq、firewall → 写入 wireless.poclab 与 /etc/mitmcap/hostapd.conf → 按需启动/停止 mitmcap-wifi 与 mitmcap → 配置 OpenClash 绕过。

### 2.6 抓包开关与 WiFi 开关

<b>WiFi 开关按钮</b>：Capture Settings 的 Capture WiFi 卡片与 Traffic Capture 操作栏各有一个按钮。

- WiFi 关闭时：按钮为绿色“开启 WiFi”（cbi-button-positive）
- WiFi 开启/启动中时：按钮为红色“关闭 WiFi”（cbi-button-negative）
- 关闭 WiFi 会写入 wireless.poclab.disabled=1 并停止 mitmcap-wifi；抓包 AP 启动脚本也会检查该标记，重启后不会自动开启
- r25 起开启前会校验 <code>u60_wifi.radio_2g.enabled</code>：若 U60 主 2.4G 已开启，按钮操作会直接返回错误提示，不启动 AP

<b>保存 WiFi 设置的行为</b>：

| 场景 | 行为 |
| --- | --- |
| 保存设置时 WiFi 原本关闭 | 只更新 SSID、密码/开放网络、hostapd 配置并 commit UCI；保留 disabled=1；不启动 hostapd、不 reload mitmcap-wifi、不触发 mitmcap reload；status.wifi 保持 off |
| 保存设置时 WiFi 原本开启 | 重启 AP 并 reload mitmcap，新配置生效 |
| 首次创建抓包 WiFi | 默认启用 |
| 密码留空 | 开放 WiFi：encryption=none，删除 wireless.poclab.key，hostapd.conf 不含 wpa/wpa\_key\_mgmt/rsn\_pairwise/wpa\_passphrase |
| 密码 8–63 位 | WPA2-PSK：encryption=psk2，hostapd.conf 写入 wpa=2 / wpa\_key\_mgmt=WPA-PSK / rsn\_pairwise=CCMP / wpa\_passphrase |

保存成功提示也会区分状态：WiFi 关闭时提示“WiFi 设置已保存。WiFi 当前处于关闭状态。”

命令行控制：

```txt
# 开始/停止抓包
ubus call mitmcap set_enabled '{"enabled":true}'
ubus call mitmcap set_enabled '{"enabled":false}'

# 开启/关闭抓包 WiFi
ubus call mitmcap set_wifi_enabled '{"enabled":true}'
ubus call mitmcap set_wifi_enabled '{"enabled":false}'
```

### 2.7 使用与验证

- 客户端连接抓包 WiFi（当前 SSID <b>Public</b>，开放网络；或教程示例 PoC-Lab / 密码 HcWGXxUPy77GK9XO）；自动获取 192.168.50.100–149 地址。
- 抓包查看：LuCI → Services → EXP 114015 → Traffic Capture（内嵌 mitmweb）；或直接访问 http://192.168.0.1:8081，登录密码为 token：<code>ubus call mitmcap token</code>（返回 JSON 的 token 字段）。
- HTTPS 解密：客户端需安装并信任 CA。可下载：mitmweb 界面提供的证书，或路由器 <code>/etc/mitmcap/ca/mitmproxy-ca-cert.pem</code>。
- 防火墙隔离：poclab 区域默认 REJECT，仅放行 DNS(53)、DHCP(67/udp)、代理端口 18080、以及到 192.168.0.1 的 80/8081；直接访问代理端口会被 nft guard 丢弃。

```txt
# 状态检查
ubus call mitmcap status
iw dev wlan0 info | grep -E 'type|ssid|channel'
iw dev wlan2 info | grep -E 'type|ssid|channel'
ip -4 addr show br-poclab | grep inet
nft list table inet mitmcap
nft list chain inet fw4 openclash_mangle | grep -E 'lan_ac|tproxy'

# 读取 token 并通过 API 查看 flows
TOKEN=$(ubus call mitmcap token | jsonfilter -e @.token)
curl -sS -H "Authorization: Bearer $TOKEN" http://192.168.0.1:8081/flows | jq length
```

<b>关键验证结论</b>（详见第 5 节）：

- 抓包启动时 status: running=true、capturing=true、configured=true、wifi=on；nft table inet mitmcap 加载成功；netns 测试客户端 HTTP 200 且 mitmweb 记录到 flow；iPhone 流量可解密为 h2 请求。
- 抓包停止时 nft 表被清理、无 18080/8081 监听，流量直通。
- WiFi 开关、开放 WiFi、关闭状态保存不自动启动均已实测通过。

### 2.8 关键适配说明（OpenClash / 内核 / 固件 / u60\_2g）

- <b>WiFi 管理</b>：本固件用 /etc/config/u60\_wifi + u60-wifi-mgr + 自定义 hostapd 管理 wlan2（5G AP）和 wlan0，无标准 UCI wireless wifi-device。抓包 AP 使用空闲的 wlan0 以 2.4 GHz ch6 运行独立 hostapd（bridge=br-poclab，ctrl\_interface=/var/run/hostapd-mitmcap，ap\_isolate=1，WPA2-PSK 或开放网络）。前提：<code>u60_wifi.radio_2g.enabled</code> 必须为 0。
- <b>u60\_2g 是什么</b>：u60 指 ZTE U60 Pro 固件（使用 /etc/config/u60\_wifi 管理无线，没有标准 wireless.\*=wifi-device 配置段）；2g 指 2.4 GHz 频段，对应空闲的 wlan0；wlan2 仍由原固件管理 5 GHz 热点 ylm，两者互不影响。u60\_2g 是适配时为插件生成的合成 radio 名称（内部值保持不变以兼容已保存配置）；设置页下拉显示为“2.4 GHz（wlan0，抓包专用）”。
- <b>OpenClash 共存</b>：本机 OpenClash 在 mangle\_prerouting priority -150 对 TCP+UDP 做 TPROXY，早于原仓库假设的 NAT redirect。适配为：guard=-170、capture nat=-160；并将 192.168.50.0/24 写入 openclash.config.lan\_ac\_black\_ips（同时设置 lan\_ac\_mode=0），OpenClash 在 openclash\_mangle 中对该网段提前 return；此外抓包 DHCP 的 option 6 下发 223.5.5.5/119.29.29.29，避免客户端拿到 Clash fake-IP（198.18.0.0/15）后被 fake-IP TProxy 规则先匹配。
- <b>nft fib 不可用</b>：内核 5.15.170-perf 无 nft\_fib，原脚本的 fib daddr type local 导致 nft 加载失败。已替换为 guard 中显式 ip daddr 192.168.50.1 tcp dport 18080 drop，capture 中移除该行（bypass4 已包含 192.168.0.0/16 与 127/8 等本地网段）。
- <b>配置顺序</b>：原 setup 在 U60 分支提前 return 会跳过 network/dhcp/firewall 的 commit 与 reload；已把 commit/reload 提前到 firewall 检查之后，再进入无线配置。
- <b>持久化</b>：/etc/rc.d 中已有 K05mitmcap、K05mitmcap-wifi、S99mitmcap、S99mitmcap-wifi；network/dhcp/firewall/wireless/openclash UCI 均已 commit；hostapd 配置 /etc/mitmcap/hostapd.conf（600）。

### 2.9 卸载

```txt
# 本地执行（推荐）
cd /Users/elio/tern/mitmproxy
ROUTER=root@192.168.0.1 ./deploy.sh remove

# 或在路由器上
apk del luci-app-mitmcap mitmcap-runtime
```

pre-deinstall 会执行 /usr/libexec/mitmcap/setup remove：停止 mitmcap 与 mitmcap-wifi、删除 wireless.poclab / dhcp.poclab / network.poclab / network.poclab\_dev / firewall.poclab\*、删除 /etc/mitmcap/hostapd.conf、从 OpenClash lan\_ac\_black\_ips 移除 192.168.50.0/24 并清理 lan\_ac\_mode、删除 /var/run/mitmcap 相关文件、恢复 wlan0 为 managed。post-deinstall 删除 /etc/mitmcap、/etc/config/mitmcap、mitmcap 用户/组与缓存。若存在未应用的 UCI 变更（uci changes 非空），remove 会拒绝执行，需先 uci commit 或 uci revert。

### 2.10 已知限制与注意事项

- 抓包 AP 占用 wlan0（2.4 GHz）。若在 U60 WiFi 设置中启用 2.4G 主 WiFi，会与抓包 AP 冲突；启动脚本检测到 <code>u60_wifi.radio_2g.enabled</code>=1 时会记录警告并退出，不会抢占。
- OpenClash 的访问控制模式需保持 lan\_ac\_mode=0（黑名单列表仍会生效）。若改为白名单模式（lan\_ac\_mode=1），抓包流量可能被 OpenClash 拦截。
- 客户端使用 DHCP 下发的 223.5.5.5/119.29.29.29 解析，不经过 Clash fake-IP；若客户端手动把 DNS 指到 192.168.50.1（dnsmasq→OpenClash），仍会拿到 198.18.0.0/15 fake-IP 并被 OpenClash fake-IP TProxy 规则劫持（这是当前配置的边界）。
- HTTPS 解密要求客户端信任 mitmproxy CA；未信任时仅能看到连接元数据/TCP 流。
- <code>launcher.py</code> 按上游 PR #8731 强制启用 boringfail=true（<code>launcher.py</code> 注释称 CVE-2026-114015 compatibility mode 始终开启）。
- 已通过重启验证开机自启：所有服务已 enable，重启后按 network/poclab（S20）→ u60-wifi（S22）→ mitmcap-wifi（S99）→ mitmcap（S99）顺序启动；WiFi 保持关闭（wireless.poclab.disabled=1）。
- 状态机只区分 off / starting / on：hostapd 启动失败或崩溃时 status.wifi 可能停留在 starting；需结合 Capture log 排查（r25 已拦截 2.4G 冲突这一常见原因）。
- 抓包 WiFi 当前已关闭且抓包服务已停止；需要抓包时先在 Capture Settings 开启 WiFi，再在 Traffic Capture 点 Start capture。

---

### 2.11 一键安装脚本（<code>install.sh</code>）

项目根目录新增 <code>install.sh</code>：自动构建缺失的安装包（或复用 <code>dist/</code>），通过 SSH 安装 r25 插件与运行时，并调用 rpcd 创建抓包 WiFi：

```bash
./install.sh                                  # 默认 SSID Public（开放）、radio u60_2g、ROUTER root@192.168.0.1
./install.sh --ssid Home --key secret123      # 创建 WPA2 WiFi（密码 8-63 位）
./install.sh --no-wifi                        # 只安装插件
./install.sh --build                          # 先执行 ./build.sh all 全量重建
ROUTER=root@192.168.0.1 ./install.sh          # 覆盖路由器地址
```

前提：SSH 密钥登录、路由器可联网安装 python3 依赖、U60 主 2.4G 已关闭（<code>u60_wifi.radio_2g.enabled=0</code>）；缺少 <code>build/</code> 时首次运行自动执行 <code>./build.sh all</code>。

## 3. 改动清单（r14→r25）

### 3.1 适配改动汇总

| 文件 | 改动摘要 |
| --- | --- |
| <code>build.sh</code> | 包架构改为 aarch64\_generic；brew prefix 探测 PKG\_CONFIG\_PATH；chmod 加入新脚本；APP\_VERSION 1.0.0-r25 |
| <code>deploy.sh</code> | <code>check</code> 架构校验改为 aarch64\_generic（r25） |
| <code>install.sh</code> | 一键安装脚本：构建缺失包、SSH 安装、创建 WiFi 并等待 setup；支持 --ssid/--key/--radio/--no-wifi/--build |
| etc/init.d/mitmcap-wifi | 新增：procd 管理 /usr/libexec/mitmcap/ap；停止时恢复 wlan0 为 managed 并清理 hostapd 运行目录 |
| etc/init.d/mitmcap | 抓包服务 procd 管理；环境变量传参；停止时兜底清理 nft 表 inet mitmcap |
| usr/libexec/mitmcap/ap | 新增：U60 抓包 AP 启动器；检查 disabled 与 u60 radio\_2g；调用 hostapd 运行 /etc/mitmcap/hostapd.conf |
| usr/libexec/mitmcap/run | nft guard -170 / capture -160；显式 ip daddr 判断；端口白名单解析；启动就绪后再下发规则；退出时先删规则 |
| usr/libexec/mitmcap/setup | U60 适配、OpenClash 绕过、DHCP DNS、配置提交顺序、开放 WiFi、保留关闭状态、remove 清理；r25 修正头部注释、remove 清理空的 /etc/config/wireless |
| usr/libexec/rpcd/mitmcap | 新增 set\_wifi\_enabled；wifi\_get/wifi\_state 支持 u60\_2g；setup.state 轮询；token/log/clear 接口；r25 开启前校验 2.4G 冲突 |
| rpcd/acl.d/luci-app-mitmcap.json | 写入 ubus 权限加入 set\_wifi\_enabled |
| view/mitmcap/settings.js | WiFi 开关按钮与颜色、开放 WiFi 提示、频段显示优化、关闭状态保存提示；r25 轮询不覆盖开关按钮禁用态 |
| view/mitmcap/capture.js | 操作栏 WiFi 开关按钮与颜色、WiFi 关闭提示 |
| mitmcap/messages.js | 后端动态错误模板；r25 补 Wireless interface not found: %s |
| po/zh\_Hans/mitmcap.po | 新增 WiFi 开关/开放 WiFi/频段标签等中文翻译；r25 补无线接口未找到与 2.4G 冲突提示 |

### 3.2 版本更新记录

- <b>r14→r20 初始适配</b>：<code>build.sh</code> 架构与路径适配、U60 独立 hostapd 抓包 AP、OpenClash 绕过、nft fib 替换、rpcd/setup/run 适配、新增 init.d/mitmcap-wifi 与 libexec/mitmcap/ap。
- <b>r21 WiFi 开关按钮</b>：Capture Settings 的 Capture WiFi 卡片与 Traffic Capture 操作栏新增 WiFi 开关按钮；rpcd 新增 <code>set_wifi_enabled</code> 方法；U60 模式通过停止/重启 mitmcap-wifi 并维护 <code>wireless.poclab.disabled</code>；ap 启动脚本检查 disabled（关闭后重启路由器不会自动开启）；rpcd 方法列表与 ACL 同步更新。
- <b>r22 按钮颜色随状态变化</b>：WiFi 关闭时按钮为绿色“开启 WiFi”（cbi-button-positive）；WiFi 开启/启动中时按钮为红色“关闭 WiFi”（cbi-button-negative）；Capture Settings 与 Traffic Capture 两个页面同步。
- <b>r23 支持无密码开放 WiFi</b>：密码留空 = 开放网络；setup 校验允许空密码（非空仍要求 8–63 位）；空密码时 <code>encryption='none'</code>、删除 <code>wireless.poclab.key</code>、hostapd.conf 省略 wpa 相关行；有密码时保持 WPA2-PSK。设置页密码框提示改为“留空表示无密码（开放 WiFi）”，并新增帮助文案。频段下拉中 u60\_2g 显示为“2.4 GHz（wlan0，抓包专用）”。新增中文翻译。
- <b>r24 关闭状态保存不自动启动</b>：保存 WiFi 设置时若原本 WiFi 关闭（<code>wireless.poclab.disabled=1</code>），只更新 SSID/密码/加密方式并 commit UCI 与 hostapd.conf，保留 disabled=1；不启动 hostapd，不重载 mitmcap-wifi，不触发 mitmcap reload；WiFi 原本开启时仍正常重启 AP；首次创建新 WiFi 默认启用；保存成功提示区分 WiFi 当前关闭状态。
- <b>r25 小修与清理</b>：修正 setup 头部注释（空密码=开放网络）；补全 i18n（Wireless interface not found: %s 动态模板与 2.4G 冲突提示）；<code>set_wifi_enabled</code> 开启前校验 <code>u60_wifi.radio_2g.enabled=0</code>；settings.js 新增 toggling 标记避免 5s 轮询覆盖开关按钮禁用态；<code>setup remove</code> 在 U60 下清理空的 /etc/config/wireless；<code>deploy.sh check</code> 架构校验改为 aarch64\_generic。

---

## 4. 当前关键代码（r25 完整）

以下为当前适配后的关键文件完整代码（除 <code>build.sh</code> 展示 diff 外）。完整源码（含 <code>launcher.py</code>、<code>addon.py</code>、<code>deploy.sh</code>、packaging、runtime 等）见第 7 节附件 <code>mitmcap-patched-src-r25.zip</code>。

### 4.1 <code>build.sh</code>（适配 diff）

```diff
diff --git a/build.sh b/build.sh
index 42c583e..241091a 100755
--- a/build.sh
+++ b/build.sh
@@ -13,7 +13,7 @@ MITM_REPO=https://github.com/mitmproxy/mitmproxy.git
 MITM_COMMIT=70c61f8cb4a237e645400471307cbd97f5af0a4a
 MITM_PR=8731
 RUNTIME_VERSION=13.0.0_pre20261218-r2
-APP_VERSION=1.0.0-r14
+APP_VERSION=1.0.0-r25
 RUST=1.98.0
 RS_VERSION=0.12.16
 RS_SHA=4781c3b282a9cd2937e87d7db25ede8f22651f1961a92ec1ecd026b4fab5eb72
@@ -89,7 +89,8 @@ build_apk_tool() {
 	sed -i '' -e 's/apk_id_cache_resolve_user(idc, fi.uid)/APK_BLOB_STRLIT("root")/' \
 		-e 's/apk_id_cache_resolve_group(idc, fi.gid)/APK_BLOB_STRLIT("root")/' build/apk-tools/src/app_mkpkg.c
 	(
-		export PKG_CONFIG_PATH=/opt/homebrew/opt/openssl@3/lib/pkgconfig:/opt/homebrew/opt/zlib/lib/pkgconfig
+		BREW_PREFIX=$(brew --prefix)
+		export PKG_CONFIG_PATH="$(brew --prefix openssl@3)/lib/pkgconfig:$(brew --prefix zlib)/lib/pkgconfig"
 		cd build/apk-tools
 		VERSION=3.0.5 uvx meson setup ../apk-build -Ddocs=disabled -Dhelp=disabled -Ddefault_library=static \
 			-Durl_backend=wget -Dzstd=disabled -Dpython=disabled -Dtests=disabled -Dcrypto_backend=openssl
@@ -112,11 +113,11 @@ pack() {
 	python3 packaging/po2lmo.py luci-app-mitmcap/po/zh_Hans/mitmcap.po "$app/usr/lib/lua/luci/i18n/mitmcap.zh-cn.lmo"
 	clean_modes "$app"
 	clean_modes build/runtime
-	chmod 755 "$app"/etc/init.d/mitmcap "$app"/usr/libexec/rpcd/mitmcap "$app"/usr/libexec/mitmcap/{run,setup}
+	chmod 755 "$app"/etc/init.d/mitmcap "$app"/etc/init.d/mitmcap-wifi "$app"/usr/libexec/rpcd/mitmcap "$app"/usr/libexec/mitmcap/{ap,run,setup}
 	chmod 600 "$app"/etc/config/mitmcap
 
 	"$apk" mkpkg --xattrs=no --files build/runtime --output "dist/mitmcap-runtime-$RUNTIME_VERSION.apk" \
-		--info name:mitmcap-runtime --info "version:$RUNTIME_VERSION" --info arch:aarch64_cortex-a53 \
+		--info name:mitmcap-runtime --info "version:$RUNTIME_VERSION" --info arch:aarch64_generic \
 		--info "description:mitmproxy (main ${MITM_COMMIT:0:8}) with dependencies, built for musl" --info license:MIT --info origin:mitmcap \
 		--info url:https://mitmproxy.org/ --info maintainer:local --info 'depends:python3 libgcc1'
 	"$apk" mkpkg --xattrs=no --files "$app" --output "dist/luci-app-mitmcap-$APP_VERSION.apk" \
```

### 4.2 /etc/init.d/mitmcap-wifi（新增）

```bash
#!/bin/sh /etc/rc.common
# Dedicated capture AP for firmware whose radios are not managed by netifd (ZTE U60 Pro).

START=99
STOP=05
USE_PROCD=1

start_service() {
	[ -f /etc/mitmcap/hostapd.conf ] || return 0
	procd_open_instance
	procd_set_param command /usr/libexec/mitmcap/ap
	procd_set_param respawn 3600 5 0
	procd_set_param term_timeout 15
	procd_set_param stdout 1
	procd_set_param stderr 1
	procd_close_instance
}

service_stopped() {
	ip link set dev wlan0 down 2>/dev/null || :
	ip link set dev wlan0 nomaster 2>/dev/null || :
	iw dev wlan0 set type managed 2>/dev/null || :
	rm -rf /var/run/hostapd-mitmcap
}
```

### 4.3 /etc/init.d/mitmcap（修改后）

```bash
#!/bin/sh /etc/rc.common
# Capture service. All settings are passed to the instance as environment variables, so procd restarts it only when a setting actually changes.

START=99
STOP=05
USE_PROCD=1

RUN_DIR=/var/run/mitmcap

interface_ip() {
	ubus -S call "network.interface.$1" status 2>/dev/null |
		jsonfilter -q -e '@["ipv4-address"][0].address'
}

append_host() { ignore_hosts="$ignore_hosts${ignore_hosts:+ }$1"; }

start_service() {
	local enabled ports auto_passthrough max_flows max_mem body_limit save_dir save_max
	local ignore_hosts='' proxy_ip lan_ip device

	config_load mitmcap
	config_get_bool enabled main enabled 0
	[ "$enabled" = 1 ] || return 0

	proxy_ip=$(uci -q get network.poclab.ipaddr)
	proxy_ip=${proxy_ip%%/*}
	device=$(uci -q get network.poclab.device)
	[ -n "$proxy_ip" ] && [ -n "$device" ] || {
		logger -t mitmcap -p daemon.warn 'Capture WiFi not created yet, create it on the settings page'
		return 0
	}
	lan_ip=$(interface_ip lan)
	[ -n "$lan_ip" ] || lan_ip=$(uci -q get network.lan.ipaddr)
	lan_ip=${lan_ip%% *}
	lan_ip=${lan_ip%%/*}
	[ -n "$lan_ip" ] || return 1

	config_get ports main ports ''
	config_get_bool auto_passthrough main auto_passthrough 0
	config_get max_flows main max_flows 2000
	config_get max_mem main max_mem 64
	config_get body_limit main body_limit 1
	config_get save_dir main save_dir ''
	config_get save_max main save_max 1024
	config_list_foreach main ignore_host append_host

	mkdir -p "$RUN_DIR" /etc/mitmcap/ca
	chown root:mitmcap "$RUN_DIR"
	chmod 0770 "$RUN_DIR"
	# rpcd runs setup with a strict umask, so the directory may have been created without access for the mitmcap user.
	chmod 0755 /etc/mitmcap
	chown -R mitmcap:mitmcap /etc/mitmcap/ca
	chmod 0700 /etc/mitmcap/ca
	if [ ! -s "$RUN_DIR/token" ]; then
		(umask 027; hexdump -v -n 24 -e '1/1 "%02x"' /dev/urandom > "$RUN_DIR/token")
		chown root:mitmcap "$RUN_DIR/token"
	fi

	procd_open_instance
	procd_set_param command /usr/libexec/mitmcap/run
	procd_set_param env \
		MITMCAP_PROXY_IP="$proxy_ip" MITMCAP_DEVICE="$device" MITMCAP_WEB_IP="$lan_ip" \
		MITMCAP_HOSTNAME="$(uci -q get system.@system[0].hostname)" \
		MITMCAP_PORTS="$ports" MITMCAP_IGNORE_HOSTS="$ignore_hosts" \
		MITMCAP_AUTO_PASSTHROUGH="$auto_passthrough" \
		MITMCAP_MAX_FLOWS="$max_flows" MITMCAP_MAX_MEM="$max_mem" MITMCAP_BODY_LIMIT="$body_limit" \
		MITMCAP_SAVE_DIR="$save_dir" MITMCAP_SAVE_MAX="$save_max"
	procd_set_param respawn 3600 5 0
	procd_set_param term_timeout 15
	procd_set_param stdout 1
	procd_set_param stderr 1
	procd_close_instance
}

service_stopped() {
	# Normally run has already cleaned up after itself; this is a fallback so leftover rules cannot cut off network access.
	nft delete table inet mitmcap 2>/dev/null
	return 0
}

service_triggers() {
	procd_add_reload_trigger mitmcap
	procd_add_reload_interface_trigger lan
	procd_add_reload_interface_trigger poclab
}
```

### 4.4 /usr/libexec/mitmcap/ap（新增）

```bash
#!/bin/sh
# Prepare wlan0 and run the dedicated capture AP hostapd instance.
# Used on firmware that manages its radios outside netifd (ZTE U60 Pro: u60_wifi).

CONF=/etc/mitmcap/hostapd.conf
IFACE=wlan0

[ -f "$CONF" ] || exit 0
[ "$(uci -q get wireless.poclab.disabled || echo 0)" != 1 ] || exit 0
[ "$(uci -q get u60_wifi.radio_2g.enabled || echo 0)" != 1 ] || {
	logger -t mitmcap "2.4 GHz radio is in use by U60 WiFi, capture AP not started"
	exit 0
}

tries=0
until [ -d /sys/class/net/br-poclab ]; do
	tries=$((tries + 1))
	[ "$tries" -le 30 ] || {
		logger -t mitmcap 'Capture bridge not found, AP not started: br-poclab'
		exit 1
	}
	sleep 1 & wait $!
done

ip link set dev "$IFACE" down 2>/dev/null || :
iw dev "$IFACE" set type __ap || exit 1
ip link set dev "$IFACE" master br-poclab || exit 1
ip link set dev "$IFACE" up || exit 1

mkdir -p /var/run/hostapd-mitmcap
exec /usr/sbin/hostapd "$CONF"
```

### 4.5 /usr/libexec/mitmcap/run（修改后）

```bash
#!/bin/sh
# Start mitmweb and add the redirect rules only once its ports are ready; on exit, delete the rules before stopping the process so network access is never cut off.

PROXY_PORT=18080
WEB_PORT=8081
RUN_DIR=/var/run/mitmcap
child=''

log() { logger -t mitmcap "$*"; }
drop_rules() { nft delete table inet mitmcap 2>/dev/null; }
listening() { netstat -lnt 2>/dev/null | grep -qF "$1 "; }

finish() {
	trap '' TERM INT HUP
	drop_rules
	if [ -n "$child" ]; then
		kill "$child" 2>/dev/null
		wait "$child" 2>/dev/null
	fi
	rm -f "$RUN_DIR/pid" "$RUN_DIR/status.json"
	exit "$1"
}
trap 'finish 0' TERM INT HUP

# A previous abnormal exit may have left rules behind; clear them first.
drop_rules

# Accept only numbers and ranges in the port list, so arbitrary text cannot end up in the nft rules.
port_match='meta l4proto tcp'
if [ -n "$MITMCAP_PORTS" ]; then
	port_set=''
	for port in $(printf '%s' "$MITMCAP_PORTS" | tr ',' ' '); do
		if printf '%s' "$port" | grep -Eqx '[0-9]{1,5}(-[0-9]{1,5})?'; then
			port_set="$port_set${port_set:+, }$port"
		else
			log "Ignoring invalid port: $port"
		fi
	done
	[ -z "$port_set" ] || port_match="tcp dport { $port_set }"
fi

tries=0
until ip -4 addr show dev "$MITMCAP_DEVICE" 2>/dev/null | grep -qF "inet $MITMCAP_PROXY_IP/"; do
	tries=$((tries + 1))
	[ "$tries" -le 60 ] || { log "Interface not ready, retrying later: $MITMCAP_DEVICE"; finish 1; }
	sleep 1 & wait $!
done

export MITMCAP_PROXY_PORT=$PROXY_PORT MITMCAP_WEB_PORT=$WEB_PORT MITMCAP_RUN_DIR=$RUN_DIR
/usr/bin/python3 -s -E -u /usr/libexec/mitmcap/launcher.py &
child=$!
echo "$child" > "$RUN_DIR/pid"

tries=0
until listening "$MITMCAP_PROXY_IP:$PROXY_PORT" && listening "$MITMCAP_WEB_IP:$WEB_PORT"; do
	kill -0 "$child" 2>/dev/null || { log 'mitmweb failed to start, see the entries above'; finish 1; }
	tries=$((tries + 1))
	[ "$tries" -le 90 ] || { log 'Timed out waiting for mitmweb'; finish 1; }
	sleep 1 & wait $!
done

# 198.18.0.0/15 is OpenClash's fake-ip range and must not be added to bypass.
# Both chains run before OpenClash's TProxy (priority -150): redirected packets then target
# 192.168.50.1, which OpenClash returns early as a local network.
nft -f - <<NFT || { log 'Failed to load nft rules'; finish 1; }
table inet mitmcap {
	set bypass4 {
		type ipv4_addr
		flags interval
		elements = { 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16,
			172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/3 }
	}
	chain guard {
		type filter hook prerouting priority -170; policy accept;
		iifname != "$MITMCAP_DEVICE" return
		ip daddr $MITMCAP_PROXY_IP tcp dport $PROXY_PORT counter drop comment "block direct access to the proxy port"
		ip daddr != @bypass4 udp dport 443 counter reject comment "make HTTP/3 fall back to TCP"
	}
	chain capture {
		type nat hook prerouting priority -160; policy accept;
		iifname != "$MITMCAP_DEVICE" return
		meta nfproto != ipv4 return
		ip daddr @bypass4 return
		tcp dport 53 return
		$port_match counter redirect to :$PROXY_PORT
	}
}
NFT
log 'Capture started'

wait "$child"
code=$?
child=''
log "mitmweb exited (code $code), traffic now passes through uncaptured"
finish 1
```

### 4.6 /usr/libexec/rpcd/mitmcap（修改后）

```bash
#!/bin/sh
# Interface used by the LuCI pages.
. /usr/share/libubox/jshn.sh

RUN_DIR=/var/run/mitmcap
SETUP=/usr/libexec/mitmcap/setup

is_u60() {
	[ -f /etc/config/u60_wifi ] || return 1
	[ -z "$(uci show wireless 2>/dev/null | sed -n 's/^wireless\.\([^.]*\)=wifi-device$/\1/p')" ]
}

reply() { # success message
	json_init
	json_add_boolean ok "$1"
	json_add_string message "$2"
	json_dump
}

wifi_state() { # Sets wifi (on/starting/off) and clients, based on the driver's actual state rather than the configuration
	wifi=off clients=0
	local radio ifname
	radio=$(uci -q get wireless.poclab.device) || return
	[ "$(uci -q get wireless.poclab.disabled)" != 1 ] || return
	if [ "$radio" = u60_2g ] && is_u60; then
		[ -f /etc/mitmcap/hostapd.conf ] || return
		[ "$(uci -q get "wireless.$radio.disabled" || echo 0)" != 1 ] || return
		wifi=starting
		iw dev wlan0 info 2>/dev/null | grep -q 'type AP' || return
		[ "$(iw dev wlan0 info 2>/dev/null | sed -n 's/^[[:space:]]*ssid //p')" = "$(uci -q get wireless.poclab.ssid)" ] || return
		wifi=on
		clients=$(iw dev wlan0 station dump 2>/dev/null | grep -c '^Station ')
		return
	fi
	[ "$(uci -q get "wireless.$radio.disabled")" != 1 ] || return
	wifi=starting
	ifname=$(ubus call network.wireless status 2>/dev/null | jsonfilter -q -e '@[*].interfaces[@.section="poclab"].ifname')
	[ -n "$ifname" ] || return
	[ "$(ubus call "hostapd.$ifname" get_status 2>/dev/null | jsonfilter -q -e '@.status')" = ENABLED ] || return
	wifi=on
	clients=$(ubus call "hostapd.$ifname" get_clients 2>/dev/null | jsonfilter -q -e '@.clients[*].authorized' | grep -c true)
}

status() {
	wifi_state
	json_init
	json_add_boolean enabled "$(uci -q get mitmcap.main.enabled || echo 0)"
	pid=$(cat "$RUN_DIR/pid" 2>/dev/null)
	running=0
	[ -n "$pid" ] && kill -0 "$pid" 2>/dev/null && running=1
	json_add_boolean running "$running"
	capturing=0
	nft list table inet mitmcap >/dev/null 2>&1 && capturing=1
	json_add_boolean capturing "$capturing"
	json_add_int web_port 8081
	configured=0
	uci -q get wireless.poclab >/dev/null && uci -q get network.poclab >/dev/null && configured=1
	json_add_boolean configured "$configured"
	json_add_string ssid "$(uci -q get wireless.poclab.ssid)"
	json_add_string wifi "$wifi"
	json_add_int clients "$clients"
	json_add_string setup "$(cat "$RUN_DIR/setup.state" 2>/dev/null)"
	json_add_string stats "$(cat "$RUN_DIR/status.json" 2>/dev/null)"
	json_dump
}

wifi_get() {
	json_init
	json_add_string ssid "$(uci -q get wireless.poclab.ssid || echo PoC-Lab)"
	json_add_string radio "$(uci -q get wireless.poclab.device)"
	json_add_string key "$(uci -q get wireless.poclab.key)"
	json_add_array radios
	has_std=0
	for name in $(uci show wireless 2>/dev/null | sed -n 's/^wireless\.\([^.]*\)=wifi-device$/\1/p'); do
		has_std=1
		json_add_object ''
		json_add_string name "$name"
		json_add_string band "$(uci -q get "wireless.$name.band")"
		json_add_boolean disabled "$(uci -q get "wireless.$name.disabled" || echo 0)"
		json_close_object
	done
	if [ "$has_std" = 0 ] && is_u60; then
		json_add_object ''
		json_add_string name u60_2g
		json_add_string band 2g
		json_add_boolean disabled 0
		json_close_object
	fi
	json_close_array
	json_dump
}

wifi_set() {
	json_load "$1"
	json_get_vars ssid key radio
	# One value per line, so values must not contain newlines.
	case "$ssid$key$radio" in *'
'*) reply 0 'Values must not contain line breaks'; return ;; esac
	if ! error=$(printf '%s\n%s\n%s\n' "$ssid" "$key" "$radio" | "$SETUP" check 2>&1); then
		reply 0 "$error"
		return
	fi
	mkdir -p "$RUN_DIR"
	echo running > "$RUN_DIR/setup.state"
	# Reloading the network takes a while, so run it in the background and let the page poll for the result.
	(
		if error=$(printf '%s\n%s\n%s\n' "$ssid" "$key" "$radio" | "$SETUP" apply 2>&1 >/dev/null); then
			echo ok > "$RUN_DIR/setup.state"
		else
			printf 'error:%s\n' "$error" > "$RUN_DIR/setup.state"
		fi
	) </dev/null >/dev/null 2>&1 &
	reply 1 ''
}

set_enabled() {
	json_load "$1"
	json_get_var enabled enabled
	[ "$enabled" = 1 ] || enabled=0
	uci set "mitmcap.main.enabled=$enabled" && uci commit mitmcap
	/etc/init.d/mitmcap reload </dev/null >/dev/null 2>&1
	reply 1 ''
}

set_wifi_enabled() {
	json_load "$1"
	json_get_var enabled enabled
	[ "$enabled" = 1 ] || enabled=0
	local radio
	radio=$(uci -q get wireless.poclab.device) || { reply 0 'Capture WiFi not created yet'; return; }
	if [ "$radio" = u60_2g ] && is_u60; then
		if [ "$enabled" = 1 ]; then
			[ -f /etc/mitmcap/hostapd.conf ] || { reply 0 'Capture WiFi not created yet'; return; }
			[ "$(uci -q get u60_wifi.radio_2g.enabled || echo 0)" != 1 ] ||
				{ reply 0 'The 2.4 GHz radio is enabled in the U60 WiFi settings; turn it off first'; return; }
			uci -q delete wireless.poclab.disabled || :
			uci commit wireless
			/etc/init.d/mitmcap-wifi enable
			/etc/init.d/mitmcap-wifi restart </dev/null >/dev/null 2>&1
		else
			uci set wireless.poclab.disabled='1'
			uci commit wireless
			/etc/init.d/mitmcap-wifi stop </dev/null >/dev/null 2>&1
		fi
		reply 1 ''
		return
	fi
	if [ "$enabled" = 1 ]; then
		uci -q delete wireless.poclab.disabled || :
	else
		uci set wireless.poclab.disabled='1'
	fi
	uci commit wireless
	( [ -x /sbin/wifi ] && wifi reload >/dev/null 2>&1 ) || :
	reply 1 ''
}

clear_flows() {
	pid=$(cat "$RUN_DIR/pid" 2>/dev/null)
	if [ -n "$pid" ] && kill -USR1 "$pid" 2>/dev/null; then reply 1 ''; else reply 0 'Capture service is not running'; fi
}

text() { # field content
	json_init
	json_add_string "$1" "$2"
	json_dump
}

	case "$1" in
	list)
		echo '{"status":{},"wifi_get":{},"token":{},"log":{},"clear":{},"set_enabled":{"enabled":true},"set_wifi_enabled":{"enabled":true},"wifi_set":{"ssid":"","key":"","radio":""}}'
		;;
	call)
		read -r input
		case "$2" in
			status) status ;;
			wifi_get) wifi_get ;;
			wifi_set) wifi_set "$input" ;;
			set_enabled) set_enabled "$input" ;;
			set_wifi_enabled) set_wifi_enabled "$input" ;;
			clear) clear_flows ;;
			token) text token "$(cat "$RUN_DIR/token" 2>/dev/null)" ;;
			log) text log "$(logread | grep -E ' (mitmcap|run\[[0-9]+\]): ' | grep -v 'Using a plaintext password' | tail -n 100)" ;;
		esac
		;;
esac
```

### 4.7 /usr/libexec/mitmcap/setup（修改后）

```bash
#!/bin/sh
# Create, modify or remove the capture WiFi.
#   setup check   read three lines from stdin: WiFi name, password (empty means open network), band; validate only
#   setup apply   same input as above; validate, then apply
#   setup remove  remove all network configuration created by the plugin and restore the band's original state
set -eu

SUBNET=192.168.50
PROXY_PORT=18080
WEB_PORT=8081
PACKAGES='network wireless dhcp firewall'
STATE=/etc/mitmcap/state
U60_RADIO=u60_2g
U60_IFACE=wlan0

die() { echo "$1" >&2; exit 1; }
exists() { uci -q get "$1" >/dev/null; }

# The ZTE U60 Pro firmware manages its radios itself (u60_wifi), so there are no standard
# wifi-device sections to attach a wifi-iface to. In that case the capture AP runs as a
# dedicated hostapd instance on wlan0 (2.4 GHz), which is unused while u60 radio_2g is off.
is_u60() {
	[ -f /etc/config/u60_wifi ] || return 1
	[ -z "$(uci show wireless 2>/dev/null | sed -n 's/^wireless\.\([^.]*\)=wifi-device$/\1/p')" ]
}

# This firmware's OpenClash uses TPROXY in the mangle hook (priority -150), before a NAT redirect
# in the dstnat hook. Bypass OpenClash for the capture subnet so captured TCP reaches mitmproxy
# instead of being intercepted by Clash. OpenClash supports this via its access-control blacklist
# while lan_ac_mode is explicitly 0.
openclash_bypass_add() {
	exists openclash.config || return 0
	local mode changed=''
	mode=$(uci -q get openclash.config.lan_ac_mode || :)
	if [ -z "$mode" ]; then
		uci set openclash.config.lan_ac_mode='0'
		changed=1
	elif [ "$mode" != 0 ]; then
		logger -t mitmcap -p daemon.warn 'OpenClash access control is enabled; capture traffic may be intercepted by OpenClash'
		return 0
	fi
	if ! printf '%s\n' $(uci -q get openclash.config.lan_ac_black_ips 2>/dev/null) | grep -qxF "$SUBNET.0/24"; then
		uci add_list openclash.config.lan_ac_black_ips="$SUBNET.0/24"
		changed=1
	fi
	[ -n "$changed" ] || return 0
	uci commit openclash
	if [ "$(uci -q get openclash.config.enable || echo 0)" = 1 ] && pidof clash_meta >/dev/null 2>&1; then
		/etc/init.d/openclash reload firewall >/dev/null 2>&1 || :
	fi
}

openclash_bypass_remove() {
	exists openclash.config || return 0
	local changed=''
	if printf '%s\n' $(uci -q get openclash.config.lan_ac_black_ips 2>/dev/null) | grep -qxF "$SUBNET.0/24"; then
		uci del_list openclash.config.lan_ac_black_ips="$SUBNET.0/24"
		changed=1
		[ -n "$(uci -q get openclash.config.lan_ac_black_ips 2>/dev/null)" ] ||
			uci -q delete openclash.config.lan_ac_black_ips
	fi
	if [ -z "$(uci -q get openclash.config.lan_ac_black_ips 2>/dev/null)" ] &&
		[ "$(uci -q get openclash.config.lan_ac_mode || :)" = 0 ]; then
		uci -q delete openclash.config.lan_ac_mode
		changed=1
	fi
	[ -n "$changed" ] || return 0
	uci commit openclash
	if [ "$(uci -q get openclash.config.enable || echo 0)" = 1 ] && pidof clash_meta >/dev/null 2>&1; then
		/etc/init.d/openclash reload firewall >/dev/null 2>&1 || :
	fi
}

revert_all() {
	for section in network.poclab_dev network.poclab dhcp.poclab wireless.poclab \
		firewall.poclab firewall.poclab_wan firewall.poclab_dns firewall.poclab_dhcp \
		firewall.poclab_mitm firewall.poclab_web $touched; do
		uci -q revert "$section" || :
	done
}
touched=''

require_clean() {
	for pkg in $PACKAGES; do
		[ -z "$(uci changes "$pkg")" ] || die "Unapplied changes exist, apply or revert them first: $pkg"
	done
}

# List the WiFi networks other than poclab that are still enabled on a band.
active_ifaces() {
	uci show wireless 2>/dev/null | sed -n "s/^\(wireless\.[^.]*\)=wifi-iface$/\1/p" | while read -r iface; do
		[ "$iface" != wireless.poclab ] || continue
		[ "$(uci -q get "$iface.device" || :)" = "$1" ] || continue
		[ "$(uci -q get "$iface.disabled" || :)" != 1 ] || continue
		echo "$iface"
	done
}

remember() {
	mkdir -p /etc/mitmcap
	grep -qxF "$1" "$STATE" 2>/dev/null || echo "$1" >> "$STATE"
}

read_input() {
	IFS= read -r ssid || :
	IFS= read -r key || :
	IFS= read -r radio || :
}

validate() {
	bytes=$(printf '%s' "$ssid" | wc -c)
	[ "$bytes" -ge 1 ] && [ "$bytes" -le 32 ] || die 'WiFi name must be 1 to 32 bytes long'
	if [ -n "$key" ]; then
		bytes=$(printf '%s' "$key" | wc -c)
		[ "$bytes" -ge 8 ] && [ "$bytes" -le 63 ] || die 'WiFi password must be 8 to 63 characters long'
	fi
	printf '%s' "$radio" | grep -Eqx '[A-Za-z0-9_]+' || die 'Select a band'
	if [ "$radio" = "$U60_RADIO" ] && is_u60; then
		[ -d "/sys/class/net/$U60_IFACE" ] || die "Wireless interface not found: $U60_IFACE"
		[ "$(uci -q get u60_wifi.radio_2g.enabled || echo 0)" != 1 ] ||
			die 'The 2.4 GHz radio is enabled in the U60 WiFi settings; turn it off first'
	else
		[ "$(uci -q get "wireless.$radio" || :)" = wifi-device ] || die "Radio not found: $radio"
	fi
	for iface in $(uci show wireless 2>/dev/null | sed -n "s/^\(wireless\.[^.]*\)=wifi-iface$/\1/p"); do
		[ "$iface" != wireless.poclab ] || continue
		[ "$(uci -q get "$iface.ssid" || :)" != "$ssid" ] || die "Another WiFi already uses this name: $ssid"
	done
	if is_u60; then
		for sec in radio_2g radio_5g radio_6g; do
			[ "$(uci -q get "u60_wifi.$sec.ssid" || :)" != "$ssid" ] ||
				die "Another WiFi already uses this name: $ssid"
		done
	fi
	if ! exists network.poclab && ip -4 route show | grep -q "^$SUBNET\.0/24 "; then
		die "Subnet already in use: $SUBNET.0/24"
	fi
	require_clean
}

backup() {
	dir=/etc/mitmcap/backup
	[ ! -d "$dir" ] || return 0
	mkdir -p "$dir"
	chmod 0700 /etc/mitmcap/backup
	for pkg in $PACKAGES; do [ ! -f "/etc/config/$pkg" ] || cp -p "/etc/config/$pkg" "$dir/"; done
}

commit_changed() {
	for pkg in "$@"; do
		[ -z "$(uci changes "$pkg")" ] || uci commit "$pkg"
	done
}

apply() {
	backup
	trap revert_all EXIT
	if [ "$radio" = "$U60_RADIO" ] && is_u60 && [ ! -f /etc/config/wireless ]; then
		touch /etc/config/wireless
		chmod 600 /etc/config/wireless
	fi

	if ! exists network.poclab; then
		uci batch <<-UCI
			set network.poclab_dev=device
			set network.poclab_dev.name='br-poclab'
			set network.poclab_dev.type='bridge'
			set network.poclab_dev.bridge_empty='1'
			set network.poclab=interface
			set network.poclab.proto='static'
			set network.poclab.device='br-poclab'
			set network.poclab.ipaddr='$SUBNET.1/24'
			set network.poclab.delegate='0'
		UCI
	fi
	if ! exists dhcp.poclab; then
		uci batch <<-UCI
			set dhcp.poclab=dhcp
			set dhcp.poclab.interface='poclab'
			set dhcp.poclab.start='100'
			set dhcp.poclab.limit='50'
			set dhcp.poclab.leasetime='1h'
			set dhcp.poclab.ra='disabled'
			set dhcp.poclab.dhcpv6='disabled'
		UCI
	fi
	if is_u60; then
		# Give capture clients a real resolver: OpenClash fake-IP answers would send connections
		# to 198.18.0.0/15, which OpenClash intercepts before the capture redirect takes effect.
		uci -q get dhcp.poclab.dhcp_option 2>/dev/null | tr ' ' '\n' | grep -q '^6,' ||
			uci add_list dhcp.poclab.dhcp_option='6,223.5.5.5,119.29.29.29'
	fi
	# poclab_mitm: device connections are redirected to the router's own proxy port, and the zone rejects access to the router by default, so allow it.
	# Traffic connecting to that port directly is dropped by the nft guard chain.
	if ! exists firewall.poclab; then
		uci batch <<-UCI
			set firewall.poclab=zone
			set firewall.poclab.name='poclab'
			add_list firewall.poclab.network='poclab'
			set firewall.poclab.input='REJECT'
			set firewall.poclab.output='ACCEPT'
			set firewall.poclab.forward='REJECT'
			set firewall.poclab_wan=forwarding
			set firewall.poclab_wan.src='poclab'
			set firewall.poclab_wan.dest='wan'
			set firewall.poclab_dns=rule
			set firewall.poclab_dns.name='PoC-Lab DNS'
			set firewall.poclab_dns.src='poclab'
			set firewall.poclab_dns.proto='tcp udp'
			set firewall.poclab_dns.dest_port='53'
			set firewall.poclab_dns.target='ACCEPT'
			set firewall.poclab_dhcp=rule
			set firewall.poclab_dhcp.name='PoC-Lab DHCP'
			set firewall.poclab_dhcp.src='poclab'
			set firewall.poclab_dhcp.family='ipv4'
			set firewall.poclab_dhcp.proto='udp'
			set firewall.poclab_dhcp.dest_port='67'
			set firewall.poclab_dhcp.target='ACCEPT'
			set firewall.poclab_mitm=rule
			set firewall.poclab_mitm.name='PoC-Lab capture'
			set firewall.poclab_mitm.src='poclab'
			set firewall.poclab_mitm.family='ipv4'
			set firewall.poclab_mitm.proto='tcp'
			set firewall.poclab_mitm.dest_port='$PROXY_PORT'
			set firewall.poclab_mitm.target='ACCEPT'
		UCI
	fi
	# Allow opening LuCI and the capture list from the capture WiFi; the router's other ports and the main network stay isolated.
	lan_ip=$(uci -q get network.lan.ipaddr || :)
	lan_ip=${lan_ip%% *}
	lan_ip=${lan_ip%%/*}
	if [ -n "$lan_ip" ] && ! exists firewall.poclab_web; then
		uci batch <<-UCI
			set firewall.poclab_web=rule
			set firewall.poclab_web.name='PoC-Lab LuCI'
			set firewall.poclab_web.src='poclab'
			set firewall.poclab_web.family='ipv4'
			set firewall.poclab_web.proto='tcp'
			set firewall.poclab_web.dest_ip='$lan_ip'
			set firewall.poclab_web.dest_port='80 $WEB_PORT'
			set firewall.poclab_web.target='ACCEPT'
		UCI
	fi
	fw4 check >/dev/null 2>&1 || die 'Firewall check failed, nothing was changed'

	net_changed=$(uci changes network; uci changes dhcp; uci changes firewall)
	commit_changed network dhcp firewall
	if [ -n "$net_changed" ]; then
		ubus call network reload
		/etc/init.d/dnsmasq reload
		/etc/init.d/firewall reload
	fi

	old_radio=$(uci -q get wireless.poclab.device || :)
	wifi_was_off=''
	if [ "$(uci -q get wireless.poclab.disabled || :)" = 1 ]; then
		wifi_was_off=1
	fi
	if ! exists wireless.poclab; then
		uci set wireless.poclab=wifi-iface
		uci set wireless.poclab.mode='ap'
		uci set wireless.poclab.network='poclab'
		uci set wireless.poclab.isolate='1'
	fi
	uci set "wireless.poclab.device=$radio"
	uci set "wireless.poclab.ssid=$ssid"
	if [ -n "$key" ]; then
		uci set "wireless.poclab.key=$key"
		uci set wireless.poclab.encryption='psk2'
	else
		uci -q delete wireless.poclab.key || :
		uci set wireless.poclab.encryption='none'
	fi
	if [ -z "$wifi_was_off" ]; then
		uci -q delete wireless.poclab.disabled || :
	fi

	if [ "$radio" = "$U60_RADIO" ] && is_u60; then
		# Dedicated hostapd on wlan0 instead of netifd; the wireless section above is bookkeeping for LuCI/status.
		openclash_bypass_add
		key=$(uci -q get wireless.poclab.key || :)
		cc=$(uci -q get u60_wifi.global.country_code 2>/dev/null || echo CN)
		mkdir -p /etc/mitmcap
		(
			umask 077
			{
				printf '%s\n' \
					'driver=nl80211' \
					"interface=$U60_IFACE" \
					'bridge=br-poclab' \
					'ctrl_interface=/var/run/hostapd-mitmcap' \
					"ssid=$ssid" \
					'utf8_ssid=1' \
					"country_code=${cc:-CN}" \
					'hw_mode=g' \
					'channel=6' \
					'ieee80211n=1' \
					'wmm_enabled=1' \
					'ap_isolate=1'
				[ -z "$key" ] || printf '%s\n' \
					'wpa=2' \
					'wpa_key_mgmt=WPA-PSK' \
					'rsn_pairwise=CCMP' \
					"wpa_passphrase=$key"
			} > /etc/mitmcap/hostapd.conf
		)
		unset key
		commit_changed wireless
		trap - EXIT
		if [ -n "$wifi_was_off" ]; then
			/etc/init.d/mitmcap-wifi stop </dev/null >/dev/null 2>&1 || :
		else
			/etc/init.d/mitmcap-wifi enable
			/etc/init.d/mitmcap-wifi reload || /etc/init.d/mitmcap-wifi restart
			/etc/init.d/mitmcap reload
		fi
		return 0
	fi

	unset key

	if [ -z "$wifi_was_off" ] && [ "$(uci -q get "wireless.$radio.disabled" || :)" = 1 ]; then
		touched="$touched wireless.$radio.disabled"
		# Enabling a band also turns on its other WiFi networks (such as the system's default open WiFi), so disable and record them first.
		for iface in $(active_ifaces "$radio"); do
			touched="$touched $iface.disabled"
			uci set "$iface.disabled=1"
			remember "iface ${iface#wireless.}"
		done
		uci set "wireless.$radio.disabled=0"
		remember "radio $radio"
	fi

	# Turn on the WiFi only after the firewall is in effect, so devices cannot join before the isolation rules are in place.
	commit_changed wireless
	trap - EXIT
	if [ -n "$wifi_was_off" ]; then
		return 0
	fi
	if [ -n "$old_radio" ] && [ "$old_radio" != "$radio" ]; then wifi up "$old_radio"; fi
	wifi up "$radio"
	/etc/init.d/mitmcap reload
}

remove() {
	require_clean
	trap revert_all EXIT
	if [ -f /etc/mitmcap/hostapd.conf ]; then
		/etc/init.d/mitmcap-wifi stop 2>/dev/null || :
		/etc/init.d/mitmcap-wifi disable 2>/dev/null || :
		rm -f /etc/mitmcap/hostapd.conf
	fi
	radio=$(uci -q get wireless.poclab.device || :)
	for section in wireless.poclab dhcp.poclab network.poclab network.poclab_dev \
		firewall.poclab_web firewall.poclab_mitm firewall.poclab_dns firewall.poclab_dhcp firewall.poclab_wan firewall.poclab; do
		! exists "$section" || uci delete "$section"
	done
	radios=$radio
	if [ -f "$STATE" ]; then
		# If other WiFi networks are already in use on the band, keep it on and leave them untouched.
		for name in $(sed -n 's/^radio //p' "$STATE"); do
			exists "wireless.$name" || continue
			[ -z "$(active_ifaces "$name")" ] || continue
			touched="$touched wireless.$name.disabled"
			uci set "wireless.$name.disabled=1"
			for iface in $(sed -n 's/^iface //p' "$STATE"); do
				[ "$(uci -q get "wireless.$iface.device" || :)" = "$name" ] || continue
				touched="$touched wireless.$iface.disabled"
				uci -q delete "wireless.$iface.disabled" || :
			done
			[ "$name" = "$radio" ] || radios="$radios $name"
		done
	fi
	commit_changed $PACKAGES
	trap - EXIT
	rm -f "$STATE"
	if is_u60; then
		# Radios are managed by the U60 firmware; leave them alone. Remove the placeholder file apply created if it is still empty.
		[ -s /etc/config/wireless ] || rm -f /etc/config/wireless
	else
		for name in $radios; do wifi up "$name"; done
	fi
	ubus call network reload
	/etc/init.d/dnsmasq reload
	/etc/init.d/firewall reload
	openclash_bypass_remove
	rm -f /var/run/dnsmasq.*.br-poclab.dhcp
	# A firewall reload leaves the chains of a removed zone behind, empty and unused.
	for chain in $(nft list table inet fw4 2>/dev/null | sed -n 's/^[[:space:]]*chain \([a-z_]*_poclab\) {$/\1/p'); do
		nft delete chain inet fw4 "$chain" 2>/dev/null || :
	done
}

case "${1:-}" in
	check) read_input; validate ;;
	apply) read_input; validate; apply ;;
	remove) remove ;;
	*) die 'Usage: setup check|apply|remove' ;;
esac
```

### 4.8 /www/luci-static/resources/view/mitmcap/settings.js（修改后）

```javascript
'use strict';
'require view';
'require form';
'require rpc';
'require ui';
'require dom';
'require poll';
'require mitmcap.messages as messages';

const callStatus = rpc.declare({ object: 'mitmcap', method: 'status' });
const callWifiGet = rpc.declare({ object: 'mitmcap', method: 'wifi_get' });
const callWifiSet = rpc.declare({ object: 'mitmcap', method: 'wifi_set', params: [ 'ssid', 'key', 'radio' ] });
const callWifiEnable = rpc.declare({ object: 'mitmcap', method: 'set_wifi_enabled', params: [ 'enabled' ] });
const callLog = rpc.declare({ object: 'mitmcap', method: 'log', expect: { log: '' } });

const BANDS = { '2g': '2.4 GHz', '5g': '5 GHz', '6g': '6 GHz' };

const CSS = `
.mc-state { display:flex; align-items:center; gap:.5rem; flex:none }
.mc-dot { width:.5rem; height:.5rem; border-radius:50%; background:currentColor }
.mc-on .mc-dot { color:#2a9d5c } .mc-wait .mc-dot { color:#d9822b } .mc-off .mc-dot { color:#888 }
.mc-key { position:relative; display:inline-block; box-sizing:border-box; max-width:100%;
	width:var(--form-control-width, auto); min-width:min(100%, var(--form-control-min-width, 16rem)) }
.mc-key input { box-sizing:border-box; width:100% !important; min-width:0 !important; padding-right:2.75rem }
.mc-eye { position:absolute; top:0; right:0; bottom:0; width:2.75rem; height:auto; min-width:0; margin:0; padding:0; border:0;
	background:none; box-shadow:none; color:var(--muted-text, #888); cursor:pointer }
.mc-eye::before { content:''; position:absolute; inset:0; margin:auto; width:1.25rem; height:1.25rem; background:currentColor;
	-webkit-mask:var(--mc-icon) center/contain no-repeat; mask:var(--mc-icon) center/contain no-repeat;
	--mc-icon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z'/%3E%3Ccircle cx='12' cy='12' r='3'/%3E%3C/svg%3E") }
.mc-eye.mc-shown::before { --mc-icon:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z'/%3E%3Ccircle cx='12' cy='12' r='3'/%3E%3Cpath d='M3 3l18 18'/%3E%3C/svg%3E") }
.mc-foot { display:flex; justify-content:flex-end; padding:.25rem var(--section-inset, 1.25rem) 1.25rem }
.mc-head { display:flex; align-items:center; justify-content:space-between; gap:.75rem; padding-right:var(--section-inset, 1.25rem) }
.mc-head h3 { flex:1; background:none; box-shadow:none }
.mc-head-actions { display:flex; align-items:center; gap:.75rem; flex:none }
.mc-log { margin:0 var(--section-inset, 1.25rem) 1.25rem; padding:.5rem 0; max-height:20rem; overflow:auto;
	border-radius:var(--radius-control, 6px); background:rgba(127,127,127,.08); font-size:.8125rem; line-height:1.6 }
.mc-row { display:flex; gap:1rem; padding:.2rem 1rem }
.mc-row time { flex:none; color:var(--muted-text, #888); font-variant-numeric:tabular-nums }
.mc-row span { min-width:0; overflow-wrap:anywhere }
.mc-bad span { color:#d9622b }
.mc-none { padding:1.5rem 1rem; text-align:center; color:var(--muted-text, #888) }
`;

const MONTHS = { Jan: 1, Feb: 2, Mar: 3, Apr: 4, May: 5, Jun: 6, Jul: 7, Aug: 8, Sep: 9, Oct: 10, Nov: 11, Dec: 12 };

// "Wed Dec 23 13:18:54 2026 daemon.warn mitmcap: message" -> time, level, message
function parseLog(line) {
	const m = line.match(/^\w+ (\w+) +(\d+) (\d\d:\d\d:\d\d) \d+ \w+\.(\w+) [^]+: (.*)$/);
	if (!m)
		return { time: '', bad: false, message: line };
	return {
		time: '%02d-%02d %s'.format(MONTHS[m[1]] || 0, m[2], m[3]),
		bad: /^(warn|err|crit|alert|emerg)/.test(m[4]),
		message: messages.translate(m[5].replace(/^\[[\d:.]+\]\s*/, ''))
	};
}

function field(title, input, help) {
	return E('div', { class: 'cbi-value' }, [
		E('label', { class: 'cbi-value-title' }, [ title ]),
		E('div', { class: 'cbi-value-field' }, [
			input,
			help ? E('div', { class: 'cbi-value-description' }, [ help ]) : ''
		])
	]);
}

return view.extend({
	load() {
		return Promise.all([ callWifiGet(), callStatus() ]);
	},

	notify(message, type) {
		ui.addNotification(null, E('p', {}, [ message ]), type);
	},

	waitSetup(tries) {
		return new Promise(resolve => window.setTimeout(resolve, 2000))
			.then(() => callStatus().catch(() => null)) // Requests may fail briefly while the network reloads
			.then(status => {
				if (status && status.setup === 'ok')
					return this.notify(status.wifi === 'off'
						? _('WiFi settings saved. The WiFi is currently turned off.')
						: _('WiFi settings applied. The radio may need up to a minute to start.'), 'info');
				if (status && status.setup.startsWith('error:'))
					return this.notify(_('Failed to apply settings: %s').format(messages.translate(status.setup.slice(6).trim())), 'danger');
				if (tries <= 0)
					return this.notify(_('The changes have not finished applying. Check the log below.'), 'warning');
				return this.waitSetup(tries - 1);
			});
	},

	saveWifi() {
		return callWifiSet(this.ssid.value, this.key.value, this.radio.value).then(res => {
			if (!res.ok)
				return this.notify(messages.translate(res.message), 'danger');
			return this.waitSetup(30);
		});
	},

	toggleWifi() {
		if (this.toggling)
			return;
		const disable = this.status && this.status.wifi !== 'off';
		this.toggling = true;
		this.wifiButton.disabled = true;
		return callWifiEnable(disable ? 0 : 1).then(res => {
			if (!res.ok)
				return this.notify(messages.translate(res.message), 'danger');
			return callStatus().then(status => this.updateWifi(status));
		}).catch(() => this.notify(_('Request failed'), 'danger'))
			.finally(() => {
				this.toggling = false;
				this.wifiButton.disabled = false;
			});
	},

	refreshLog() {
		return callLog().then(log => {
			const rows = log.split('\n').filter(line => line).map(parseLog).reverse();
			dom.content(this.log, rows.length
				? rows.map(r => E('div', { class: 'mc-row' + (r.bad ? ' mc-bad' : '') },
					[ E('time', {}, [ r.time ]), E('span', {}, [ r.message ]) ]))
				: [ E('div', { class: 'mc-none' }, [ _('No log entries') ]) ]);
		});
	},

	updateWifi(status) {
		this.status = status;
		const state = messages.wifiState(status);
		const parts = [ state.label ];
		if (status.wifi === 'on')
			parts.push(_('Connected devices: %d').format(status.clients));
		this.wifiState.className = 'mc-state ' + state.class;
		this.wifiState.style.display = status.configured ? '' : 'none';
		dom.content(this.wifiState, [ E('span', { class: 'mc-dot' }), E('span', {}, [ parts.join(' · ') ]) ]);
		if (this.wifiButton) {
			const wifiOn = status.wifi !== 'off';
			this.wifiButton.textContent = wifiOn ? _('Turn WiFi off') : _('Turn WiFi on');
			this.wifiButton.className = 'btn cbi-button ' + (wifiOn ? 'cbi-button-negative' : 'cbi-button-positive');
			this.wifiButton.style.display = status.configured ? '' : 'none';
			this.wifiButton.disabled = this.toggling || status.setup === 'running';
		}
	},

	showKey(eye, visible) {
		this.key.type = visible ? 'text' : 'password';
		eye.classList.toggle('mc-shown', visible);
		eye.title = visible ? _('Hide WiFi password') : _('Show WiFi password');
		eye.setAttribute('aria-label', eye.title);
	},

	renderWifi(wifi, status) {
		this.wifiState = E('div', { class: 'mc-state' });
		this.wifiButton = E('button', { type: 'button', class: 'btn cbi-button cbi-button-neutral', click: ui.createHandlerFn(this, 'toggleWifi') });
		this.updateWifi(status);
		poll.add(() => callStatus().then(status => this.updateWifi(status)), 5);

		this.ssid = E('input', { type: 'text', class: 'cbi-input-text', maxlength: 32, value: wifi.ssid });
		this.key = E('input', {
			type: 'password', class: 'cbi-input-text', maxlength: 63, autocomplete: 'new-password',
			value: wifi.key, placeholder: _('Leave empty for open WiFi (no password)')
		});
		const eye = E('button', { type: 'button', class: 'mc-eye', click: () => this.showKey(eye, this.key.type === 'password') });
		this.showKey(eye, false);
		const preferred = wifi.radio || (wifi.radios.find(r => r.disabled) || wifi.radios[0] || {}).name;
		this.radio = E('select', { class: 'cbi-input-select' }, wifi.radios.map(r =>
			E('option', { value: r.name, selected: r.name === preferred ? '' : null },
				[ r.name === 'u60_2g'
					? _('2.4 GHz (wlan0, dedicated capture AP)')
					: (r.disabled ? _('%s (%s, currently off)') : '%s (%s)').format(BANDS[r.band] || r.band || _('Unknown band'), r.name) ])));

		return E('div', { class: 'cbi-section' }, [
			E('div', { class: 'mc-head' }, [
				E('h3', {}, [ _('Capture WiFi') ]),
				E('div', { class: 'mc-head-actions' }, [ this.wifiState, this.wifiButton ])
			]),
			E('div', { class: 'cbi-section-descr' }, [ _('Devices on this WiFi are captured automatically. It uses its own subnet, isolated from the main network.') ]),
			E('div', { class: 'cbi-section-node' }, [
				field(_('WiFi name'), this.ssid),
				field(_('Password'), E('div', { class: 'mc-key' }, [ this.key, eye ]),
					_('Leave empty to create an open WiFi without password; otherwise 8 to 63 characters.')),
				field(_('WiFi band'), this.radio, _('Saving restarts this radio and briefly disconnects its devices.'))
			]),
			E('div', { class: 'mc-foot' }, [
				E('button', { class: 'btn cbi-button cbi-button-apply', click: ui.createHandlerFn(this, 'saveWifi') },
					[ status.configured ? _('Save WiFi settings') : _('Create WiFi') ])
			])
		]);
	},

	renderLog() {
		this.log = E('div', { class: 'mc-log' }, [ E('div', { class: 'mc-none' }, [ _('Loading…') ]) ]);
		this.refreshLog();
		return E('div', { class: 'cbi-section' }, [
			E('div', { class: 'mc-head' }, [
				E('h3', {}, [ _('Capture log') ]),
				E('button', { class: 'btn cbi-button cbi-button-neutral', click: ui.createHandlerFn(this, 'refreshLog') }, [ _('Refresh') ])
			]),
			this.log
		]);
	},

	render([ wifi, status ]) {
		const m = new form.Map('mitmcap');
		const s = m.section(form.NamedSection, 'main', 'mitmcap', _('Capture options'), _('Click “Save & Apply” at the bottom of the page. Changes restart the capture and clear flows held in memory.'));
		let o;

		o = s.option(form.Flag, 'enabled', _('Enable capture'), _('When disabled, the WiFi keeps its internet access but is no longer captured.'));
		o.rmempty = false;

		o = s.option(form.Value, 'ports', _('Ports to capture'), _('Separate with spaces. Ranges are allowed, e.g. 80 443 8000-8999. Leave empty to capture all TCP traffic.'));
		o.placeholder = _('All ports');
		o.validate = (id, value) => {
			if (!value)
				return true;
			return value.trim().split(/[\s,]+/).every(p => {
				const m = p.match(/^(\d{1,5})(?:-(\d{1,5}))?$/);
				return m && +m[1] >= 1 && +(m[2] || m[1]) <= 65535 && +(m[2] || m[1]) >= +m[1];
			}) || _('Invalid port list');
		};

		o = s.option(form.DynamicList, 'ignore_host', _('Hosts not to decrypt'), _('Includes subdomains. These connections are forwarded as is and do not appear in the list.'));
		o.datatype = 'hostname';
		o.placeholder = 'example.com';

		o = s.option(form.Flag, 'auto_passthrough', _('Pass through pinned apps'), _('If a device trusts the certificate but a host keeps rejecting it, pass that host through for 10 minutes so the app keeps working.'));
		o.default = '0';
		o.rmempty = false;

		o = s.option(form.Value, 'max_flows', _('Maximum flows'), _('The oldest flows are removed beyond this limit, except marked ones.'));
		o.datatype = 'range(50,20000)';
		o.default = '2000';

		o = s.option(form.Value, 'max_mem', _('Flow memory limit (MB)'), _('Counts captured content only. mitmproxy itself needs about 80 MB more.'));
		o.datatype = 'range(8,256)';
		o.default = '64';

		o = s.option(form.Value, 'body_limit', _('Body size limit (MB)'), _('Larger request or response bodies are forwarded but not stored.'));
		o.datatype = 'range(1,32)';
		o.default = '1';

		o = s.option(form.Value, 'save_dir', _('Save to directory'), _('Optional. A directory on a USB drive is recommended; the mitmcap user needs write access. Leave empty to keep flows in memory only.'));
		o.placeholder = '/mnt/sda1/mitmcap';
		o.validate = (id, value) => !value || /^\/(mnt|tmp)\/[^\s]+$/.test(value) || _('Use a directory under /mnt or /tmp to avoid wearing out the internal flash');

		o = s.option(form.Value, 'save_max', _('Total size limit (MB)'), _('The oldest files are deleted beyond this limit.'));
		o.datatype = 'range(16,1048576)';
		o.default = '1024';
		o.depends({ save_dir: '', '!reverse': true });

		return m.render().then(node => E('div', { class: 'cbi-map' }, [
			E('style', {}, [ CSS ]),
			this.renderWifi(wifi, status),
			node,
			this.renderLog()
		]));
	}
});
```

### 4.9 /www/luci-static/resources/view/mitmcap/capture.js（修改后）

```javascript
'use strict';
'require view';
'require rpc';
'require poll';
'require ui';
'require dom';
'require mitmcap.messages as messages';

const callStatus = rpc.declare({ object: 'mitmcap', method: 'status' });
const callToken = rpc.declare({ object: 'mitmcap', method: 'token', expect: { token: '' } });
const callClear = rpc.declare({ object: 'mitmcap', method: 'clear' });
const callEnable = rpc.declare({ object: 'mitmcap', method: 'set_enabled', params: [ 'enabled' ] });
const callWifiEnable = rpc.declare({ object: 'mitmcap', method: 'set_wifi_enabled', params: [ 'enabled' ] });

function parseStats(status) {
	try { return JSON.parse(status.stats) || {}; } catch (e) { return {}; }
}

// Pass an array rather than a string: LuCI treats text inside an array as plain text, so captured domains are not interpreted as HTML.
function text(tag, attrs, value) {
	return E(tag, attrs, [ String(value) ]);
}

const CSS = `
.mc-root { display:block !important }
.mc-root > * { margin:0 !important }
.mc-disclaimer { padding-bottom:.5rem; font-size:.875rem }
.mc-bar { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem 1rem; padding-bottom:1.5rem }
.mc-state { display:flex; align-items:center; gap:.5rem; font-weight:bold }
.mc-dot { width:.5rem; height:.5rem; border-radius:50%; background:currentColor }
.mc-on .mc-dot { color:#2a9d5c } .mc-wait .mc-dot { color:#d9822b } .mc-off .mc-dot { color:#888 }
.mc-meta { display:flex; flex-wrap:wrap; gap:0 1rem }
.mc-actions { display:flex; gap:.5rem; margin-left:auto }
.mc-pass { margin:-.75rem 0 0; padding-bottom:.75rem; font-size:.8125rem; color:var(--muted-text, #888) }
.mc-pass summary { cursor:pointer }
.mc-pass ul { margin:.5rem 0 0; padding-left:1.25rem; max-height:10rem; overflow:auto }
.mc-frame { display:block; box-sizing:border-box; width:100%; border:1px solid rgba(128,128,128,.3); border-radius:6px; background:#fff }
.mc-empty { padding:4rem 1.25rem; text-align:center }
.mc-empty p { margin:0 0 1rem; padding:0 }
`;

return view.extend({
	handleSave: null,
	handleSaveApply: null,
	handleReset: null,

	load() {
		return callStatus();
	},

	openUrl(status) {
		return callToken().then(token => token
			? 'http://%s:%d/?token=%s'.format(window.location.hostname, status.web_port, encodeURIComponent(token))
			: null);
	},

	toggle(ev) {
		const enable = !this.status.enabled;
		const button = ev.currentTarget;
		button.disabled = true;
		return callEnable(enable).then(() => this.refresh()).finally(() => { button.disabled = false; });
	},

	toggleWifi(ev) {
		const disable = this.status.wifi !== 'off';
		const button = ev.currentTarget;
		button.disabled = true;
		return callWifiEnable(disable ? 0 : 1).then(res => {
			if (!res.ok)
				ui.addNotification(null, text('p', {}, messages.translate(res.message)), 'warning');
			return this.refresh();
		}).catch(() => ui.addNotification(null, text('p', {}, _('Request failed')), 'danger'))
			.finally(() => { button.disabled = false; });
	},

	clear() {
		return callClear().then(res => {
			if (!res.ok)
				ui.addNotification(null, text('p', {}, messages.translate(res.message)), 'warning');
		});
	},

	openWindow() {
		// Open the window synchronously first; opening it after the token arrives would be blocked by the browser.
		const win = window.open('', '_blank');
		return this.openUrl(this.status).then(url => {
			if (url && win)
				win.location.replace(url);
			else if (win)
				win.close();
		});
	},

	fit() {
		if (!this.frame.isConnected)
			return;
		const top = this.frame.getBoundingClientRect().top + window.scrollY;
		this.frame.style.height = Math.max(480, window.innerHeight - top - 24) + 'px';
	},

	showMessage(children) {
		this.frameKey = null;
		this.frame.removeAttribute('src');
		this.frame.style.display = 'none';
		this.message.style.display = '';
		dom.content(this.message, children);
	},

	showFrame() {
		// The old page's login becomes invalid after the process restarts, so reload when the process state changes.
		if (this.frameKey === 'on')
			return Promise.resolve();
		this.frameKey = 'on';
		return this.openUrl(this.status).then(url => {
			if (!url) {
				this.frameKey = null;
				return;
			}
			this.message.style.display = 'none';
			this.frame.style.display = '';
			this.frame.src = url;
			this.fit();
		});
	},

	update(status) {
		this.status = status;
		const stats = parseStats(status);
		const on = status.running && status.capturing;

		let label = _('Stopped'), state = 'mc-off';
		if (on) { label = _('Capturing'); state = 'mc-on'; }
		else if (status.enabled && status.configured) { label = _('Starting'); state = 'mc-wait'; }

		const meta = [];
		if (status.configured)
			meta.push(_('WiFi: %s').format(status.ssid),
				status.wifi === 'on' ? _('Connected devices: %d').format(status.clients) : messages.wifiState(status).label);
		if (on && stats.flows != null) {
			meta.push(_('%d flows').format(stats.flows), _('Memory: %d MB').format(Math.round(stats.rss / 1048576)));
			if (stats.saving)
				meta.push(_('Saving to file'));
		}
		dom.content(this.summary, [ E('span', { class: 'mc-dot' }), text('span', {}, label) ]);
		this.summary.className = 'mc-state ' + state;
		dom.content(this.meta, meta.map(item => text('span', {}, item)));

		this.toggleButton.textContent = status.enabled ? _('Stop capture') : _('Start capture');
		this.toggleButton.style.display = status.configured ? '' : 'none';
		const wifiOn = status.wifi !== 'off';
		this.wifiButton.textContent = wifiOn ? _('Turn WiFi off') : _('Turn WiFi on');
		this.wifiButton.className = 'btn cbi-button ' + (wifiOn ? 'cbi-button-negative' : 'cbi-button-positive');
		this.wifiButton.style.display = status.configured ? '' : 'none';
		this.clearButton.disabled = this.openButton.disabled = !on;

		const notes = [];
		if (on && stats.passthrough?.length)
			notes.push(E('details', { class: 'mc-pass' }, [
				text('summary', {}, _('Passed through undecrypted because of certificate pinning: %d').format(stats.passthrough.length)),
				E('ul', {}, stats.passthrough.map(p => text('li', {}, '%s (%s)'.format(p.host, p.client))))
			]));
		const signature = JSON.stringify([ on, stats.passthrough?.map(p => [ p.client, p.host ]) ]);
		if (signature !== this.noteSignature) {
			this.noteSignature = signature;
			dom.content(this.notes, notes);
			this.fit();
		}

		if (!status.configured)
			this.showMessage([
				text('p', {}, _('The capture WiFi has not been created yet.')),
				E('a', { class: 'btn cbi-button cbi-button-action', href: L.url('admin/services/mitmcap/settings') }, [ _('Create it') ])
			]);
		else if (!on)
			this.showMessage([ text('p', {}, status.enabled ? _('Starting, this usually takes 10 to 20 seconds. Traffic passes through uncaptured until then.') : _('Capture is stopped. Traffic on this WiFi passes through uncaptured.')) ]);
		else if (status.wifi === 'off')
			this.showMessage([ text('p', {}, _('The capture WiFi is turned off. Turn it on to capture traffic.')) ]);
		else if (window.location.protocol === 'https:')
			this.showMessage([ text('p', {}, _('This page was opened over HTTPS, so the browser blocks the embedded HTTP view. Use “Open in new window”, or access the router over HTTP.')) ]);
		else
			return this.showFrame();
	},

	refresh() {
		return callStatus().then(status => this.update(status));
	},

	render(status) {
		this.summary = E('div', { class: 'mc-state' });
		this.meta = E('div', { class: 'mc-meta' });
		this.wifiButton = E('button', { class: 'btn cbi-button cbi-button-neutral', click: ui.createHandlerFn(this, 'toggleWifi') });
		this.toggleButton = E('button', { class: 'btn cbi-button cbi-button-action', click: ui.createHandlerFn(this, 'toggle') });
		this.clearButton = E('button', { class: 'btn cbi-button cbi-button-neutral', click: ui.createHandlerFn(this, 'clear') }, [ _('Clear flows') ]);
		this.openButton = E('button', { class: 'btn cbi-button cbi-button-neutral', click: () => this.openWindow() }, [ _('Open in new window') ]);
		this.notes = E('div');
		this.message = E('div', { class: 'cbi-section mc-empty' });
		this.frame = E('iframe', { title: _('Captured flows'), class: 'mc-frame', style: 'display:none' });

		const root = E('div', { class: 'mc-root' }, [
			E('style', {}, [ CSS ]),
			text('p', { class: 'mc-disclaimer' },
				_('This project is an exploit for CVE-2026-114015, provided for education and research only. Unauthorized or malicious use is prohibited.')),
			E('div', { class: 'mc-bar' }, [
				this.summary, this.meta,
				E('div', { class: 'mc-actions' }, [ this.wifiButton, this.toggleButton, this.clearButton, this.openButton ])
			]),
			this.notes,
			this.message,
			this.frame
		]);

		window.addEventListener('resize', () => this.fit());
		this.update(status);
		poll.add(() => this.refresh(), 3);
		window.requestAnimationFrame(() => this.fit());
		return root;
	}
});
```

### 4.10 其他配置与辅助文件

<code>/etc/config/mitmcap</code>：

```txt
config mitmcap 'main'
	option enabled '1'
	option ports ''
	option auto_passthrough '0'
	option max_flows '2000'
	option max_mem '64'
	option body_limit '1'
	option save_dir ''
	option save_max '1024'
```

<code>/usr/share/luci/menu.d/luci-app-mitmcap.json</code>：

```json
{
	"admin/services/mitmcap": {
		"title": "EXP 114015",
		"order": 20,
		"action": { "type": "firstchild" },
		"depends": { "acl": [ "luci-app-mitmcap" ], "uci": { "mitmcap": true } }
	},
	"admin/services/mitmcap/capture": {
		"title": "Traffic Capture",
		"order": 10,
		"action": { "type": "view", "path": "mitmcap/capture" }
	},
	"admin/services/mitmcap/settings": {
		"title": "Capture Settings",
		"order": 20,
		"action": { "type": "view", "path": "mitmcap/settings" }
	}
}
```

<code>/usr/share/rpcd/acl.d/luci-app-mitmcap.json</code>：

```json
{
	"luci-app-mitmcap": {
		"description": "Grant access to WiFi capture",
		"read": {
			"ubus": { "mitmcap": [ "status", "log" ] },
			"uci": [ "mitmcap" ]
		},
		"write": {
			"ubus": { "mitmcap": [ "token", "clear", "set_enabled", "set_wifi_enabled", "wifi_get", "wifi_set" ] },
			"uci": [ "mitmcap" ]
		}
	}
}
```

<code>deploy.sh</code>（r25 diff）：

```diff
diff --git a/deploy.sh b/deploy.sh
index efd9b5f..ed1db5f 100755
--- a/deploy.sh
+++ b/deploy.sh
@@ -14,7 +14,7 @@ check() {
 	run sh -s <<-'REMOTE'
 		. /etc/openwrt_release
 		echo "System: $DISTRIB_ID $DISTRIB_RELEASE $DISTRIB_ARCH"
-		[ "$DISTRIB_ARCH" = aarch64_cortex-a53 ] || echo 'Warning: architecture mismatch, these packages will not work here.'
+		[ "$DISTRIB_ARCH" = aarch64_generic ] || echo 'Warning: architecture mismatch, these packages will not work here.'
 		echo; echo '== Memory and flash'; free -m 2>/dev/null || free; df -h /overlay /tmp
 		echo; echo '== Wireless (passwords omitted)'
 		uci show wireless | grep -E '=wifi-(device|iface)$|\.(ssid|device|network|disabled|encryption|band)='
```

<code>/www/luci-static/resources/mitmcap/messages.js</code>：

```javascript
'use strict';
'require baseclass';

// Backend scripts always output English, which is translated when the page displays it. Messages with parameters are listed here; %s marks the parameter position.
const TEMPLATES = [
	'Radio not found: %s',
	'Wireless interface not found: %s',
	'Another WiFi already uses this name: %s',
	'Subnet already in use: %s',
	'Unapplied changes exist, apply or revert them first: %s',
	'Ignoring invalid port: %s',
	'Interface not ready, retrying later: %s',
	'mitmweb exited (code %s), traffic now passes through uncaptured',
	'Save directory is missing or not writable by user mitmcap, not saving: %s'
].map(id => [ id, new RegExp('^' + id.split('%s').map(s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('(.+)') + '$') ]);

return baseclass.extend({
	translate(message) {
		for (const [ id, pattern ] of TEMPLATES) {
			const match = message.match(pattern);
			if (match)
				return _(id).format(match[1]);
		}
		return _(message);
	},

	wifiState(status) {
		return {
			on: { label: _('WiFi is on'), class: 'mc-on' },
			starting: { label: _('WiFi is starting'), class: 'mc-wait' }
		}[status.wifi] || { label: _('WiFi is off'), class: 'mc-off' };
	}
});
```

---

## 5. 验证记录

### 5.1 编译与部署

- 编译：<code>build.sh</code> all 成功，Rust/zig 交叉编译 mitmproxy\_rs 0.12.16 生成 musllinux\_1\_2\_aarch64 wheel；apk-tools 3.0.5 编译成功；产出 dist 两个 apk。
- 部署：ROUTER=root@192.168.0.1 ./<code>deploy.sh</code> install 成功；apk 安装后 OK: 136.3 MiB in 329 packages。
- 升级：luci-app-mitmcap 从 r20 依次升级到 r21、r22、r23、r24、r25 成功，post-upgrade 重启抓包服务并刷新 rpcd。
- 语法检查：sh -n（setup、rpcd、ap、init.d 脚本）、JS 语法解析（settings.js、capture.js）、jq（ACL JSON）均通过。

### 5.2 抓包功能（r20 初始验证）

- 服务：ubus call mitmcap status → enabled=true、running=true、capturing=true、configured=true、ssid=PoC-Lab、wifi=on、clients=1、setup=ok；stats 显示 flows/bytes 递增。
- 网络：br-poclab 存在 192.168.50.1/24；wlan0 为 AP PoC-Lab ch6；wlan2 为 AP ylm ch153；wlan0 master br-poclab、wlan2 master br-lan。
- nft：table inet mitmcap 加载成功；guard priority -170、capture nat priority -160；guard 中 192.168.50.1:18080 drop 计数增长；capture redirect 计数增长。
- OpenClash：lan\_ac\_black\_ips 集合含 192.168.50.0/24；openclash\_mangle 中 ip saddr @lan\_ac\_black\_ips return 计数增长；OpenClash 原有 5G/上网代理未受影响（路由器 curl [https://www.baidu.com](https://www.baidu.com) 200）。
- 抓包：netns 测试客户端 HTTP GET <code>example.com</code> 返回 200（577B），flows API 出现 GET 172.66.147.243 / 200；真实 iPhone 192.168.50.128 流量在 mitmweb 中解密出 h2 请求（<code>log.tpns.tencent.com</code> 等）。
- DHCP：udhcpc 测试获得 192.168.50.142/24、网关 192.168.50.1、DNS 223.5.5.5 119.29.29.29；dnsmasq --test 语法检查 OK。
- LuCI：/luci-static/resources/view/mitmcap/\{capture.js,settings.js\} 与 messages.js 均 200；/cgi-bin/luci/ 未登录返回 403 + x-luci-login-required（正常鉴权行为）。

### 5.3 WiFi 开关 / 开放 WiFi / 保存行为（r21–r25 验证）

- <b>r21 关闭 WiFi</b>：<code>ubus call mitmcap set_wifi_enabled '{"enabled":false}'</code> 返回 ok；status.wifi=off；wireless.poclab.disabled='1'；wlan0 恢复 managed/DOWN；PoC-Lab AP 消失；原 5G 热点 ylm 不受影响；mitmcap-wifi 状态为 inactive。
- <b>r21 开启 WiFi</b>：<code>enabled:true</code> 后约 2 秒 status.wifi=on；wlan0 恢复 AP；wlan0 master br-poclab；mitmcap-wifi 状态为 running；ylm 保持正常。
- <b>r22 按钮颜色</b>：路由器 HTTP 返回的 settings.js 与 capture.js 均包含 cbi-button-negative / cbi-button-positive 状态切换逻辑。
- <b>r23 开放 WiFi</b>：清空密码保存后 setup.state=ok；hostapd.conf 无 WPA 配置；wireless.poclab.encryption='none'；wlan0 开放 AP 可正常启动；随后恢复原密码配置并关闭 WiFi。
- <b>r24 关闭状态保存</b>：WiFi 关闭时保存设置，disabled 保持 1、wifi=off、wlan0 managed、mitmcap-wifi inactive、hostapd.conf 已更新；WiFi 开启后保存保持 wifi=on 且 AP 正常重启。
- <b>r25 小修验证</b>：sh -n 检查 setup/rpcd/mitmcap/mitmcap-wifi/ap、bash -n <code>deploy.sh</code>、node --check messages.js/settings.js 全部通过；<code>./build.sh</code> 产出 luci-app-mitmcap-1.0.0-r25.apk（25484 bytes）；<code>deploy.sh app</code> 升级成功（1.0.0-r24 → r25）；<code>deploy.sh check</code> 不再误报架构警告；路由器上 <code>setup check</code> 合法输入通过、非法频段返回 Radio not found: bad\_radio；lmo 已含“未找到无线接口”译文；ubus status 保持 wifi=off、setup=ok。U60 2.4G 冲突分支代码已加入，但未实际开启主 2.4G 触发（避免影响主网络）。
- <b>当前状态复核（2026-12-24 更新后）</b>：已安装 r25；SSID Public、开放网络、disabled=1；抓包服务停止；无 18080/8081 监听；无 table inet mitmcap；status setup=ok；设置页静态资源包含 cbi-button-negative 与 toggling 逻辑。

### 5.4 重启与卸载验证、清理

- 重启验证（2026-12-24，r25）：路由器重启后约 65 秒恢复；luci-app-mitmcap 1.0.0-r25 保持安装；S99mitmcap / S99mitmcap-wifi 自启链路在位；wireless.poclab.disabled=1 保持，WiFi 仍为关闭（wlan0 managed、wlan2 5G 热点 ylm 正常、mitmcap-wifi inactive、mitmcap active 无实例）；br-poclab 192.168.50.1/24 自动建立；无 nft table inet mitmcap、无 18080/8081 监听；OpenClash 运行且 lan\_ac\_mode=0 / 黑名单保持；CA 与 hostapd.conf 持久化；网络连通正常。注意 /var/run/mitmcap/setup.state 位于 tmpfs，重启后 status.setup 为空（正常）。
- 卸载 / 重装验证（2026-12-24，r25）：<code>deploy.sh</code> remove 后 luci-app-mitmcap、mitmcap-runtime 及 python3 依赖被卸载；rc.d 链接、mitmcap 用户/组、/etc/mitmcap、/etc/config/mitmcap、/var/run/mitmcap 均清除；network.poclab/poclab\_dev、dhcp.poclab、wireless.poclab、firewall.poclab\* 全部删除；OpenClash lan\_ac\_mode 与黑名单移除；wlan0 恢复 managed，wlan2 ylm 正常，br-poclab 消失，无残留 poclab 防火墙链，网络正常。随后 <code>deploy.sh</code> install 重装并重新创建 WiFi（Public、开放、u60\_2g），再恢复原 CA（SHA-256 一致）、关闭 WiFi 与抓包，最终状态与卸载前一致（status: enabled=false、running=false、capturing=false、configured=true、ssid=Public、wifi=off、setup=ok；OpenClash 黑名单与 lan\_ac\_mode=0 已恢复）。
- 清理：测试用临时备份与文件已清理；当前抓包停止时 nft 中无 table inet mitmcap。

---

## 6. 安装包与附件

最新版本为 <b>luci-app-mitmcap 1.0.0-r25</b>。Notion 不允许上传 .apk 扩展名，因此 apk 以同名 <code>apk.zip</code> 上传（下载解压后即原文件）。运行时包与 r20 时期相同，未变化。附件文件块见第 7 节。

### 6.1 最新附件（r25）

- <code>luci-app-mitmcap-1.0.0-r25.apk.zip</code>（内含 luci-app-mitmcap-1.0.0-r25.apk，25484 bytes，25 KiB）：最新插件包，包含 WiFi 开关按钮（颜色随状态变化）、开放 WiFi、关闭状态保存不自动启动等 r21–r24 改动，以及 r25 小修（注释、i18n、2.4G 冲突校验、轮询竞态、空 wireless 文件清理）。
- <code>mitmcap-patched-src-r25.zip</code>（59 KiB）：r25 适配后的完整源码（<code>build.sh</code>、<code>deploy.sh</code>、luci-app-mitmcap、packaging、runtime）及 mitmcap-adaptation-r25.patch（覆盖 r14→r25 全部改动；未跟踪的新文件已包含在源码目录中）。
- <code>mitmcap-runtime-13.0.0_pre20261218-r2.apk.zip</code>（17 MiB）：mitmproxy 运行时（aarch64\_generic，musllinux，依赖 python3、libgcc1），首次安装需要，后续未变。

### 6.2 SHA-256 校验值

```txt
luci-app-mitmcap-1.0.0-r25.apk 73049f6776ac80ace2957d0bc9919fbbd33cecfc1d947eb371a1c67f210a59a9 (25484 bytes)
luci-app-mitmcap-1.0.0-r25.apk.zip 24a3a0f30f5cb3856d10916543f686294a39affdac505e6a32706293aa688f38 (26 KiB)
mitmcap-patched-src-r25.zip 6f03ca47892999bdf95c659ac14ce14a8c7dffff605621d59b64ac24890f3260 (59 KiB)
mitmcap-runtime-13.0.0_pre20261218-r2.apk 81605e9111fd7b7f578c7480e3c399d809d7e92b80783e939311d235c0e7a96e (18079442 bytes)
mitmcap-runtime-13.0.0_pre20261218-r2.apk.zip（r20 时期上传，未变）
```

### 6.3 安装/更新命令

```txt
# 仅更新插件（r25）
apk add --allow-untrusted /tmp/luci-app-mitmcap-1.0.0-r25.apk
# 或本地 deploy.sh：
cd /Users/elio/tern/mitmproxy
ROUTER=root@192.168.0.1 ./deploy.sh app

# 全新安装（含运行时）：
apk update
apk add --allow-untrusted /tmp/mitmcap-runtime-13.0.0_pre20261218-r2.apk /tmp/luci-app-mitmcap-1.0.0-r25.apk
```

### 6.4 历史附件（r24、r20，保留备查）

- <code>luci-app-mitmcap-1.0.0-r24.apk.zip</code>（内含 r24 插件包，24504 bytes，25 KiB；r21–r24 改动）
- <code>mitmcap-patched-src-r24.zip</code>（58 KiB；r24 适配源码与 mitmcap-adaptation-r24.patch）
- <code>luci-app-mitmcap-1.0.0-r20.apk.zip</code>（内含 r20 插件包，24.1 KiB；旧版）
- <code>mitmcap-patched-src.zip</code>（r20 适配源码与 mitmcap-adaptation.patch）

## 7. 附件文件

### 7.1 最新附件（r25）

- <code>luci-app-mitmcap-1.0.0-r25.apk.zip</code>（r25 插件包）
- <code>mitmcap-patched-src-r25.zip</code>（r25 完整源码与补丁）
- <code>mitmcap-runtime-13.0.0_pre20261218-r2.apk.zip</code>（运行时，首次安装需要）

<file source="notion-file-block://4400a6c2-6e75-8158-ab88-e8addc538653/f39f387b-d8da-4718-98c3-654b58611ff1?space_id=f6814af7-3220-4ce0-908f-c71a9f4862f5&name=luci-app-mitmcap-1.0.0-r25.apk.zip" />

<file source="notion-file-block://4400a6c2-6e75-8156-b4b3-f5acf1a4146c/8a1c02db-cb06-4554-9560-db561578e33a?space_id=f6814af7-3220-4ce0-908f-c71a9f4862f5&name=mitmcap-patched-src-r25.zip" />

<file source="notion-file-block://4400a6c2-6e75-80f2-918a-cec760e59311/f443b29a-0bbc-4516-9ec4-d01fea2cbeec?space_id=f6814af7-3220-4ce0-908f-c71a9f4862f5&name=mitmcap-runtime-13.0.0_pre20261218-r2.apk.zip" />

### 7.2 历史附件（r24）

- <code>luci-app-mitmcap-1.0.0-r24.apk.zip</code>（r24 插件包）
- <code>mitmcap-patched-src-r24.zip</code>（r24 完整源码与补丁）

<file source="notion-file-block://4400a6c2-6e75-80cb-9ed4-dc54a61ef7f6/aa11c2cb-fb9a-4d50-8d20-6fa2085f9ecd?space_id=f6814af7-3220-4ce0-908f-c71a9f4862f5&name=luci-app-mitmcap-1.0.0-r24.apk.zip" />

<file source="notion-file-block://4400a6c2-6e75-80b6-8add-c0668a0a1dbb/02274073-7d15-410a-bbbe-3c42ab10f159?space_id=f6814af7-3220-4ce0-908f-c71a9f4862f5&name=mitmcap-patched-src-r24.zip" />

### 7.3 历史附件（r20）

- <code>luci-app-mitmcap-1.0.0-r20.apk.zip</code>（旧版 r20 插件包）
- <code>mitmcap-patched-src.zip</code>（r20 源码与补丁）

<file source="notion-file-block://4400a6c2-6e75-8097-9c4e-f352b0c4b88b/e67d8ef7-681e-4d00-b763-f6b6d6e40a70?space_id=f6814af7-3220-4ce0-908f-c71a9f4862f5&name=luci-app-mitmcap-1.0.0-r20.apk.zip" />

<file source="notion-file-block://4400a6c2-6e75-80be-80c0-d33e965807c6/2a44c8d4-8c66-448d-ad5c-614352e5de45?space_id=f6814af7-3220-4ce0-908f-c71a9f4862f5&name=mitmcap-patched-src.zip" />

> 页面 URL：[https://app.notion.com/p/CVE-2026-114015-OpenWrt-mitmcap-4400a6c26e7580e8afb7d2ae5b44e5bb](https://app.notion.com/p/4400a6c26e7580e8afb7d2ae5b44e5bb)
