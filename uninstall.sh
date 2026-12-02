#!/usr/bin/env bash
set -euo pipefail

APP_NAME="clash-tomcat"

if [[ $EUID -ne 0 ]]; then
  exec sudo bash "$0" "$@"
fi

pkill -f "clash_tomcat.main" >/dev/null 2>&1 || true
rm -rf "/opt/${APP_NAME}"
rm -f "/usr/local/bin/clash-tomcat"
rm -f "/usr/share/applications/${APP_NAME}.desktop"
rm -f "/usr/share/icons/hicolor/scalable/apps/${APP_NAME}.svg"

if [[ "${REMOVE_CORE:-0}" == "1" ]]; then
  rm -f "/usr/local/bin/mihomo"
fi

echo "Uninstalled ${APP_NAME}. User config remains in ~/.config/clash-tomcat"
