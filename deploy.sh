#!/bin/bash
# Requires SSH key login to be set up first. Override the router address with the ROUTER environment variable.
#   ./deploy.sh check      read-only preflight check, changes nothing
#   ./deploy.sh install    install or update both packages (the WiFi is created from the LuCI page)
#   ./deploy.sh app        update only the plugin itself
#   ./deploy.sh runtime    update only the mitmproxy runtime
#   ./deploy.sh remove     uninstall and remove everything the plugin created, including the CA certificate
set -euo pipefail
cd "$(dirname "$0")"
ROUTER=${ROUTER:-root@192.168.2.1}
run() { ssh -o BatchMode=yes -o ConnectTimeout=8 "$ROUTER" "$@"; }

check() {
	run sh -s <<-'REMOTE'
		. /etc/openwrt_release
		echo "System: $DISTRIB_ID $DISTRIB_RELEASE $DISTRIB_ARCH"
		[ "$DISTRIB_ARCH" = aarch64_cortex-a53 ] || echo 'Warning: architecture mismatch, these packages will not work here.'
		echo; echo '== Memory and flash'; free -m 2>/dev/null || free; df -h /overlay /tmp
		echo; echo '== Wireless (passwords omitted)'
		uci show wireless | grep -E '=wifi-(device|iface)$|\.(ssid|device|network|disabled|encryption|band)='
		echo; echo '== Existing poclab configuration'
		for p in network dhcp firewall; do uci show "$p" | grep '\.poclab' || :; done
		echo; echo '== Unapplied changes'; for p in network wireless dhcp firewall; do uci changes "$p" | sed 's/\(key=\).*/\1***/'; done
		echo; echo '== OpenClash'
		uci show openclash.config 2>/dev/null | grep -E '\.(enable|en_mode|operation_mode|router_self_proxy|enable_redirect_dns|lan_ac_mode|enable_udp_proxy)=' || echo 'Not installed'
		echo; echo '== nft prerouting chains'; nft list chain inet fw4 dstnat; nft list chain inet fw4 mangle_prerouting
		echo; echo '== Ports in use'; netstat -lnt | grep -E ':(18080|8081) ' || echo '18080 and 8081 are free'
		echo; echo '== Python'; apk list --installed 2>/dev/null | grep -E '^(python3|libgcc)' || echo 'Not installed'
	REMOTE
}

upload() {
	local f
	for f in "$@"; do
		run "cat > /tmp/$(basename "$f")" < "$f"
	done
}

install_pkgs() {
	local names=() f
	upload "$@"
	for f in "$@"; do names+=("/tmp/$(basename "$f")"); done
	run "apk update >/dev/null && apk add --allow-untrusted ${names[*]}; code=\$?; rm -f ${names[*]}; exit \$code"
}

case "${1:-check}" in
	check) check ;;
	install) install_pkgs dist/mitmcap-runtime-*.apk dist/luci-app-mitmcap-*.apk ;;
	runtime) install_pkgs dist/mitmcap-runtime-*.apk ;;
	app) install_pkgs dist/luci-app-mitmcap-*.apk ;;
	remove) run apk del luci-app-mitmcap mitmcap-runtime ;;
	*) sed -n '2,8p' "$0"; exit 1 ;;
esac
