# Clash Tomcat

基于 **Mihomo（原 Clash.Meta）** 代理内核打造的轻量级 Ubuntu 代理客户端（界面参考 Clash Verge），专为 **Ubuntu 18.04 / 20.04 / 22.04 / 24.04** 及 **x86_64 / ARM64** 跨版本、跨架构稳定运行而设计。

---

## 核心优势

### 1. 全版本 Ubuntu 兼容，尤其对低版本（18.04 / 20.04）深度友好
- **告别 glibc 版本地狱**：主流基于高版本 Rust/Tauri 或 Electron 构建的代理客户端在 Ubuntu 18.04（`glibc 2.27`）、Ubuntu 20.04（`glibc 2.31`）上常因缺少高版本 `GLIBC` 符号或 `libwebkit2gtk-4.0 / 4.1` 依赖冲突而无法启动。
- **零编译原生运行**：客户端主体严格兼容 **Python 3.6+**（直接使用 Ubuntu 18.04–24.04 系统自带 Python，无需额外虚拟环境），搭配官方**静态链接 Go 版 Mihomo 内核**，不依赖宿主机 `glibc` 版本。
- **自适应图形组件**：桌面壳自动兼容 `WebKit2 4.1`（Ubuntu 24.04）与 `WebKit2 4.0`（Ubuntu 18.04 / 20.04 / 22.04），系统托盘自动适配 `AyatanaAppIndicator3` 与旧版 `AppIndicator3`。

### 2. 无图形化环境可用无头模式（`--headless`）
- 在 **Ubuntu Server、Docker 容器、纯 SSH 终端、工控机/机器人主控（Jetson / Raspberry Pi）** 等没有桌面环境的机器上，无需安装或启动图形桌面，可直接运行无头模式：
  ```bash
  clash-tomcat --headless
  ```
- 程序会在本地启动内嵌 Web 控制台（默认 `http://127.0.0.1:19098`），配合 SSH 端口转发即可在个人电脑浏览器中完整操作订阅导入、节点测速、模式切换与 TUN 开关：
  ```bash
  ssh -L 19098:127.0.0.1:19098 user@ubuntu-server
  # 然后在本地浏览器打开 http://127.0.0.1:19098
  ```

### 3. 双架构支持（x86_64 & aarch64 / arm64）
- 完整支持传统 `x86_64`（`amd64`，使用 `-compatible` 兼容指令集以覆盖老旧 CPU/虚拟机）与 `aarch64`（`arm64`，如 NVIDIA Jetson、树莓派、ARM 云服务器）。
- 已在 **Ubuntu 20.04 (x86_64 & Jetson ARM64 `4.9.337-tegra`)** 与 **Ubuntu 22.04 (x86_64)** 完成全流程实机验证。

### 4. 更多工程细节优化
- **MobaXterm / X11 转发零 EGL 报错**：默认禁用 WebKit2 EGL/DMABUF 硬件合成并自动启用软件渲染回退，避免远程 X11 转发出现 `Cannot get default EGL display` 崩溃或黑屏。
- **内置离线地理数据库**：安装包预置 `geoip.metadb`、`Country.mmdb`、`geoip.dat`、`geosite.dat`、`ASN.mmdb`，首次导入包含 `GEOIP` / `GEOSITE` 规则的订阅时 1 秒内完成初始化，不会因直连下载 GitHub MMDB 超时而卡死。
- **非 root 一键 TUN 模式**：自动通过 `setcap cap_net_admin,cap_net_bind_service,cap_net_raw=+ep` 授权 Mihomo 二进制文件（支持界面 `pkexec` 图形提权），无需以 `root` 身份运行整套客户端。

---

## 系统兼容矩阵

| Ubuntu 版本 | 架构支持 | 桌面 GUI (WebKit2) | 无头模式 (`--headless`) | 系统代理 / TUN |
| :--- | :--- | :--- | :--- | :--- |
| **Ubuntu 18.04 LTS** | `amd64` / `arm64` | WebKit2 4.0 + AppIndicator3 | 支持 | GNOME / TUN |
| **Ubuntu 20.04 LTS** | `amd64` / `arm64` | WebKit2 4.0 + Ayatana/AppIndicator3 | 支持 | GNOME / TUN |
| **Ubuntu 22.04 LTS** | `amd64` / `arm64` | WebKit2 4.0/4.1 + Ayatana | 支持 | GNOME / KDE / TUN |
| **Ubuntu 24.04 LTS** | `amd64` / `arm64` | WebKit2 4.1 + Ayatana | 支持 | GNOME / KDE / TUN |

---

## 功能特性

- **URL 订阅管理**：导入 Clash / Mihomo 订阅链接（自动解析 `Subscription-Userinfo` 流量/到期时间、`Content-Disposition` 文件名、`Profile-Update-Interval` 定时更新，兼容 Base64 包装 YAML），支持本地 `.yaml/.yml` 导入与在线 YAML 编辑校验。
- **代理模式切换**：支持 **规则（Rule）**、**全局（Global）**、**直连（Direct）** 一键热切换；支持策略组展开、节点选择、单节点与整组并发延迟测速。
- **系统代理接管**：自动配置 Ubuntu GNOME (`gsettings`) / KDE (`kwriteconfig5`/`6`) 系统代理及绕过列表，并生成 `~/.config/clash-tomcat/proxy.env` 供终端 `source` 使用。
- **TUN 虚拟网卡模式**：支持 `mixed` / `gvisor` / `system` 网络栈，自动注入 `dns-hijack` 与 Fake-IP DNS，全局接管 TCP/UDP 流量。
- **网站连通性测试**：内置 **Google、YouTube、Apple、X (Twitter)、Microsoft、GitHub、ChatGPT、Cloudflare、Bilibili、Baidu** 并发测速，并支持输入任意自定义 URL 测试（可选走代理端口或系统/TUN 直出）。
- **实时状态监控**：支持实时上传/下载速率、内存占用、活动连接管理、路由规则检索、内核实时日志、浅色/深色主题与中英双语切换。

---

## 快速安装

### 方式一：下载 `.deb` 安装包（推荐，内置 Mihomo 内核与离线规则库）

前往 [Releases](https://github.com/ZombieMars/Clash-Tomcat/releases) 下载对应架构的安装包：

```bash
# x86_64 (amd64)
sudo apt update && sudo apt install -y ./clash-tomcat_1.0.0_amd64.deb

# ARM64 (aarch64)
sudo apt update && sudo apt install -y ./clash-tomcat_1.0.0_arm64.deb
```

### 方式二：源码脚本安装

```bash
git clone https://github.com/ZombieMars/Clash-Tomcat.git
cd Clash-Tomcat
chmod +x install.sh uninstall.sh build-deb.sh
./install.sh
```

> 若从国内网络运行 `install.sh` 拉取 Mihomo 内核较慢，脚本会自动尝试镜像回退，也可手动指定镜像前缀：
> ```bash
> GITHUB_MIRROR=https://gh-proxy.com ./install.sh
> ```

---

## 使用方式

```bash
# 1. 启动桌面客户端（GTK3 + WebKit2 + 系统托盘）
clash-tomcat

# 2. 启动并最小化到系统托盘
clash-tomcat --silent

# 3. 无图形界面 / 服务器无头模式（仅启动后台核心与 Web 控制台）
clash-tomcat --headless
clash-tomcat --headless --port 19098

# 4. 使用系统默认浏览器打开控制面板
clash-tomcat --browser

# 5. 查看版本与当前架构
clash-tomcat --version
```

### 在终端中使用代理

开启系统代理后，在终端执行以下命令即可让 `curl`、`git`、`apt`、`pip` 等命令行工具走代理：

```bash
source ~/.config/clash-tomcat/proxy.env
```

---

## 自行打包 `.deb` 与运行测试

```bash
# 构建当前架构或指定架构 .deb（若 core/ 下放有 mihomo-linux-amd64 / arm64 则自动打入包内）
./build-deb.sh amd64
./build-deb.sh arm64

# 运行单元测试
python3 -m unittest discover -s tests -v
```

## 卸载

```bash
# apt 卸载（若通过 .deb 安装）
sudo apt remove -y clash-tomcat

# 脚本卸载（若通过 install.sh 安装）
./uninstall.sh
# 如需同时移除 /usr/local/bin/mihomo：
REMOVE_CORE=1 ./uninstall.sh
```

用户配置文件保存在 `~/.config/clash-tomcat`（可通过环境变量 `CLASH_TOMCAT_HOME` 自定义）。
