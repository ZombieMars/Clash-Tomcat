"""Native GTK3 + WebKit2 (4.1/4.0) desktop shell and System Tray indicator."""

import os
import threading


ICON_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "icon.svg")


def _configure_webkit_env():
    """Avoid EGL/DMABUF context failures over MobaXterm X11, VNC, VMware, and Jetson."""
    os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
    os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
    disp = os.environ.get("DISPLAY", "").strip()
    is_remote_x11 = bool(
        os.environ.get("SSH_CONNECTION")
        or os.environ.get("SSH_CLIENT")
        or (disp and not disp.startswith(":"))
    )
    if is_remote_x11:
        os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
        os.environ.setdefault("GDK_GL", "disable")


def can_use_gtk_webview():
    """Return True if DISPLAY/WAYLAND_DISPLAY and GTK3 + WebKit2 are available."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    _configure_webkit_env()
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk  # noqa: F401
        for ver in ("4.1", "4.0"):
            try:
                gi.require_version("WebKit2", ver)
                from gi.repository import WebKit2  # noqa: F401
                return True
            except Exception:
                continue
    except Exception:
        return False
    return False


def _compute_window_geometry():
    """Choose a default window size that fits inside the current monitor workarea."""
    from gi.repository import Gdk
    default_w, default_h = 1100, 700
    try:
        display = Gdk.Display.get_default()
        if display and display.get_n_monitors() > 0:
            mon = display.get_primary_monitor() or display.get_monitor(0)
            wa = mon.get_workarea()
            if wa.width > 0 and wa.height > 0:
                if wa.width <= 800 or wa.height <= 560:
                    w = max(320, wa.width - 24)
                    h = max(280, wa.height - 40)
                else:
                    w = min(default_w, max(480, int(wa.width * 0.90)))
                    h = min(default_h, max(360, int(wa.height * 0.88)))
                return w, h
    except Exception:
        pass
    return default_w, default_h


def run_desktop_window(service, url, silent=False):
    """Launch GTK3 WebKit2 window + optional AppIndicator tray. Blocks in Gtk.main()."""
    _configure_webkit_env()
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    webkit_ver = None
    for ver in ("4.1", "4.0"):
        try:
            gi.require_version("WebKit2", ver)
            from gi.repository import WebKit2
            webkit_ver = ver
            break
        except Exception:
            continue

    if not webkit_ver:
        raise RuntimeError("WebKit2 (4.1 or 4.0) GObject introspection not available")

    # Optional tray indicator (AyatanaAppIndicator3 on 22.04/24.04, AppIndicator3 on 18.04/20.04)
    AppIndicator = None
    for mod_name in ("AyatanaAppIndicator3", "AppIndicator3"):
        try:
            gi.require_version(mod_name, "0.1")
            AppIndicator = getattr(__import__("gi.repository", fromlist=[mod_name]), mod_name)
            break
        except Exception:
            continue

    win_w, win_h = _compute_window_geometry()
    window = Gtk.Window(title="Clash Tomcat")
    window.set_default_size(win_w, win_h)
    window.set_size_request(320, 260)
    window.set_position(Gtk.WindowPosition.CENTER)
    if os.path.isfile(ICON_PATH):
        try:
            window.set_icon_from_file(ICON_PATH)
        except Exception:
            pass

    webview = WebKit2.WebView()
    settings = webview.get_settings()
    settings.set_enable_javascript(True)
    settings.set_enable_developer_extras(False)
    if hasattr(WebKit2, "HardwareAccelerationPolicy"):
        settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
    webview.load_uri(url)
    window.add(webview)

    tray_widgets = {}
    syncing = {"flag": False}

    def _quit_app(*_args):
        threading.Thread(target=service.stop, daemon=True).start()
        Gtk.main_quit()

    service.set_quit_callback(lambda: GLib.idle_add(Gtk.main_quit))

    def _show_window(*_args):
        window.show_all()
        window.present()

    def _sync_tray_menu():
        if not tray_widgets:
            return False
        syncing["flag"] = True
        try:
            mode = service.settings.get("mode", "rule")
            if mode in tray_widgets.get("modes", {}):
                tray_widgets["modes"][mode].set_active(True)
            if "sysproxy" in tray_widgets:
                tray_widgets["sysproxy"].set_active(bool(service.settings.get("system_proxy")))
            if "tun" in tray_widgets:
                tray_widgets["tun"].set_active(bool(service.settings.get("tun_enable")))
        finally:
            syncing["flag"] = False
        return False

    if AppIndicator is not None:
        icon_name = ICON_PATH if os.path.isfile(ICON_PATH) else "network-vpn"
        indicator = AppIndicator.Indicator.new(
            "clash-tomcat",
            icon_name,
            AppIndicator.IndicatorCategory.APPLICATION_STATUS,
        )
        indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)

        menu = Gtk.Menu()

        item_show = Gtk.MenuItem(label="显示主界面 / Show Window")
        item_show.connect("activate", _show_window)
        menu.append(item_show)
        menu.append(Gtk.SeparatorMenuItem())

        # Mode radio group
        modes = {}
        group = None
        for key, label in (("rule", "规则模式 (Rule)"), ("global", "全局模式 (Global)"), ("direct", "直连模式 (Direct)")):
            mi = Gtk.RadioMenuItem(group=group, label=label)
            if group is None:
                group = mi
            if service.settings.get("mode", "rule") == key:
                mi.set_active(True)

            def _on_mode(widget, m=key):
                if syncing["flag"] or not widget.get_active():
                    return
                threading.Thread(target=service.set_mode, args=(m,), daemon=True).start()

            mi.connect("toggled", _on_mode)
            menu.append(mi)
            modes[key] = mi

        menu.append(Gtk.SeparatorMenuItem())

        item_sysproxy = Gtk.CheckMenuItem(label="系统代理 (System Proxy)")
        item_sysproxy.set_active(bool(service.settings.get("system_proxy")))

        def _on_sysproxy(widget):
            if syncing["flag"]:
                return
            val = widget.get_active()
            threading.Thread(target=service.set_system_proxy, args=(val,), daemon=True).start()

        item_sysproxy.connect("toggled", _on_sysproxy)
        menu.append(item_sysproxy)

        item_tun = Gtk.CheckMenuItem(label="TUN 模式 (TUN Mode)")
        item_tun.set_active(bool(service.settings.get("tun_enable")))

        def _on_tun(widget):
            if syncing["flag"]:
                return
            val = widget.get_active()

            def _worker():
                res = service.set_tun_mode(val, authorize=True)
                if not res.get("ok"):
                    GLib.idle_add(_sync_tray_menu)

            threading.Thread(target=_worker, daemon=True).start()

        item_tun.connect("toggled", _on_tun)
        menu.append(item_tun)

        menu.append(Gtk.SeparatorMenuItem())

        item_quit = Gtk.MenuItem(label="退出 / Quit")
        item_quit.connect("activate", _quit_app)
        menu.append(item_quit)

        menu.show_all()
        indicator.set_menu(menu)
        tray_widgets["indicator"] = indicator
        tray_widgets["modes"] = modes
        tray_widgets["sysproxy"] = item_sysproxy
        tray_widgets["tun"] = item_tun
        service.set_state_listener(lambda: GLib.idle_add(_sync_tray_menu))

    def _on_delete_event(*_args):
        if tray_widgets:
            window.hide()
            return True
        _quit_app()
        return False

    window.connect("delete-event", _on_delete_event)

    if not silent:
        window.show_all()
    elif not tray_widgets:
        # Never hide completely if there is no tray icon to bring it back
        window.show_all()

    Gtk.main()
