(function () {
  "use strict";

  var state = {
    currentPage: "home",
    appState: null,
    profiles: [],
    activeProfileId: "",
    proxiesData: null,
    collapsedGroups: {},
    logsPaused: false,
    editingProfileId: "",
    sitePresets: [],
    siteResults: {},
    lang: "zh"
  };

  var I18N = {
    zh: {
      nav_home: "概览",
      nav_proxies: "代理",
      nav_profiles: "订阅",
      nav_connections: "连接",
      nav_rules: "规则",
      nav_logs: "日志",
      nav_sitetest: "网站测试",
      nav_settings: "设置",
      sitetest_title: "网站连通性测试",
      btn_test_all_sites: "一键测试全部",
      btn_test_custom: "测试自定义网站",
      home_title: "概览",
      btn_restart_core: "重启内核",
      core_missing_title: "未检测到 Mihomo 代理内核",
      core_missing_desc: "请点击右侧按钮自动下载适配当前架构的最新 Mihomo 内核，或在终端运行 install.sh。",
      btn_download_core: "下载 / 更新 Mihomo",
      card_proxy_mode: "代理模式",
      mode_rule: "规则 Rule",
      mode_global: "全局 Global",
      mode_direct: "直连 Direct",
      mode_rule_short: "规则",
      mode_global_short: "全局",
      mode_direct_short: "直连",
      card_network_proxy: "网络接管",
      sys_proxy_label: "系统代理 (System Proxy)",
      tun_label: "TUN 模式 (虚拟网卡)",
      btn_auth_tun: "授权 TUN",
      stat_upload: "上传速率",
      stat_download: "下载速率",
      stat_memory: "内存占用",
      stat_port: "混合代理端口",
      card_active_profile: "当前订阅配置",
      btn_manage: "管理订阅",
      no_active_profile: "暂未导入订阅配置，请前往“订阅”页面导入 URL。",
      card_terminal_proxy: "终端代理命令",
      btn_copy: "复制命令",
      terminal_proxy_desc: "在 Ubuntu 终端执行以下命令即可让 curl / git / apt / pip 走代理：",
      btn_import_local: "本地 / YAML 导入",
      btn_update_all: "全部更新",
      use_proxy: "走代理",
      btn_import: "导入",
      btn_close_all: "全部断开",
      col_host: "目标主机",
      col_network: "类型",
      col_rule: "规则",
      col_chains: "代理链路",
      col_traffic: "上传 / 下载",
      col_rule_type: "类型",
      col_payload: "匹配内容",
      col_policy: "目标策略",
      btn_clear: "清空",
      btn_save_settings: "保存并应用",
      btn_quit: "退出软件",
      sec_mihomo_settings: "Mihomo 内核设置",
      sec_verge_settings: "客户端与内核管理",
      sec_core_mgmt: "Mihomo 内核信息",
      btn_flush_fakeip: "清空 Fake-IP 缓存"
    },
    en: {
      nav_home: "Home",
      nav_proxies: "Proxies",
      nav_profiles: "Profiles",
      nav_connections: "Connections",
      nav_rules: "Rules",
      nav_logs: "Logs",
      nav_sitetest: "Site Test",
      nav_settings: "Settings",
      sitetest_title: "Website Connectivity Test",
      btn_test_all_sites: "Test All Sites",
      btn_test_custom: "Test Custom URL",
      home_title: "Overview",
      btn_restart_core: "Restart Core",
      core_missing_title: "Mihomo Core Not Found",
      core_missing_desc: "Click Download to fetch the latest Mihomo release for your CPU architecture.",
      btn_download_core: "Download / Update Mihomo",
      card_proxy_mode: "Proxy Mode",
      mode_rule: "Rule",
      mode_global: "Global",
      mode_direct: "Direct",
      mode_rule_short: "Rule",
      mode_global_short: "Global",
      mode_direct_short: "Direct",
      card_network_proxy: "Network Takeover",
      sys_proxy_label: "System Proxy",
      tun_label: "TUN Mode",
      btn_auth_tun: "Authorize TUN",
      stat_upload: "Upload",
      stat_download: "Download",
      stat_memory: "Memory",
      stat_port: "Mixed Port",
      card_active_profile: "Active Profile",
      btn_manage: "Manage",
      no_active_profile: "No active profile yet. Go to Profiles to import a subscription URL.",
      card_terminal_proxy: "Terminal Proxy",
      btn_copy: "Copy",
      terminal_proxy_desc: "Run in Ubuntu terminal to proxy curl / git / apt / pip:",
      btn_import_local: "Import Local / YAML",
      btn_update_all: "Update All",
      use_proxy: "Via Proxy",
      btn_import: "Import",
      btn_close_all: "Close All",
      col_host: "Host",
      col_network: "Type",
      col_rule: "Rule",
      col_chains: "Chain",
      col_traffic: "Up / Down",
      col_rule_type: "Type",
      col_payload: "Payload",
      col_policy: "Policy",
      btn_clear: "Clear",
      btn_save_settings: "Save & Apply",
      btn_quit: "Quit",
      sec_mihomo_settings: "Mihomo Core Settings",
      sec_verge_settings: "Client & Core Management",
      sec_core_mgmt: "Mihomo Core Info",
      btn_flush_fakeip: "Flush Fake-IP Cache"
    }
  };

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatBytes(bytes) {
    var n = Number(bytes || 0);
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    if (n < 1024 * 1024 * 1024) return (n / (1024 * 1024)).toFixed(2) + " MB";
    return (n / (1024 * 1024 * 1024)).toFixed(2) + " GB";
  }

  function formatTime(ts) {
    if (!ts) return "--";
    var d = new Date(Number(ts) * 1000);
    return d.toLocaleString();
  }

  function toast(msg, type) {
    var box = $("toast-container");
    var el = document.createElement("div");
    el.className = "toast " + (type || "");
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(function () {
      if (el.parentNode) el.parentNode.removeChild(el);
    }, 3500);
  }

  async function apiGet(path) {
    var resp = await fetch(path, { cache: "no-store" });
    var data = await resp.json();
    if (!resp.ok || data.ok === false && data.error) {
      throw new Error(data.error || ("HTTP " + resp.status));
    }
    return data;
  }

  async function apiPost(path, body) {
    var resp = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    });
    var data = await resp.json();
    if (!resp.ok && data.error) {
      throw new Error(data.error);
    }
    return data;
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme === "dark" ? "dark" : "light");
  }

  function applyLanguage(lang) {
    state.lang = lang === "en" ? "en" : "zh";
    var dict = I18N[state.lang];
    var nodes = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < nodes.length; i++) {
      var k = nodes[i].getAttribute("data-i18n");
      if (dict[k]) nodes[i].textContent = dict[k];
    }
  }

  function switchPage(page) {
    state.currentPage = page;
    var navs = document.querySelectorAll(".nav-item");
    for (var i = 0; i < navs.length; i++) {
      navs[i].classList.toggle("active", navs[i].getAttribute("data-page") === page);
    }
    var pages = document.querySelectorAll(".page");
    for (var j = 0; j < pages.length; j++) {
      pages[j].classList.toggle("active", pages[j].id === "page-" + page);
    }
    if (page === "proxies") loadProxies();
    if (page === "profiles") loadProfiles();
    if (page === "connections") loadConnections();
    if (page === "rules") loadRules();
    if (page === "logs") loadLogs();
    if (page === "sitetest") loadSiteTest();
    if (page === "settings") populateSettingsForm();
  }

  function renderHome() {
    var st = state.appState;
    if (!st) return;
    var s = st.settings || {};
    var core = st.core || {};

    applyTheme(s.theme || "light");
    applyLanguage(s.language || "zh");

    $("core-status-dot").classList.toggle("running", Boolean(core.running));
    var verText = core.version || (core.binary ? "Installed" : "Not Installed");
    $("sidebar-core-ver").textContent = verText;
    $("home-arch-pill").textContent = "arch: " + (core.arch || "--");
    $("core-missing-banner").classList.toggle("hidden", Boolean(core.binary));
    var errBanner = $("core-error-banner");
    if (errBanner) {
      var hasErr = Boolean(core.last_error);
      errBanner.classList.toggle("hidden", !hasErr);
      if (hasErr) $("core-error-text").textContent = core.last_error;
    }

    // Mode buttons on Home & Proxies
    var mode = s.mode || "rule";
    var modeBtns = document.querySelectorAll(".seg-btn[data-mode]");
    for (var i = 0; i < modeBtns.length; i++) {
      modeBtns[i].classList.toggle("active", modeBtns[i].getAttribute("data-mode") === mode);
    }

    var hints = state.lang === "en"
      ? {
          rule: "Rule Mode: Routes traffic according to subscription rules.",
          global: "Global Mode: Routes all traffic through the GLOBAL proxy group.",
          direct: "Direct Mode: Bypasses all proxy nodes and connects directly."
        }
      : {
          rule: "规则模式：按订阅分流规则智能决定直连或代理。",
          global: "全局模式：所有流量统一通过 GLOBAL 节点代理转发。",
          direct: "直连模式：全部流量直接连接，不经过代理节点。"
        };
    $("mode-hint-text").textContent = hints[mode] || hints.rule;

    $("toggle-sys-proxy").checked = Boolean(s.system_proxy);
    $("toggle-tun").checked = Boolean(s.tun_enable);

    var spStatus = st.system_proxy_status || {};
    $("sys-proxy-sub").textContent = s.system_proxy
      ? ("127.0.0.1:" + (s.mixed_port || 7897) + (spStatus.mode === "manual" ? " (GNOME Active)" : ""))
      : (state.lang === "en" ? "Disabled" : "未开启 GNOME / KDE 桌面代理");

    var tunCap = core.tun_cap || {};
    var capBadge = $("tun-cap-badge");
    var authBtn = $("btn-auth-tun");
    if (core.binary && !tunCap.ready) {
      capBadge.classList.remove("hidden");
      capBadge.classList.remove("badge-ok");
      capBadge.textContent = state.lang === "en" ? "Needs Auth" : "需授权";
      authBtn.classList.remove("hidden");
    } else if (core.binary && tunCap.ready) {
      capBadge.classList.remove("hidden");
      capBadge.classList.add("badge-ok");
      capBadge.textContent = st.tun_interface ? ("ON: " + st.tun_interface) : "Ready";
      authBtn.classList.add("hidden");
    } else {
      capBadge.classList.add("hidden");
      authBtn.classList.add("hidden");
    }

    var tr = st.traffic || {};
    $("stat-up").textContent = formatBytes(tr.up || 0) + "/s";
    $("stat-down").textContent = formatBytes(tr.down || 0) + "/s";
    $("stat-mem").textContent = formatBytes(tr.memory || 0);
    $("stat-port").textContent = String(s.mixed_port || 7897);

    var port = s.mixed_port || 7897;
    $("terminal-proxy-cmd").textContent =
      "export http_proxy=http://127.0.0.1:" + port +
      " https_proxy=http://127.0.0.1:" + port +
      " all_proxy=socks5://127.0.0.1:" + port;
    var spLabel = $("sitetest-proxy-label");
    if (spLabel) {
      spLabel.textContent = state.lang === "en"
        ? ("Via Proxy (:" + port + ")")
        : ("通过代理测试 (:" + port + ")");
    }

    var ap = st.active_profile;
    var box = $("home-active-profile-box");
    if (!ap) {
      box.innerHTML = '<div class="muted">' + escapeHtml(I18N[state.lang].no_active_profile) + "</div>";
    } else {
      var ui = ap.userinfo || {};
      var trafficHtml = "";
      if (ui.total) {
        var used = (ui.upload || 0) + (ui.download || 0);
        var pct = Math.min(100, Math.round((used / ui.total) * 100));
        trafficHtml =
          '<div class="small muted mt-8">' + formatBytes(used) + " / " + formatBytes(ui.total) + " (" + pct + "%)</div>" +
          '<div class="progress-track mt-8"><div class="progress-fill" style="width:' + pct + '%"></div></div>';
      }
      box.innerHTML =
        '<div class="row-gap"><strong>' + escapeHtml(ap.name) + '</strong><span class="pill">' +
        (ap.node_count || 0) + " nodes</span></div>" +
        '<div class="small muted mt-8">Updated: ' + escapeHtml(formatTime(ap.updated_at)) + "</div>" +
        trafficHtml;
    }
  }

  async function refreshState() {
    try {
      state.appState = await apiGet("/api/state");
      renderHome();
      if (state.currentPage === "settings") {
        var core = state.appState.core || {};
        $("set-core-ver").textContent = core.version || "未安装";
        $("set-core-arch").textContent = core.arch || "--";
        $("set-core-path").textContent = core.binary || "--";
        $("set-tun-cap").textContent = (core.tun_cap && core.tun_cap.ready)
          ? ("已授权 (" + core.tun_cap.reason + ")")
          : "未授权 (需 CAP_NET_ADMIN)";
      }
    } catch (e) {
      // ignore transient poll errors
    }
  }

  async function setMode(mode) {
    try {
      await apiPost("/api/mode", { mode: mode });
      await refreshState();
      if (state.currentPage === "proxies") loadProxies();
      toast("已切换到 " + mode.toUpperCase() + " 模式", "success");
    } catch (e) {
      toast(e.message, "error");
    }
  }

  async function loadProxies() {
    var container = $("proxies-container");
    try {
      var data = await apiGet("/api/proxies");
      state.proxiesData = data;
      renderProxies();
    } catch (e) {
      container.innerHTML = '<div class="card muted">无法获取代理节点：' + escapeHtml(e.message) + "</div>";
    }
  }

  function getLatestDelay(proxyObj) {
    if (!proxyObj || !proxyObj.history || !proxyObj.history.length) return null;
    return proxyObj.history[proxyObj.history.length - 1].delay;
  }

  function renderDelaySpan(delay) {
    if (delay === null || delay === undefined) {
      return '<span class="delay-pill muted">测速</span>';
    }
    if (delay <= 0) {
      return '<span class="delay-pill delay-bad">超时</span>';
    }
    var cls = delay < 200 ? "delay-good" : (delay < 500 ? "delay-mid" : "delay-bad");
    return '<span class="delay-pill ' + cls + '">' + delay + " ms</span>";
  }

  function renderProxies() {
    var container = $("proxies-container");
    var data = state.proxiesData;
    if (!data || !data.proxies) {
      container.innerHTML = '<div class="card muted">暂无节点数据</div>';
      return;
    }

    var all = data.proxies;
    var mode = (state.appState && state.appState.settings && state.appState.settings.mode) || "rule";
    if (mode === "direct") {
      container.innerHTML = '<div class="card">当前处于 <strong>直连 (Direct)</strong> 模式，所有流量直接连接，不经过代理节点。</div>';
      return;
    }

    var query = ($("proxy-search").value || "").trim().toLowerCase();
    var groupTypes = { Selector: 1, URLTest: 1, Fallback: 1, LoadBalance: 1 };
    var groups = [];
    Object.keys(all).forEach(function (name) {
      var p = all[name];
      if (groupTypes[p.type] && Array.isArray(p.all)) {
        if (mode === "rule" && name === "GLOBAL") return;
        groups.push(p);
      }
    });

    if (mode === "global" && all.GLOBAL) {
      groups = [all.GLOBAL];
    }

    if (!groups.length) {
      container.innerHTML = '<div class="card muted">当前配置没有策略组，请检查或导入订阅。</div>';
      return;
    }

    var html = "";
    groups.forEach(function (g) {
      var nodes = g.all.filter(function (n) {
        return !query || n.toLowerCase().indexOf(query) !== -1;
      });
      var collapsed = Boolean(state.collapsedGroups[g.name]);
      html += '<div class="proxy-group">';
      html += '<div class="proxy-group-head" data-group-toggle="' + escapeHtml(g.name) + '">';
      html += '<div class="proxy-group-title">';
      html += "<span>" + escapeHtml(g.name) + "</span>";
      html += '<span class="pill">' + escapeHtml(g.type) + "</span>";
      if (g.now) html += '<span class="pill">当前: ' + escapeHtml(g.now) + "</span>";
      html += "</div>";
      html += '<div class="row-gap">';
      html += '<button class="btn btn-xs btn-secondary" data-test-group="' + escapeHtml(g.name) + '">⚡ 测速</button>';
      html += '<span class="muted small">' + nodes.length + "</span>";
      html += "</div></div>";

      if (!collapsed) {
        html += '<div class="proxy-nodes-grid">';
        nodes.forEach(function (nodeName) {
          var nodeObj = all[nodeName] || {};
          var isSel = g.now === nodeName;
          var delay = getLatestDelay(nodeObj);
          html += '<div class="node-card ' + (isSel ? "selected" : "") + '" data-select-group="' + escapeHtml(g.name) + '" data-select-node="' + escapeHtml(nodeName) + '">';
          html += '<div class="node-name" title="' + escapeHtml(nodeName) + '">' + escapeHtml(nodeName) + "</div>";
          html += '<div class="node-meta">';
          html += "<span>" + escapeHtml(nodeObj.type || "Proxy") + "</span>";
          html += '<span data-test-node="' + escapeHtml(nodeName) + '">' + renderDelaySpan(delay) + "</span>";
          html += "</div></div>";
        });
        html += "</div>";
      }
      html += "</div>";
    });

    container.innerHTML = html;
  }

  async function loadProfiles() {
    try {
      var data = await apiGet("/api/profiles");
      state.profiles = data.profiles || [];
      state.activeProfileId = data.active_profile_id || "";
      renderProfiles();
    } catch (e) {
      toast(e.message, "error");
    }
  }

  function renderProfiles() {
    var grid = $("profiles-grid");
    if (!state.profiles.length) {
      grid.innerHTML = '<div class="card muted">暂无订阅配置，请在上方输入 Clash/Mihomo 订阅 URL 导入。</div>';
      return;
    }
    var html = "";
    state.profiles.forEach(function (p) {
      var isActive = p.id === state.activeProfileId;
      var ui = p.userinfo || {};
      var usageHtml = "";
      if (ui.total) {
        var used = (ui.upload || 0) + (ui.download || 0);
        var pct = Math.min(100, Math.round((used / ui.total) * 100));
        usageHtml =
          '<div class="small muted">' + formatBytes(used) + " / " + formatBytes(ui.total) + " (" + pct + "%)</div>" +
          '<div class="progress-track"><div class="progress-fill" style="width:' + pct + '%"></div></div>';
      }
      var expHtml = ui.expire ? ('<div class="small muted">到期: ' + escapeHtml(new Date(ui.expire * 1000).toLocaleDateString()) + "</div>") : "";
      html += '<div class="profile-card ' + (isActive ? "active" : "") + '">';
      html += '<div class="card-header-row"><strong>' + escapeHtml(p.name) + '</strong><span class="pill">' + escapeHtml(p.type) + "</span></div>";
      html += '<div class="small muted">' + (p.node_count || 0) + " 节点 · 更新于 " + escapeHtml(formatTime(p.updated_at)) + "</div>";
      if (p.url) {
        html += '<div class="small muted mono" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="' + escapeHtml(p.url) + '">' + escapeHtml(p.url) + "</div>";
      }
      html += usageHtml + expHtml;
      html += '<div class="row-gap wrap mt-8">';
      if (!isActive) {
        html += '<button class="btn btn-xs btn-primary" data-prof-activate="' + escapeHtml(p.id) + '">启用</button>';
      } else {
        html += '<span class="badge badge-ok">当前使用中</span>';
      }
      if (p.type === "remote") {
        html += '<button class="btn btn-xs btn-secondary" data-prof-update="' + escapeHtml(p.id) + '">更新</button>';
      }
      html += '<button class="btn btn-xs btn-secondary" data-prof-edit="' + escapeHtml(p.id) + '">编辑 YAML</button>';
      html += '<button class="btn btn-xs btn-danger" data-prof-delete="' + escapeHtml(p.id) + '">删除</button>';
      html += "</div></div>";
    });
    grid.innerHTML = html;
  }

  async function loadConnections() {
    var tbody = $("connections-tbody");
    try {
      var data = await apiGet("/api/connections");
      var conns = data.connections || [];
      var q = ($("conn-search").value || "").trim().toLowerCase();
      var filtered = conns.filter(function (c) {
        if (!q) return true;
        var m = c.metadata || {};
        var txt = [m.host, m.destinationIP, m.process, c.rule, (c.chains || []).join("/")].join(" ").toLowerCase();
        return txt.indexOf(q) !== -1;
      });
      $("conn-summary-pill").textContent = filtered.length + " 连接 · ↑" + formatBytes(data.uploadTotal || 0) + " ↓" + formatBytes(data.downloadTotal || 0);
      var html = "";
      filtered.slice(0, 200).forEach(function (c) {
        var m = c.metadata || {};
        var host = (m.host || m.destinationIP || "--") + ":" + (m.destinationPort || "");
        var proc = m.process ? (" (" + m.process + ")") : "";
        html += "<tr>";
        html += '<td title="' + escapeHtml(host + proc) + '">' + escapeHtml(host + proc) + "</td>";
        html += "<td>" + escapeHtml((m.network || "").toUpperCase() + " / " + (m.type || "")) + "</td>";
        html += "<td>" + escapeHtml((c.rule || "") + (c.rulePayload ? ": " + c.rulePayload : "")) + "</td>";
        html += "<td>" + escapeHtml((c.chains || []).slice().reverse().join(" → ")) + "</td>";
        html += "<td>↑" + formatBytes(c.upload || 0) + " / ↓" + formatBytes(c.download || 0) + "</td>";
        html += '<td><button class="btn btn-xs btn-secondary" data-close-conn="' + escapeHtml(c.id) + '">断开</button></td>';
        html += "</tr>";
      });
      tbody.innerHTML = html || '<tr><td colspan="6" class="muted">暂无活动连接</td></tr>';
    } catch (e) {
      tbody.innerHTML = '<tr><td colspan="6" class="muted">' + escapeHtml(e.message) + "</td></tr>";
    }
  }

  async function loadRules() {
    var tbody = $("rules-tbody");
    try {
      var data = await apiGet("/api/rules");
      var rules = data.rules || [];
      var q = ($("rules-search").value || "").trim().toLowerCase();
      var filtered = rules.filter(function (r) {
        if (!q) return true;
        return (r.type + " " + r.payload + " " + r.proxy).toLowerCase().indexOf(q) !== -1;
      });
      $("rules-count-pill").textContent = String(filtered.length);
      var html = "";
      filtered.slice(0, 400).forEach(function (r) {
        html += "<tr>";
        html += "<td>" + escapeHtml(r.type) + "</td>";
        html += '<td title="' + escapeHtml(r.payload) + '">' + escapeHtml(r.payload || "--") + "</td>";
        html += "<td><strong>" + escapeHtml(r.proxy) + "</strong></td>";
        html += "</tr>";
      });
      tbody.innerHTML = html || '<tr><td colspan="3" class="muted">暂无规则</td></tr>';
    } catch (e) {
      tbody.innerHTML = '<tr><td colspan="3" class="muted">' + escapeHtml(e.message) + "</td></tr>";
    }
  }

  async function loadLogs() {
    if (state.logsPaused) return;
    try {
      var data = await apiGet("/api/logs?limit=300");
      var lvl = $("log-level-filter").value;
      var logs = (data.logs || []).filter(function (item) {
        return lvl === "all" || item.level === lvl;
      });
      var box = $("logs-container");
      var wasBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 40;
      var html = "";
      logs.forEach(function (item) {
        html += '<div class="log-line log-' + escapeHtml(item.level) + '">[' +
          escapeHtml(item.time) + "] [" + escapeHtml(item.source) + "/" + escapeHtml(item.level) + "] " +
          escapeHtml(item.message) + "</div>";
      });
      box.innerHTML = html || '<div class="muted">暂无日志</div>';
      if (wasBottom) box.scrollTop = box.scrollHeight;
    } catch (e) {
      // ignore
    }
  }

  async function loadSiteTest() {
    if (!state.sitePresets.length) {
      try {
        var d = await apiGet("/api/site-test/presets");
        state.sitePresets = d.presets || [];
      } catch (e) {
        toast(e.message, "error");
      }
    }
    renderSiteTest();
  }

  function renderSiteTest() {
    var grid = $("sitetest-grid");
    if (!grid) return;
    var items = state.sitePresets.slice();
    var okCount = 0;
    var testedCount = 0;
    var html = "";

    items.forEach(function (site) {
      var res = state.siteResults[site.id];
      var cls = "";
      var badgeHtml = '<span class="pill">未测试</span>';
      var detailHtml = "";
      if (res && res.testing) {
        badgeHtml = '<span class="badge">测试中...</span>';
      } else if (res) {
        testedCount += 1;
        if (res.ok) {
          okCount += 1;
          cls = "ok";
          var statusTxt = res.status_code ? ("HTTP " + res.status_code) : "OK";
          badgeHtml = '<span class="badge badge-ok">可达 · ' + res.latency_ms + " ms</span>";
          detailHtml = '<div class="small muted">' + escapeHtml(statusTxt) + "</div>";
        } else {
          cls = "fail";
          badgeHtml = '<span class="badge badge-bad">不可达 · ' + res.latency_ms + " ms</span>";
          detailHtml = '<div class="small muted" title="' + escapeHtml(res.error || "") + '" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + escapeHtml(res.error || "Timeout") + "</div>";
        }
      }

      html += '<div class="site-card ' + cls + '">';
      html += '<div class="card-header-row"><strong>' + escapeHtml(site.name) + '</strong><span class="pill">' + escapeHtml(site.category || "网站") + "</span></div>";
      html += '<div class="small muted mono" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="' + escapeHtml(site.url) + '">' + escapeHtml(site.url) + "</div>";
      html += '<div class="card-header-row mt-8">' + badgeHtml + '<button class="btn btn-xs btn-secondary" data-test-site-id="' + escapeHtml(site.id) + '">测速</button></div>';
      html += detailHtml;
      html += "</div>";
    });

    grid.innerHTML = html;
    $("sitetest-summary-pill").textContent = testedCount
      ? ("可达 " + okCount + " / " + testedCount)
      : ("共 " + items.length + " 个常用站点");
  }

  async function runSiteTests(targetSites) {
    var useProxy = $("sitetest-use-proxy").checked;
    var list = targetSites || state.sitePresets;
    list.forEach(function (s) {
      state.siteResults[s.id] = { testing: true };
    });
    renderSiteTest();
    try {
      var resp = await apiPost("/api/site-test/run", {
        use_proxy: useProxy,
        sites: list,
        timeout: 6
      });
      (resp.results || []).forEach(function (r) {
        state.siteResults[r.id] = r;
      });
      renderSiteTest();
      toast("网站测试完成 (" + (resp.via || "") + ")", "success");
    } catch (e) {
      list.forEach(function (s) {
        state.siteResults[s.id] = { ok: false, latency_ms: 0, error: e.message };
      });
      renderSiteTest();
      toast("测试失败: " + e.message, "error");
    }
  }

  function populateSettingsForm() {
    if (!state.appState || !state.appState.settings) return;
    var s = state.appState.settings;
    var core = state.appState.core || {};
    $("set-mixed-port").value = s.mixed_port || 7897;
    $("set-allow-lan").checked = Boolean(s.allow_lan);
    $("set-ipv6").checked = Boolean(s.ipv6);
    $("set-log-level").value = s.log_level || "info";
    $("set-controller").value = s.external_controller || "127.0.0.1:9097";
    $("set-tun-stack").value = s.tun_stack || "mixed";
    $("set-strict-route").checked = Boolean(s.tun_strict_route);
    $("set-fake-ip").checked = Boolean(s.dns_fake_ip);
    $("set-test-url").value = s.latency_test_url || "https://www.gstatic.com/generate_204";
    $("set-bypass").value = (s.bypass_list || []).join("\n");

    $("set-theme").value = s.theme || "light";
    $("set-language").value = s.language || "zh";
    $("set-auto-launch").checked = Boolean(s.auto_launch);
    $("set-silent-start").checked = Boolean(s.silent_start);
    $("set-mirror").value = s.github_mirror || "";

    $("set-core-ver").textContent = core.version || "未安装";
    $("set-core-arch").textContent = core.arch || "--";
    $("set-core-path").textContent = core.binary || "--";
    $("set-tun-cap").textContent = (core.tun_cap && core.tun_cap.ready)
      ? ("已授权 (" + core.tun_cap.reason + ")")
      : "未授权 (需 CAP_NET_ADMIN)";
  }

  function bindEvents() {
    // Sidebar navigation
    $("nav-list").addEventListener("click", function (ev) {
      var btn = ev.target.closest(".nav-item");
      if (btn) switchPage(btn.getAttribute("data-page"));
    });

    $("btn-home-goto-profiles").addEventListener("click", function () {
      switchPage("profiles");
    });

    // Mode buttons
    document.body.addEventListener("click", function (ev) {
      var modeBtn = ev.target.closest(".seg-btn[data-mode]");
      if (modeBtn) {
        setMode(modeBtn.getAttribute("data-mode"));
      }
    });

    // Theme & Lang quick toggles
    $("btn-theme-toggle").addEventListener("click", async function () {
      var cur = (state.appState && state.appState.settings && state.appState.settings.theme) || "light";
      var next = cur === "dark" ? "light" : "dark";
      await apiPost("/api/settings", { theme: next });
      await refreshState();
    });

    $("btn-lang-toggle").addEventListener("click", async function () {
      var cur = (state.appState && state.appState.settings && state.appState.settings.language) || "zh";
      var next = cur === "zh" ? "en" : "zh";
      await apiPost("/api/settings", { language: next });
      await refreshState();
    });

    // System Proxy toggle
    $("toggle-sys-proxy").addEventListener("change", async function (ev) {
      try {
        var res = await apiPost("/api/system-proxy", { enabled: ev.target.checked });
        if (res.error) toast("系统代理提示: " + res.error, "error");
        else toast(ev.target.checked ? "系统代理已开启" : "系统代理已关闭", "success");
        await refreshState();
      } catch (e) {
        toast(e.message, "error");
        ev.target.checked = !ev.target.checked;
      }
    });

    // TUN toggle
    $("toggle-tun").addEventListener("change", async function (ev) {
      var want = ev.target.checked;
      try {
        var res = await apiPost("/api/tun", { enabled: want, authorize: true });
        if (!res.ok) {
          ev.target.checked = false;
          toast(res.error || "开启 TUN 失败", "error");
        } else {
          toast(want ? "TUN 模式已开启" : "TUN 模式已关闭", "success");
        }
        await refreshState();
      } catch (e) {
        ev.target.checked = !want;
        toast(e.message, "error");
      }
    });

    async function doAuthTun() {
      try {
        var res = await apiPost("/api/tun/authorize", {});
        if (res.ok) {
          toast("TUN 权限授权成功！", "success");
          await refreshState();
        } else {
          toast(res.error || "授权失败", "error");
        }
      } catch (e) {
        toast(e.message, "error");
      }
    }

    $("btn-auth-tun").addEventListener("click", doAuthTun);
    $("btn-settings-auth-tun").addEventListener("click", doAuthTun);

    // Copy terminal env
    $("btn-copy-env").addEventListener("click", function () {
      var txt = $("terminal-proxy-cmd").textContent;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(function () {
          toast("已复制到剪贴板", "success");
        });
      } else {
        toast("请手动复制命令箱内容");
      }
    });

    // Download / Restart Core
    async function doDownloadCore(btn) {
      var old = btn.textContent;
      btn.disabled = true;
      btn.textContent = "下载中...";
      try {
        var mirror = $("set-mirror") ? $("set-mirror").value.trim() : "";
        var res = await apiPost("/api/core/download", { mirror: mirror });
        toast("已安装 Mihomo " + (res.core && res.core.version || ""), "success");
        await refreshState();
      } catch (e) {
        toast("下载失败: " + e.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = old;
      }
    }

    $("btn-banner-download-core").addEventListener("click", function () {
      doDownloadCore($("btn-banner-download-core"));
    });
    $("btn-download-core").addEventListener("click", function () {
      doDownloadCore($("btn-download-core"));
    });

    async function doRestartCore() {
      try {
        var res = await apiPost("/api/core/restart", {});
        toast(res.ok ? "内核已重启" : (res.message || "重启失败"), res.ok ? "success" : "error");
        await refreshState();
      } catch (e) {
        toast(e.message, "error");
      }
    }
    $("btn-home-restart").addEventListener("click", doRestartCore);
    $("btn-settings-restart").addEventListener("click", doRestartCore);

    // Proxies page interactions
    $("proxy-search").addEventListener("input", renderProxies);
    $("proxies-container").addEventListener("click", async function (ev) {
      var testGroupBtn = ev.target.closest("[data-test-group]");
      if (testGroupBtn) {
        ev.stopPropagation();
        var gname = testGroupBtn.getAttribute("data-test-group");
        testGroupBtn.disabled = true;
        try {
          await apiPost("/api/proxies/delay", { group: gname });
          await loadProxies();
        } catch (e) {
          toast(e.message, "error");
        } finally {
          testGroupBtn.disabled = false;
        }
        return;
      }

      var testNodeEl = ev.target.closest("[data-test-node]");
      if (testNodeEl) {
        ev.stopPropagation();
        var nname = testNodeEl.getAttribute("data-test-node");
        testNodeEl.innerHTML = '<span class="delay-pill muted">...</span>';
        try {
          await apiPost("/api/proxies/delay", { name: nname });
          await loadProxies();
        } catch (e) {
          testNodeEl.innerHTML = '<span class="delay-pill delay-bad">超时</span>';
        }
        return;
      }

      var nodeCard = ev.target.closest("[data-select-node]");
      if (nodeCard) {
        var sg = nodeCard.getAttribute("data-select-group");
        var sn = nodeCard.getAttribute("data-select-node");
        try {
          await apiPost("/api/proxies/select", { group: sg, name: sn });
          await loadProxies();
          toast("已切换 " + sg + " → " + sn, "success");
        } catch (e) {
          toast(e.message, "error");
        }
        return;
      }

      var toggleHead = ev.target.closest("[data-group-toggle]");
      if (toggleHead) {
        var tg = toggleHead.getAttribute("data-group-toggle");
        state.collapsedGroups[tg] = !state.collapsedGroups[tg];
        renderProxies();
      }
    });

    // Profiles page interactions
    $("btn-import-url").addEventListener("click", async function () {
      var url = $("sub-url-input").value.trim();
      var name = $("sub-name-input").value.trim();
      var useProxy = $("sub-use-proxy").checked;
      if (!url) {
        toast("请输入订阅 URL", "error");
        return;
      }
      var btn = $("btn-import-url");
      btn.disabled = true;
      try {
        var res = await apiPost("/api/profiles/import-url", {
          url: url,
          name: name,
          use_proxy: useProxy
        });
        $("sub-url-input").value = "";
        $("sub-name-input").value = "";
        toast("导入成功: " + (res.profile && res.profile.name || ""), "success");
        await loadProfiles();
        await refreshState();
      } catch (e) {
        toast("导入失败: " + e.message, "error");
      } finally {
        btn.disabled = false;
      }
    });

    $("btn-update-all-profiles").addEventListener("click", async function () {
      try {
        await apiPost("/api/profiles/update", {});
        await loadProfiles();
        await refreshState();
        toast("全部远程订阅已更新", "success");
      } catch (e) {
        toast(e.message, "error");
      }
    });

    $("profiles-grid").addEventListener("click", async function (ev) {
      var act = ev.target.closest("[data-prof-activate]");
      if (act) {
        try {
          await apiPost("/api/profiles/activate", { id: act.getAttribute("data-prof-activate") });
          await loadProfiles();
          await refreshState();
          toast("已切换配置", "success");
        } catch (e) {
          toast(e.message, "error");
        }
        return;
      }

      var upd = ev.target.closest("[data-prof-update]");
      if (upd) {
        upd.disabled = true;
        try {
          await apiPost("/api/profiles/update", { id: upd.getAttribute("data-prof-update") });
          await loadProfiles();
          await refreshState();
          toast("订阅更新成功", "success");
        } catch (e) {
          toast(e.message, "error");
        } finally {
          upd.disabled = false;
        }
        return;
      }

      var edit = ev.target.closest("[data-prof-edit]");
      if (edit) {
        var pid = edit.getAttribute("data-prof-edit");
        try {
          var d = await apiGet("/api/profiles/yaml?id=" + encodeURIComponent(pid));
          state.editingProfileId = pid;
          $("modal-yaml-editor").value = d.yaml || "";
          $("modal-yaml").classList.remove("hidden");
        } catch (e) {
          toast(e.message, "error");
        }
        return;
      }

      var del = ev.target.closest("[data-prof-delete]");
      if (del) {
        var did = del.getAttribute("data-prof-delete");
        if (!confirm("确定删除此订阅配置？")) return;
        try {
          await apiPost("/api/profiles/delete", { id: did });
          await loadProfiles();
          await refreshState();
          toast("已删除配置", "success");
        } catch (e) {
          toast(e.message, "error");
        }
      }
    });

    // YAML Edit Modal
    function closeYamlModal() {
      $("modal-yaml").classList.add("hidden");
      state.editingProfileId = "";
    }
    $("btn-close-yaml-modal").addEventListener("click", closeYamlModal);
    $("btn-cancel-yaml").addEventListener("click", closeYamlModal);
    $("btn-save-yaml").addEventListener("click", async function () {
      try {
        await apiPost("/api/profiles/yaml", {
          id: state.editingProfileId,
          yaml: $("modal-yaml-editor").value
        });
        closeYamlModal();
        await loadProfiles();
        await refreshState();
        toast("YAML 已保存并应用", "success");
      } catch (e) {
        toast("保存失败: " + e.message, "error");
      }
    });

    // Local Import Modal
    function closeLocalModal() {
      $("modal-local-import").classList.add("hidden");
    }
    $("btn-open-local-import").addEventListener("click", function () {
      $("local-name-input").value = "";
      $("local-yaml-input").value = "";
      $("local-file-input").value = "";
      $("modal-local-import").classList.remove("hidden");
    });
    $("btn-close-local-modal").addEventListener("click", closeLocalModal);
    $("btn-cancel-local").addEventListener("click", closeLocalModal);
    $("local-file-input").addEventListener("change", function (ev) {
      var file = ev.target.files && ev.target.files[0];
      if (!file) return;
      if (!$("local-name-input").value.trim()) {
        $("local-name-input").value = file.name.replace(/\.(ya?ml|txt)$/i, "");
      }
      var reader = new FileReader();
      reader.onload = function () {
        $("local-yaml-input").value = reader.result || "";
      };
      reader.readAsText(file);
    });
    $("btn-confirm-local").addEventListener("click", async function () {
      try {
        await apiPost("/api/profiles/import-local", {
          name: $("local-name-input").value.trim(),
          yaml: $("local-yaml-input").value
        });
        closeLocalModal();
        await loadProfiles();
        await refreshState();
        toast("本地配置导入成功", "success");
      } catch (e) {
        toast("导入失败: " + e.message, "error");
      }
    });

    // Connections
    $("conn-search").addEventListener("input", loadConnections);
    $("btn-close-all-conns").addEventListener("click", async function () {
      await apiPost("/api/connections/close", {});
      loadConnections();
    });
    $("connections-tbody").addEventListener("click", async function (ev) {
      var btn = ev.target.closest("[data-close-conn]");
      if (btn) {
        await apiPost("/api/connections/close", { id: btn.getAttribute("data-close-conn") });
        loadConnections();
      }
    });

    // Rules & Logs
    $("rules-search").addEventListener("input", loadRules);
    $("log-level-filter").addEventListener("change", loadLogs);
    $("btn-pause-logs").addEventListener("click", function () {
      state.logsPaused = !state.logsPaused;
      $("btn-pause-logs").textContent = state.logsPaused ? "继续" : "暂停";
    });
    $("btn-clear-logs").addEventListener("click", async function () {
      await apiPost("/api/logs/clear", {});
      loadLogs();
    });

    // Site connectivity test
    $("btn-run-all-sites").addEventListener("click", async function () {
      var btn = $("btn-run-all-sites");
      btn.disabled = true;
      await runSiteTests(state.sitePresets);
      btn.disabled = false;
    });

    $("btn-test-custom-site").addEventListener("click", async function () {
      var url = $("custom-site-url").value.trim();
      var name = $("custom-site-name").value.trim();
      if (!url) {
        toast("请输入要测试的网站 URL", "error");
        return;
      }
      if (!/^https?:\/\//i.test(url)) {
        url = "https://" + url;
      }
      var id = "custom_" + url;
      var exists = state.sitePresets.some(function (s) { return s.id === id; });
      var entry = { id: id, name: name || url.replace(/^https?:\/\//i, "").split("/")[0], url: url, category: "自定义" };
      if (!exists) {
        state.sitePresets.unshift(entry);
      }
      $("custom-site-url").value = "";
      $("custom-site-name").value = "";
      await runSiteTests([entry]);
    });

    $("sitetest-grid").addEventListener("click", async function (ev) {
      var btn = ev.target.closest("[data-test-site-id]");
      if (!btn) return;
      var sid = btn.getAttribute("data-test-site-id");
      var found = state.sitePresets.filter(function (s) { return s.id === sid; });
      if (found.length) {
        await runSiteTests(found);
      }
    });

    // Settings
    $("btn-save-settings").addEventListener("click", async function () {
      var bypass = $("set-bypass").value
        .split(/\r?\n/)
        .map(function (s) { return s.trim(); })
        .filter(Boolean);
      var payload = {
        mixed_port: Number($("set-mixed-port").value) || 7897,
        allow_lan: $("set-allow-lan").checked,
        ipv6: $("set-ipv6").checked,
        log_level: $("set-log-level").value,
        external_controller: $("set-controller").value.trim() || "127.0.0.1:9097",
        tun_stack: $("set-tun-stack").value,
        tun_strict_route: $("set-strict-route").checked,
        dns_fake_ip: $("set-fake-ip").checked,
        latency_test_url: $("set-test-url").value.trim() || "https://www.gstatic.com/generate_204",
        bypass_list: bypass,
        theme: $("set-theme").value,
        language: $("set-language").value,
        auto_launch: $("set-auto-launch").checked,
        silent_start: $("set-silent-start").checked,
        github_mirror: $("set-mirror").value.trim()
      };
      try {
        await apiPost("/api/settings", payload);
        await refreshState();
        toast("设置已保存并应用", "success");
      } catch (e) {
        toast("保存失败: " + e.message, "error");
      }
    });

    $("btn-flush-fakeip").addEventListener("click", async function () {
      try {
        await apiPost("/api/cache/flush-fakeip", {});
        toast("已清空 Fake-IP 缓存", "success");
      } catch (e) {
        toast(e.message, "error");
      }
    });

    $("btn-quit-app").addEventListener("click", async function () {
      if (!confirm("确定要停止 Mihomo 并退出软件？")) return;
      try {
        await apiPost("/api/app/quit", {});
        toast("正在退出...");
      } catch (e) {
        // window will close
      }
    });
  }

  function startPolling() {
    setInterval(function () {
      refreshState();
      if (state.currentPage === "connections") loadConnections();
      if (state.currentPage === "logs") loadLogs();
    }, 2000);
  }

  bindEvents();
  refreshState();
  startPolling();
})();
