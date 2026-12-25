#!/bin/bash
# Build both apks directly on macOS (Apple silicon).
#   ./build.sh        repackage only (after UI or script changes; takes seconds)
#   ./build.sh runtime  reassemble the runtime from already downloaded and compiled dependencies
#   ./build.sh mitm   rebuild mitmproxy from source, then assemble the runtime
#   ./build.sh all    rebuild mitmproxy_rs, mitmproxy and the runtime
# Requires rustup, uv and Homebrew's openssl@3. Intermediate files all live in build/ and can be deleted at any time.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$PWD
# mitmproxy is built from source. To upgrade, switch to a newer commit on main and update the version number and runtime/requirements.lock to match.
MITM_REPO=https://github.com/mitmproxy/mitmproxy.git
MITM_COMMIT=70c61f8cb4a237e645400471307cbd97f5af0a4a
MITM_PR=8731
RUNTIME_VERSION=13.0.0_pre20261218-r3
APP_VERSION=2.0.0-r17
RUST=1.98.0
RS_VERSION=0.12.16
RS_SHA=4781c3b282a9cd2937e87d7db25ede8f22651f1961a92ec1ecd026b4fab5eb72
# Same commit as the apk-tools used by ImmortalWrt 25.12.2.
APK_COMMIT=b5a31c0d865342ad80be10d68f1bb3d3ad9b0866
SITE=build/runtime/usr/lib/mitmcap/site-packages
mkdir -p build/src build/wheels dist

build_rs() { # There is no official musl build of mitmproxy_rs, so compile it ourselves with zig as the cross linker
	local tar=build/src/mitmproxy_rs-$RS_VERSION.tar.gz
	[ -f "$tar" ] || uvx --python 3.13 --with "maturin==1.17.0" pip download -q --no-deps \
		--no-binary :all: --no-build-isolation -d build/src "mitmproxy_rs==$RS_VERSION"
	echo "$RS_SHA  $tar" | shasum -a 256 -c -
	[ -d "${tar%.tar.gz}" ] || tar -xzf "$tar" -C build/src
	rustup target add aarch64-unknown-linux-musl --toolchain "$RUST"
	(
		cd "${tar%.tar.gz}"
		RUSTUP_TOOLCHAIN=$RUST CARGO_TARGET_DIR=$ROOT/build/cargo ZIG_GLOBAL_CACHE_DIR=$ROOT/build/zig-cache \
		CARGO_PROFILE_RELEASE_STRIP=symbols CARGO_PROFILE_RELEASE_DEBUG=false \
		RUSTFLAGS='-C target-feature=-crt-static' \
			uvx --python 3.13 --with ziglang==0.17.1 maturin@1.17.0 build --release --zig \
			--target aarch64-unknown-linux-musl --compatibility musllinux_1_2 -o "$ROOT/build/wheels"
	)
}

build_mitm() { # Build from a clean checkout of the pinned commit; the web frontend uses the compiled assets shipped in that commit
	local src=build/src/mitmproxy tree=build/src/mitmproxy-tree
	[ -d "$src" ] || git clone -q --filter=blob:none "$MITM_REPO" "$src"
	if ! git -C "$src" cat-file -e "$MITM_COMMIT^{commit}" 2>/dev/null; then
		# Try main first; fetch via MITM_PR only when the pinned commit exists solely on a PR branch.
		git -C "$src" fetch -q origin main
		if ! git -C "$src" cat-file -e "$MITM_COMMIT^{commit}" 2>/dev/null; then
			[ -n "$MITM_PR" ] || { echo "mitmproxy commit $MITM_COMMIT is not on main and MITM_PR is not set" >&2; exit 1; }
			git -C "$src" fetch -q origin "refs/pull/$MITM_PR/head"
			git -C "$src" cat-file -e "$MITM_COMMIT^{commit}" 2>/dev/null ||
				{ echo "Could not fetch mitmproxy commit $MITM_COMMIT (PR #$MITM_PR)" >&2; exit 1; }
		fi
	fi
	rm -rf "$tree" build/wheels/mitmproxy-*.whl
	mkdir -p "$tree"
	git -C "$src" archive "$MITM_COMMIT" | tar -xf - -C "$tree"
	uv build -q --wheel --python 3.13 -o build/wheels "$tree"
	rm -f build/wheels/.gitignore
}

fetch_wheels() {
	uvx --python 3.13 pip download -q --no-deps --require-hashes --only-binary=:all: \
		--implementation cp --python-version 3.13 --abi cp313 --abi abi3 --abi none \
		--platform musllinux_1_2_aarch64 --platform musllinux_1_1_aarch64 \
		-d build/wheels -r runtime/requirements.lock
}

assemble() { # A wheel is just a zip, so unpacking is enough; bytecode is platform-independent and only requires the same Python 3.13
	rm -rf build/runtime
	mkdir -p "$SITE"
	local whl
	for whl in build/wheels/*.whl; do unzip -q -o "$whl" -d "$SITE"; done
	rm -rf "$SITE"/*.data
	# Upstream index.html carries a stale dev-only stylesheet link that 404s; the hashed CSS is linked separately.
	local index="$SITE/mitmproxy/tools/web/index.html"
	if [ -f "$index" ] && grep -q 'src/css/vendor.less' "$index"; then
		grep -v 'src/css/vendor.less' "$index" > "$index.tmp"
		mv "$index.tmp" "$index"
	fi
	cp -R runtime/mitmproxy_linux "$SITE/"
	# OpenWrt's Python drops the standard library module webbrowser, but mitmweb imports it at startup.
	cp "$(uv run --no-project --python 3.13 python -c 'import webbrowser; print(webbrowser.__file__)')" "$SITE/"
	find "$SITE" -type d \( -name tests -o -name test -o -name __pycache__ \) -prune -exec rm -rf {} +
	uv run --no-project --python 3.13 python -m compileall -q -b --invalidation-mode unchecked-hash \
		-s build/runtime -p / "$SITE"
	find "$SITE" \( -name '*.py' -o -name '*.pyi' -o -name '*.c' -o -name '*.h' \) -delete
}

build_apk_tool() {
	[ ! -x build/apk-build/src/apk ] || return 0
	[ -d build/apk-tools ] || git clone -q https://gitlab.alpinelinux.org/alpine/apk-tools.git build/apk-tools
	git -C build/apk-tools checkout -q -f "$APK_COMMIT"
	# All packaged files are owned by root, so the Mac username does not leak in.
	sed -i '' -e 's/apk_id_cache_resolve_user(idc, fi.uid)/APK_BLOB_STRLIT("root")/' \
		-e 's/apk_id_cache_resolve_group(idc, fi.gid)/APK_BLOB_STRLIT("root")/' build/apk-tools/src/app_mkpkg.c
	(
		BREW_PREFIX=$(brew --prefix)
		export PKG_CONFIG_PATH="$(brew --prefix openssl@3)/lib/pkgconfig:$(brew --prefix zlib)/lib/pkgconfig"
		cd build/apk-tools
		VERSION=3.0.5 uvx meson setup ../apk-build -Ddocs=disabled -Dhelp=disabled -Ddefault_library=static \
			-Durl_backend=wget -Dzstd=disabled -Dpython=disabled -Dtests=disabled -Dcrypto_backend=openssl
		uvx --with ninja ninja -C ../apk-build
	)
}

clean_modes() {
	find "$1" -name .DS_Store -delete
	find "$1" -type d -exec chmod 755 {} +
	find "$1" -type f -exec chmod 644 {} +
}

pack() {
	local apk=build/apk-build/src/apk scripts=packaging/luci-app-mitmcap app=build/app
	rm -rf "$app" dist/*.apk
	cp -R luci-app-mitmcap/root "$app"
	find "$app" -name __pycache__ -prune -exec rm -rf {} +
	mkdir -p "$app/usr/lib/lua/luci/i18n"
	python3 packaging/po2lmo.py luci-app-mitmcap/po/zh_Hans/mitmcap.po "$app/usr/lib/lua/luci/i18n/mitmcap.zh-cn.lmo"
	clean_modes "$app"
	clean_modes build/runtime
	chmod 755 "$app"/etc/init.d/mitmcap "$app"/etc/init.d/mitmcap-wifi "$app"/usr/libexec/rpcd/mitmcap "$app"/usr/libexec/mitmcap/{ap,rules,run,setup}
	chmod 600 "$app"/etc/config/mitmcap

	"$apk" mkpkg --xattrs=no --files build/runtime --output "dist/mitmcap-runtime-$RUNTIME_VERSION.apk" \
		--info name:mitmcap-runtime --info "version:$RUNTIME_VERSION" --info arch:aarch64_generic \
		--info "description:mitmproxy (main ${MITM_COMMIT:0:8}) with dependencies, built for musl" --info license:MIT --info origin:mitmcap \
		--info url:https://mitmproxy.org/ --info maintainer:local --info 'depends:python3 libgcc1'
	"$apk" mkpkg --xattrs=no --files "$app" --output "dist/luci-app-mitmcap-$APP_VERSION.apk" \
		--info name:luci-app-mitmcap --info "version:$APP_VERSION" --info arch:noarch \
		--info "description:Capture traffic of a dedicated WiFi with mitmproxy and Apple location rewriting" --info license:AGPL-3.0-or-later --info origin:mitmcap \
		--info url:https://mitmproxy.org/ --info maintainer:local \
		--info 'depends:mitmcap-runtime luci-base firewall4' \
		--script "post-install:$scripts/post-install" --script "post-upgrade:$scripts/post-upgrade" \
		--script "pre-deinstall:$scripts/pre-deinstall" --script "post-deinstall:$scripts/post-deinstall"
	ls -lh dist/*.apk
}

case "${1:-}" in
	all) build_rs; fetch_wheels; build_mitm; assemble ;;
	mitm) build_mitm; assemble ;;
	runtime) assemble ;;
	'') [ -d "$SITE" ] || { echo 'Run ./build.sh all first' >&2; exit 1; } ;;
	*) sed -n '2,7p' "$0"; exit 1 ;;
esac
build_apk_tool
pack
