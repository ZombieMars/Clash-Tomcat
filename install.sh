#!/usr/bin/env bash
set -euo pipefail

APP_NAME="clash-tomcat"
INSTALL_DIR="/opt/${APP_NAME}"
BIN_LINK="/usr/local/bin/clash-tomcat"
CORE_BIN="/usr/local/bin/mihomo"
DESKTOP_FILE="/usr/share/applications/${APP_NAME}.desktop"
ICON_FILE="/usr/share/icons/hicolor/scalable/apps/${APP_NAME}.svg"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GITHUB_MIRROR="${GITHUB_MIRROR:-}"

echo "=== Clash Tomcat (Mihomo) Installer ==="

if [[ $EUID -ne 0 ]]; then
  echo "[*] Re-running with sudo..."
  exec sudo -E GITHUB_MIRROR="${GITHUB_MIRROR}" bash "$0" "$@"
fi

ARCH_RAW="$(uname -m)"
case "${ARCH_RAW}" in
  x86_64|amd64) ARCH="amd64" ;;
  aarch64|arm64) ARCH="arm64" ;;
  armv7l) ARCH="armv7" ;;
  *)
    echo "[!] Unsupported CPU architecture: ${ARCH_RAW}"
    exit 1
    ;;
esac
echo "[+] Detected architecture: ${ARCH_RAW} -> ${ARCH}"

if [[ -f /etc/os-release ]]; then
  . /etc/os-release
  echo "[+] Detected OS: ${PRETTY_NAME:-Ubuntu}"
fi

echo "[*] Installing system dependencies via apt..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-yaml python3-gi curl gzip libcap2-bin ca-certificates

# WebKit2GTK: 4.1 on Ubuntu 24.04+, 4.0 on Ubuntu 18.04/20.04/22.04
if apt-cache show gir1.2-webkit2-4.1 >/dev/null 2>&1; then
  apt-get install -y -qq gir1.2-webkit2-4.1 || true
elif apt-cache show gir1.2-webkit2-4.0 >/dev/null 2>&1; then
  apt-get install -y -qq gir1.2-webkit2-4.0 || true
fi

# System tray indicator: Ayatana on 22.04/24.04, legacy AppIndicator3 on 18.04/20.04
if apt-cache show gir1.2-ayatanaappindicator3-0.1 >/dev/null 2>&1; then
  apt-get install -y -qq gir1.2-ayatanaappindicator3-0.1 || true
elif apt-cache show gir1.2-appindicator3-0.1 >/dev/null 2>&1; then
  apt-get install -y -qq gir1.2-appindicator3-0.1 || true
fi

echo "[*] Installing application files to ${INSTALL_DIR}..."
rm -rf "${INSTALL_DIR}"
mkdir -p "${INSTALL_DIR}"
cp -r "${SCRIPT_DIR}/clash_tomcat" "${INSTALL_DIR}/clash_tomcat"
chmod -R a+rX "${INSTALL_DIR}"

cat > "${BIN_LINK}" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${INSTALL_DIR}\${PYTHONPATH:+:\$PYTHONPATH}"
export WEBKIT_DISABLE_COMPOSITING_MODE="\${WEBKIT_DISABLE_COMPOSITING_MODE:-1}"
export WEBKIT_DISABLE_DMABUF_RENDERER="\${WEBKIT_DISABLE_DMABUF_RENDERER:-1}"
exec python3 -m clash_tomcat.main "\$@"
EOF
chmod 0755 "${BIN_LINK}"

BUNDLED_CORE="${SCRIPT_DIR}/core/mihomo-linux-${ARCH}"
if [[ -f "${BUNDLED_CORE}" ]]; then
  echo "[*] Installing bundled Mihomo core from ${BUNDLED_CORE}..."
  cp "${BUNDLED_CORE}" "${CORE_BIN}.tmp"
  chmod 0755 "${CORE_BIN}.tmp"
  mv "${CORE_BIN}.tmp" "${CORE_BIN}"
  echo "[+] Installed Mihomo core: $(${CORE_BIN} -v | head -n1)"
elif [[ ! -x "${CORE_BIN}" ]]; then
  echo "[*] Downloading latest Mihomo (Clash.Meta) core for ${ARCH}..."
  API_URL="https://api.github.com/repos/MetaCubeX/mihomo/releases/latest"
  ASSET_URL="$(python3 - "${API_URL}" "${ARCH}" "${GITHUB_MIRROR}" <<'PYEOF'
import json, re, sys, urllib.request
api_url, arch, mirror = sys.argv[1], sys.argv[2], sys.argv[3].strip().rstrip("/")
req = urllib.request.Request(api_url, headers={"User-Agent": "clash-tomcat-installer"})
data = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
assets = {a["name"]: a["browser_download_url"] for a in data.get("assets", []) if "name" in a}
if arch == "amd64":
    pats = [r"^mihomo-linux-amd64-compatible-v[\d.]+\.gz$", r"^mihomo-linux-amd64-v1-v[\d.]+\.gz$", r"^mihomo-linux-amd64-v[\d.]+\.gz$"]
elif arch == "arm64":
    pats = [r"^mihomo-linux-arm64-v[\d.]+\.gz$"]
else:
    pats = [r"^mihomo-linux-armv7-v[\d.]+\.gz$"]
chosen_url = ""
for p in pats:
    for name, url in assets.items():
        if re.match(p, name):
            chosen_url = url
            break
    if chosen_url:
        break
if not chosen_url:
    sys.exit(1)
if mirror:
    chosen_url = mirror + "/" + chosen_url
print(chosen_url)
PYEOF
  )" || true

  if [[ -n "${ASSET_URL}" ]]; then
    TMP_GZ="/tmp/mihomo-download.gz"
    DOWNLOADED=0
    # Strip leading user mirror if already prefixed when iterating fallbacks
    RAW_URL="${ASSET_URL}"
    MIRROR_CANDIDATES=()
    if [[ -n "${GITHUB_MIRROR}" ]]; then
      MIRROR_CANDIDATES+=("")
    else
      MIRROR_CANDIDATES+=("" "https://gh-proxy.com" "https://ghfast.top")
    fi

    for M in "${MIRROR_CANDIDATES[@]}"; do
      TRY_URL="${RAW_URL}"
      if [[ -n "${M}" ]]; then
        TRY_URL="${M}/${RAW_URL}"
      fi
      echo "[*] Fetching ${TRY_URL}..."
      if curl -fL --retry 1 --connect-timeout 8 --speed-limit 10240 --speed-time 10 --max-time 300 "${TRY_URL}" -o "${TMP_GZ}"; then
        if gzip -dc "${TMP_GZ}" > "${CORE_BIN}.tmp" 2>/dev/null; then
          rm -f "${TMP_GZ}"
          chmod 0755 "${CORE_BIN}.tmp"
          mv "${CORE_BIN}.tmp" "${CORE_BIN}"
          DOWNLOADED=1
          break
        fi
      fi
      rm -f "${TMP_GZ}" "${CORE_BIN}.tmp"
    done

    if [[ "${DOWNLOADED}" == "1" ]]; then
      echo "[+] Installed Mihomo core: $(${CORE_BIN} -v | head -n1)"
    else
      echo "[!] Could not download Mihomo core automatically. You can download it from Settings -> Download Mihomo."
    fi
  else
    echo "[!] Could not resolve Mihomo release URL. You can download it later from Settings in the UI."
  fi
else
  echo "[+] Existing Mihomo core found at ${CORE_BIN}: $(${CORE_BIN} -v | head -n1 || true)"
fi

if [[ -x "${CORE_BIN}" ]]; then
  echo "[*] Granting TUN capabilities (CAP_NET_ADMIN) to ${CORE_BIN}..."
  setcap cap_net_admin,cap_net_bind_service,cap_net_raw=+ep "${CORE_BIN}" || true
fi

mkdir -p "$(dirname "${ICON_FILE}")"
cp "${INSTALL_DIR}/clash_tomcat/web/icon.svg" "${ICON_FILE}"

cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=Clash Tomcat
GenericName=Mihomo Proxy Client
Comment=Mihomo (Clash.Meta) Desktop Proxy Client
Exec=${BIN_LINK}
Icon=${APP_NAME}
Terminal=false
Categories=Network;Utility;
StartupNotify=true
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi

echo ""
echo "=== Installation Complete ==="
echo "Run desktop GUI:  clash-tomcat"
echo "Run headless web: clash-tomcat --headless"
