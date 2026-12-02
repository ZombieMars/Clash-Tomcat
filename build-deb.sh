#!/usr/bin/env bash
set -euo pipefail

# Build a cross-Ubuntu (18.04/20.04/22.04/24.04) .deb package.
# Usage: ./build-deb.sh [amd64|arm64]
ARCH="${1:-$(dpkg --print-architecture 2>/dev/null || echo amd64)}"
VERSION="1.0.0"
PKG_NAME="clash-tomcat"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/dist/${PKG_NAME}_${VERSION}_${ARCH}"

rm -rf "${BUILD_DIR}"
mkdir -p "${BUILD_DIR}/DEBIAN"
mkdir -p "${BUILD_DIR}/opt/${PKG_NAME}"
mkdir -p "${BUILD_DIR}/usr/local/bin"
mkdir -p "${BUILD_DIR}/usr/share/applications"
mkdir -p "${BUILD_DIR}/usr/share/icons/hicolor/scalable/apps"

cp -r "${SCRIPT_DIR}/clash_tomcat" "${BUILD_DIR}/opt/${PKG_NAME}/clash_tomcat"
chmod -R a+rX "${BUILD_DIR}/opt/${PKG_NAME}"
cp "${SCRIPT_DIR}/clash_tomcat/web/icon.svg" "${BUILD_DIR}/usr/share/icons/hicolor/scalable/apps/${PKG_NAME}.svg"

if [[ -f "${SCRIPT_DIR}/core/mihomo-linux-${ARCH}" ]]; then
  cp "${SCRIPT_DIR}/core/mihomo-linux-${ARCH}" "${BUILD_DIR}/usr/local/bin/mihomo"
  chmod 0755 "${BUILD_DIR}/usr/local/bin/mihomo"
fi

cat > "${BUILD_DIR}/usr/local/bin/clash-tomcat" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="/opt/${PKG_NAME}\${PYTHONPATH:+:\$PYTHONPATH}"
export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
exec python3 -m clash_tomcat.main "\$@"
EOF
chmod 0755 "${BUILD_DIR}/usr/local/bin/clash-tomcat"

cat > "${BUILD_DIR}/usr/share/applications/${PKG_NAME}.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Clash Tomcat
GenericName=Mihomo Proxy Client
Comment=Mihomo (Clash.Meta) Desktop Proxy Client
Exec=/usr/local/bin/clash-tomcat
Icon=${PKG_NAME}
Terminal=false
Categories=Network;Utility;
StartupNotify=true
EOF

cat > "${BUILD_DIR}/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: net
Priority: optional
Architecture: ${ARCH}
Depends: python3, python3-yaml, python3-gi, gir1.2-webkit2-4.1 | gir1.2-webkit2-4.0, libcap2-bin, curl, gzip
Recommends: gir1.2-ayatanaappindicator3-0.1 | gir1.2-appindicator3-0.1
Maintainer: Clash Tomcat Maintainers <noreply@example.com>
Description: Clash Tomcat - Mihomo (Clash.Meta) VPN client for Ubuntu 18.04-24.04
 Supports URL subscriptions, system proxy, TUN mode, and Rule/Global/Direct modes.
EOF

cat > "${BUILD_DIR}/DEBIAN/postinst" <<'EOF'
#!/usr/bin/env bash
set -e
if [ -x /usr/local/bin/mihomo ] && command -v setcap >/dev/null 2>&1; then
  setcap cap_net_admin,cap_net_bind_service,cap_net_raw=+ep /usr/local/bin/mihomo || true
fi
exit 0
EOF
chmod 0755 "${BUILD_DIR}/DEBIAN/postinst"

mkdir -p "${SCRIPT_DIR}/dist"
dpkg-deb --build "${BUILD_DIR}" "${SCRIPT_DIR}/dist/${PKG_NAME}_${VERSION}_${ARCH}.deb"
echo "Built: ${SCRIPT_DIR}/dist/${PKG_NAME}_${VERSION}_${ARCH}.deb"
