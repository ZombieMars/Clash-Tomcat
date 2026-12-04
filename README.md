<div align="center">

<img src="docs/images/logo.png" alt="Clash Tomcat Logo" width="112" height="112" />

# Clash Tomcat

**专为 Ubuntu 18.04 – 24.04（x86_64 & ARM64）打造的 Mihomo（Clash.Meta）桌面与纯命令行代理客户端**

简体中文 | [English](README_EN.md)

[![Ubuntu](https://img.shields.io/badge/Ubuntu-18.04%20|%2020.04%20|%2022.04%20|%2024.04-E95420?logo=ubuntu&logoColor=white)](https://ubuntu.com/)
[![Arch](https://img.shields.io/badge/Arch-amd64%20%7C%20arm64-2563EB?logo=linux&logoColor=white)](#系统兼容矩阵)
[![Core](https://img.shields.io/badge/Core-Mihomo%20v1.19.34-4F46E5)](https://github.com/MetaCubeX/mihomo)
[![Headless](https://img.shields.io/badge/Mode-GUI%20%7C%20Headless%20%7C%20Pure%20CLI-10B981)](#纯命令行--无头模式cli--headless)
[![Release](https://img.shields.io/github/v/release/ZombieMars/Clash-Tomcat?color=3B82F6)](https://github.com/ZombieMars/Clash-Tomcat/releases)

</div>

---

## 核心优势

### 1. 全版本 Ubuntu 原生兼容，尤其对低版本（18.04 / 20.04）深度友好
- **彻底告别 `glibc` 版本冲突**：市面上多数基于高版本 Rust/Tauri 或 Electron 编译的客户端在 **Ubuntu 18.04 (`glibc 2.27`)**、**Ubuntu 20.04 (`glibc 2.31`)** 上常因缺少高版本 `GLIBC` 符号或 `libwebkit2gtk-4.0 / 4.1` 依赖冲突而无法运行。
- **零编译跨版本运行**：客户端核心严格兼容 **Python 3.6+**（直接使用 Ubuntu 18.04–24.04 系统自带 Python），配合官方**静态链接 Go 版 Mihomo 内核**，不依赖宿主机 `glibc` 版本。
- **自适应桌面图形组件**：桌面壳自动兼容 `WebKit2 4.1`（Ubuntu 24.04）与 `WebKit2 4.0`（Ubuntu 18.04 / 20.04 / 22.04），系统托盘自动适配 `AyatanaAppIndicator3` 与旧版 `AppIndicator3`；同时针对 Jetson Nano 等小屏设备（如 `640×480`）自动缩放窗口与响应式导航。

### 2. 无图形化环境可用无头模式 + 纯命令行全功能控制
- **无图形界面也能完整配置使用**：在 Ubuntu Server、Docker 容器、纯 SSH 终端或 Jetson 无头环境中，无需启动 X11/Wayland，即可：
  - 通过 **纯命令行子命令** 直接完成：启动/停止后台服务、填写订阅 URL、查看并切换代理节点、切换代理模式（`rule` / `global` / `direct`）、开关系统代理、开关 TUN 网卡模式与常用网站测速；
  - 或运行 **`clash-tomcat cli`** 进入交互式终端数字菜单；
  - 或运行 **`clash-tomcat --headless`** 启动 Web 控制台并通过 SSH 端口转发浏览器管理。

### 3. 双架构支持（x86_64 & aarch64 / arm64）
- 同时提供 `amd64`（采用 `-compatible` 兼容指令集，覆盖老旧 CPU 与虚拟机）与 `arm64`（适配 NVIDIA Jetson、树莓派、ARM 云服务器）自包含 `.deb` 安装包。
- 已在 **Ubuntu 20.04 (x86_64 & Jetson ARM64 `4.9.337-tegra`)** 与 **Ubuntu 22.04 (x86_64)** 完成全流程实机验证。

### 4. 更多工程级稳定性优化
- **内置离线地理数据库**：安装包预置 `geoip.metadb`、`Country.mmdb`、`geoip.dat`、`geosite.dat`、`ASN.mmdb`，首次导入包含 `GEOIP` / `GEOSITE` 规则的订阅秒级加载，不因直连下载 GitHub MMDB 超时卡死。
- **订阅 DoH 容灾解析**：当系统 `systemd-resolved` DNS 异常导致域名解析失败时，自动回退至基于 IP 的 DoH（`223.5.5.5` / `1.1.1.1`）解析并拉取 HTTPS 订阅。
- **MobaXterm / 远程 X11 零 EGL 报错**：默认禁用 WebKit2 EGL/DMABUF 硬件合成，避免远程 X11 出现 `Cannot get default EGL display` 崩溃或黑屏。
- **非 root 一键 TUN 模式**：安装时自动为 Mihomo 授予 `setcap cap_net_admin,cap_net_bind_service,cap_net_raw=+ep`（支持界面 `pkexec` 提权），普通用户即可开启虚拟网卡全局代理。

---

## 界面预览

<table>
  <tr>
    <td align="center"><b>概览页（浅色主题）</b></td>
    <td align="center"><b>代理节点与延迟测速（深色主题）</b></td>
  </tr>
  <tr>
    <td><img src="docs/images/overview-light.png" alt="Overview Light" /></td>
    <td><img src="docs/images/proxies-dark.png" alt="Proxies Dark" /></td>
  </tr>
  <tr>
    <td align="center"><b>URL 订阅管理与流量统计</b></td>
    <td align="center"><b>热门网站连通性并发测速</b></td>
  </tr>
  <tr>
    <td><img src="docs/images/profiles.png" alt="Profiles" /></td>
    <td><img src="docs/images/sitetest.png" alt="Site Test" /></td>
  </tr>
</table>

---

## 系统兼容矩阵

| Ubuntu 版本 | 架构支持 | 桌面 GUI (WebKit2) | 无头 Web / 纯 CLI | 系统代理 / TUN |
| :--- | :--- | :--- | :--- | :--- |
| **Ubuntu 18.04 LTS** | `amd64` / `arm64` | WebKit2 4.0 + AppIndicator3 | 支持 | GNOME / TUN |
| **Ubuntu 20.04 LTS** | `amd64` / `arm64` | WebKit2 4.0 + Ayatana/AppIndicator3 | 支持 | GNOME / TUN |
| **Ubuntu 22.04 LTS** | `amd64` / `arm64` | WebKit2 4.0/4.1 + Ayatana | 支持 | GNOME / KDE / TUN |
| **Ubuntu 24.04 LTS** | `amd64` / `arm64` | WebKit2 4.1 + Ayatana | 支持 | GNOME / KDE / TUN |

---

## 快速安装

### 方式一：下载 `.deb` 安装包（推荐，内置 Mihomo 内核与离线规则库）

前往 [GitHub Releases](https://github.com/ZombieMars/Clash-Tomcat/releases) 下载对应架构的 `.deb` 安装包：

```bash
# x86_64 (amd64)
sudo apt update && sudo apt install -y ./clash-tomcat_1.0.2_amd64.deb

# ARM64 (aarch64 / Jetson / Raspberry Pi)
sudo apt update && sudo apt install -y ./clash-tomcat_1.0.2_arm64.deb
```

### 方式二：源码脚本安装

```bash
git clone https://github.com/ZombieMars/Clash-Tomcat.git
cd Clash-Tomcat
chmod +x install.sh uninstall.sh build-deb.sh
./install.sh
```

> 若从国内网络运行 `install.sh` 下载 Mihomo 内核较慢，脚本会自动回退镜像，也可手动指定：`GITHUB_MIRROR=https://gh-proxy.com ./install.sh`

---

## 纯命令行 / 无头模式（CLI & Headless）

在没有桌面环境或通过 SSH 远程运维时，无需任何图形界面的纯命令行操作如下：

```bash
# 1. 启动 / 停止 / 查看后台服务状态
clash-tomcat start                        # 后台启动无头守护进程
clash-tomcat status                       # 查看内核、订阅、模式、系统代理、TUN 与实时速率
clash-tomcat restart                      # 重启 Mihomo 内核
clash-tomcat stop                         # 停止后台服务并恢复系统代理

# 2. 填写 URL 导入并管理订阅
clash-tomcat sub add "https://你的订阅链接" --name MySub
clash-tomcat sub list                     # 列出所有订阅及流量占用
clash-tomcat sub use MySub                # 切换启用指定订阅
clash-tomcat sub update                   # 更新所有远程订阅
clash-tomcat sub del MySub                # 删除订阅

# 3. 查看、选择与测速代理节点（支持忽略前后空格与模糊匹配）
clash-tomcat node list                    # 查看所有策略组和节点
clash-tomcat node list "手动选择"          # 查看指定策略组节点
clash-tomcat node select "手动选择" "日本 01"
clash-tomcat node test "手动选择"          # 对策略组内全部节点测速

# 4. 切换代理模式（规则 / 全局 / 直连）
clash-tomcat mode rule                    # 规则模式
clash-tomcat mode global                  # 全局模式
clash-tomcat mode direct                  # 直连模式

# 5. 打开或关闭系统代理 / TUN 网卡模式
clash-tomcat proxy on                     # 开启系统代理 (GNOME/KDE + proxy.env)
clash-tomcat proxy off                    # 关闭系统代理
clash-tomcat tun on                       # 开启 TUN 虚拟网卡模式（接管全机流量）
clash-tomcat tun off                      # 关闭 TUN 模式

# 6. 网站连通性测试 & 实时日志
clash-tomcat test                         # 一键测速 Google/YouTube/Apple/X/Microsoft 等
clash-tomcat test https://github.com      # 测试指定网址
clash-tomcat logs -n 50                   # 查看最近 50 条内核日志

# 7. 进入交互式终端数字菜单（不用记子命令）
clash-tomcat cli
```

如果仍希望通过浏览器操作无头服务器，可在本地执行 SSH 端口转发：

```bash
ssh -L 19098:127.0.0.1:19098 user@ubuntu-server
# 然后在本地浏览器打开 http://127.0.0.1:19098
```

---

## 桌面 GUI 模式与终端代理

```bash
clash-tomcat             # 启动桌面客户端（GTK3 + WebKit2 + 系统托盘）
clash-tomcat --silent    # 启动并最小化到托盘
clash-tomcat --headless  # 前台运行纯无头 Web 服务
clash-tomcat --browser   # 使用系统默认浏览器打开界面
```

在终端中让 `curl` / `git` / `apt` / `pip` 走代理：

```bash
source ~/.config/clash-tomcat/proxy.env
```

---

## 自行打包与单元测试

```bash
./build-deb.sh amd64
./build-deb.sh arm64
python3 -m unittest discover -s tests -v
```

## 卸载

```bash
sudo apt remove -y clash-tomcat    # 若通过 .deb 安装
./uninstall.sh                     # 若通过 install.sh 安装（加 REMOVE_CORE=1 同时删除内核）
```
