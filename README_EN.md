<div align="center">

<img src="docs/images/logo.png" alt="Clash Tomcat Logo" width="112" height="112" />

# Clash Tomcat

**A Mihomo (Clash.Meta) Desktop & Headless CLI Proxy Client Built for Ubuntu 18.04 – 24.04 (x86_64 & ARM64)**

[简体中文](README.md) | English

[![Ubuntu](https://img.shields.io/badge/Ubuntu-18.04%20|%2020.04%20|%2022.04%20|%2024.04-E95420?logo=ubuntu&logoColor=white)](https://ubuntu.com/)
[![Arch](https://img.shields.io/badge/Arch-amd64%20%7C%20arm64-2563EB?logo=linux&logoColor=white)](#compatibility-matrix)
[![Core](https://img.shields.io/badge/Core-Mihomo%20v1.19.34-4F46E5)](https://github.com/MetaCubeX/mihomo)
[![Headless](https://img.shields.io/badge/Mode-GUI%20%7C%20Headless%20%7C%20Pure%20CLI-10B981)](#headless--pure-cli-mode)
[![Release](https://img.shields.io/github/v/release/ZombieMars/Clash-Tomcat?color=3B82F6)](https://github.com/ZombieMars/Clash-Tomcat/releases)

</div>

---

## Why Clash Tomcat?

### 1. Native Compatibility Across Ubuntu 18.04 / 20.04 / 22.04 / 24.04 (Especially Legacy LTS)
- **No `glibc` Version Lock-In**: Many Rust/Tauri or modern Electron proxy clients fail to launch on **Ubuntu 18.04 (`glibc 2.27`)** or **Ubuntu 20.04 (`glibc 2.31`)** due to newer `GLIBC` symbol requirements or `libwebkit2gtk-4.0` vs `4.1` ABI splits.
- **Zero-Compile Runtime**: Strictly compatible with **Python 3.6+** (ships out of the box on Ubuntu 18.04–24.04) paired with the official **statically-linked Go Mihomo core**.
- **Adaptive Desktop Shell**: Automatically selects `WebKit2 4.1` (Ubuntu 24.04) or `WebKit2 4.0` (Ubuntu 18.04–22.04), `AyatanaAppIndicator3` or legacy `AppIndicator3` tray icon, and scales gracefully down to small screens like `640×480` on Jetson Nano.

### 2. Full-Featured Headless & Pure CLI Control (No GUI Required)
- Ideal for **Ubuntu Server, Docker containers, SSH sessions, and headless ARM boards**:
  - Manage everything directly from the terminal: start/stop background daemon, import subscription URLs, list & select proxy nodes, switch proxy modes (`rule` / `global` / `direct`), toggle System Proxy, toggle TUN interface mode, and test website reachability.
  - Or launch **`clash-tomcat cli`** for a zero-memorization interactive terminal menu.
  - Or run **`clash-tomcat --headless`** to host the local Web dashboard (`127.0.0.1:19098`) over SSH port forwarding.

### 3. Dual Architecture (`x86_64` & `aarch64/arm64`)
- Self-contained `.deb` packages for both `amd64` (using `-compatible` instructions for broad CPU/VM support) and `arm64` (NVIDIA Jetson, Raspberry Pi, ARM servers).
- Real-device verified on **Ubuntu 20.04 (x86_64 & Jetson ARM64 `4.9.337-tegra`)** and **Ubuntu 22.04 (x86_64)**.

### 4. Production Reliability Details
- **Bundled Offline GeoData**: Ships with `geoip.metadb`, `Country.mmdb`, `geoip.dat`, `geosite.dat`, and `ASN.mmdb` so profiles with `GEOIP`/`GEOSITE` rules initialize in under a second without hanging on GitHub downloads.
- **DoH Fallback for Subscription Import**: Automatically falls back to IP-based DoH (`223.5.5.5` / `1.1.1.1`) if system `systemd-resolved` DNS fails.
- **MobaXterm / Remote X11 Friendly**: Disables WebKit2 EGL/DMABUF compositing to prevent `Cannot get default EGL display` errors over remote X11 forwarding.
- **Unprivileged TUN Mode**: Grants `setcap cap_net_admin,cap_net_bind_service,cap_net_raw=+ep` to `/usr/local/bin/mihomo` (with `pkexec` support in GUI) so non-root users can enable TUN mode cleanly.

---

## Screenshots

<table>
  <tr>
    <td align="center"><b>Overview (Light Theme)</b></td>
    <td align="center"><b>Proxies & Latency Test (Dark Theme)</b></td>
  </tr>
  <tr>
    <td><img src="docs/images/overview-light.png" alt="Overview Light" /></td>
    <td><img src="docs/images/proxies-dark.png" alt="Proxies Dark" /></td>
  </tr>
  <tr>
    <td align="center"><b>Subscription Management & Usage</b></td>
    <td align="center"><b>Concurrent Site Connectivity Test</b></td>
  </tr>
  <tr>
    <td><img src="docs/images/profiles.png" alt="Profiles" /></td>
    <td><img src="docs/images/sitetest.png" alt="Site Test" /></td>
  </tr>
</table>

---

## Compatibility Matrix

| Ubuntu Release | Architectures | Desktop GUI (WebKit2) | Headless Web / Pure CLI | System Proxy / TUN |
| :--- | :--- | :--- | :--- | :--- |
| **Ubuntu 18.04 LTS** | `amd64` / `arm64` | WebKit2 4.0 + AppIndicator3 | Supported | GNOME / TUN |
| **Ubuntu 20.04 LTS** | `amd64` / `arm64` | WebKit2 4.0 + Ayatana/AppIndicator3 | Supported | GNOME / TUN |
| **Ubuntu 22.04 LTS** | `amd64` / `arm64` | WebKit2 4.0/4.1 + Ayatana | Supported | GNOME / KDE / TUN |
| **Ubuntu 24.04 LTS** | `amd64` / `arm64` | WebKit2 4.1 + Ayatana | Supported | GNOME / KDE / TUN |

---

## Installation

### Option 1: Self-Contained `.deb` Package (Recommended)

Download the matching architecture from [GitHub Releases](https://github.com/ZombieMars/Clash-Tomcat/releases):

```bash
# x86_64 (amd64)
sudo apt update && sudo apt install -y ./clash-tomcat_1.0.0_amd64.deb

# ARM64 (aarch64 / Jetson / Raspberry Pi)
sudo apt update && sudo apt install -y ./clash-tomcat_1.0.0_arm64.deb
```

### Option 2: Install from Source

```bash
git clone https://github.com/ZombieMars/Clash-Tomcat.git
cd Clash-Tomcat
chmod +x install.sh uninstall.sh build-deb.sh
./install.sh
```

---

## Headless & Pure CLI Mode

Manage every feature directly from an SSH terminal without any GUI:

```bash
# 1. Start / Stop / Status
clash-tomcat start                        # Start background headless daemon
clash-tomcat status                       # Show core, profile, mode, proxy, TUN & traffic
clash-tomcat restart                      # Restart Mihomo core
clash-tomcat stop                         # Stop daemon & restore system proxy

# 2. Import & Manage Subscription URLs
clash-tomcat sub add "https://your-sub-url" --name MySub
clash-tomcat sub list                     # List profiles and traffic quota
clash-tomcat sub use MySub                # Switch active profile
clash-tomcat sub update                   # Update all remote subscriptions
clash-tomcat sub del MySub                # Delete a profile

# 3. List, Select & Benchmark Proxy Nodes (supports fuzzy/trimmed names)
clash-tomcat node list                    # Show all proxy groups and nodes
clash-tomcat node select "Proxy" "Japan 01"
clash-tomcat node test "Proxy"            # Test delay across group nodes

# 4. Switch Proxy Mode
clash-tomcat mode rule                    # Rule mode
clash-tomcat mode global                  # Global mode
clash-tomcat mode direct                  # Direct mode

# 5. Toggle System Proxy / TUN Mode
clash-tomcat proxy on                     # Enable GNOME/KDE system proxy + proxy.env
clash-tomcat proxy off                    # Disable system proxy
clash-tomcat tun on                       # Enable TUN virtual network interface
clash-tomcat tun off                      # Disable TUN mode

# 6. Site Connectivity Test & Logs
clash-tomcat test                         # Test Google, YouTube, Apple, X, Microsoft, etc.
clash-tomcat test https://github.com      # Test a custom URL
clash-tomcat logs -n 50                   # Print recent core logs

# 7. Interactive Terminal Menu
clash-tomcat cli
```

Forward the embedded Web UI over SSH if desired:

```bash
ssh -L 19098:127.0.0.1:19098 user@ubuntu-server
# Open http://127.0.0.1:19098 in your local browser
```

---

## Desktop GUI & Shell Proxy

```bash
clash-tomcat             # Launch desktop window (GTK3 + WebKit2 + Tray)
clash-tomcat --silent    # Start minimized to system tray
clash-tomcat --headless  # Foreground headless Web UI server
clash-tomcat --browser   # Open Web UI in default browser

# Enable proxy environment variables in current shell:
source ~/.config/clash-tomcat/proxy.env
```

## Build & Test

```bash
./build-deb.sh amd64
./build-deb.sh arm64
python3 -m unittest discover -s tests -v
```
