#!/bin/bash
# One-shot install for the U60 Pro mitmcap plugin.
# Requires SSH key login; override the router address with ROUTER (default root@192.168.0.1).
#   ./install.sh                               build missing packages, install, create capture WiFi (fresh installs start capture)
#   ./install.sh --no-wifi                     install packages only
#   ./install.sh --ssid Home --key secret123   create a WPA2 WiFi (key 8-63 chars; empty = open)
#   ./install.sh --build                       force a full rebuild (./build.sh all) first
# Options: --ssid NAME, --key PASSWORD, --radio BAND (default u60_2g), --no-wifi, --build, --help
set -euo pipefail
cd "$(dirname "$0")"

ROUTER=${ROUTER:-root@192.168.0.1}
SSID=${WIFI_SSID:-Public}
KEY=${WIFI_KEY:-}
RADIO=${WIFI_RADIO:-u60_2g}
NO_WIFI=${NO_WIFI:-0}
BUILD=${BUILD:-0}

usage() { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
	case "$1" in
		--ssid) SSID=${2:?--ssid requires a value}; shift 2 ;;
		--key) KEY=${2?--key requires a value}; shift 2 ;;
		--radio) RADIO=${2:?--radio requires a value}; shift 2 ;;
		--no-wifi) NO_WIFI=1; shift ;;
		--build) BUILD=1; shift ;;
		-h|--help) usage; exit 0 ;;
		*) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
	esac
done

run() { ssh -o BatchMode=yes -o ConnectTimeout=8 "$ROUTER" "$@"; }

# Build when packages are missing, or when --build is given.
app_apk=$(ls dist/luci-app-mitmcap-*.apk 2>/dev/null | head -n1 || true)
runtime_apk=$(ls dist/mitmcap-runtime-*.apk 2>/dev/null | head -n1 || true)
if [ "$BUILD" = 1 ] || [ -z "$app_apk" ] || [ -z "$runtime_apk" ]; then
	echo '== Building packages'
	if [ "$BUILD" = 1 ] || [ ! -d build/runtime/usr/lib/mitmcap/site-packages ]; then
		echo 'Full build: this compiles mitmproxy and can take a long time.'
		./build.sh all
	else
		./build.sh
	fi
fi

if ! run true >/dev/null 2>&1; then
	echo "Cannot reach $ROUTER over SSH (is key login configured?)" >&2
	exit 1
fi

echo '== Installing packages'
export ROUTER
./deploy.sh install

if [ "$NO_WIFI" = 1 ]; then
	echo '== Skipping capture WiFi creation (--no-wifi)'
	run 'ubus call mitmcap status'
	exit 0
fi

payload=$(python3 -c 'import json, sys; print(json.dumps({"ssid": sys.argv[1], "key": sys.argv[2], "radio": sys.argv[3]}, ensure_ascii=False))' "$SSID" "$KEY" "$RADIO")

echo "== Creating capture WiFi: ssid=$SSID radio=$RADIO key=$([ -n "$KEY" ] && echo set || echo open)"
result=$(printf '%s' "$payload" | run 'ubus call mitmcap wifi_set "$(cat)"')
if ! printf '%s' "$result" | grep -Eq '"ok"[[:space:]]*:[[:space:]]*true'; then
	echo 'Failed to create capture WiFi:' >&2
	printf '%s\n' "$result" >&2
	exit 1
fi

echo '== Waiting for setup to finish'
run 'i=0; while [ "$i" -lt 60 ]; do s=$(cat /var/run/mitmcap/setup.state 2>/dev/null || :); case "$s" in running|"") i=$((i+1)); sleep 1 ;; error:*) printf "%s\n" "$s"; exit 1 ;; *) printf "setup=%s\n" "$s"; exit 0 ;; esac; done; echo "Timed out waiting for setup.state" >&2; exit 1'

echo '== Capture WiFi and service status'
run 'ubus call mitmcap status'
