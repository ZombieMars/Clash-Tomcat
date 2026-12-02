"""Website connectivity and latency tester (through Mihomo proxy or direct/TUN)."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import ssl
import time
import urllib.error
import urllib.request


BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

PRESET_SITES = [
    {"id": "google", "name": "Google", "url": "https://www.google.com/generate_204", "category": "国际"},
    {"id": "youtube", "name": "YouTube", "url": "https://www.youtube.com/generate_204", "category": "流媒体"},
    {"id": "apple", "name": "Apple", "url": "https://www.apple.com/library/test/success.html", "category": "服务"},
    {"id": "twitter", "name": "X (Twitter)", "url": "https://x.com", "category": "社交"},
    {"id": "microsoft", "name": "Microsoft", "url": "https://www.microsoft.com", "category": "服务"},
    {"id": "github", "name": "GitHub", "url": "https://github.com", "category": "开发"},
    {"id": "chatgpt", "name": "ChatGPT", "url": "https://chatgpt.com", "category": "AI"},
    {"id": "cloudflare", "name": "Cloudflare", "url": "https://cp.cloudflare.com/generate_204", "category": "CDN"},
    {"id": "bilibili", "name": "Bilibili", "url": "https://www.bilibili.com", "category": "国内"},
    {"id": "baidu", "name": "Baidu", "url": "https://www.baidu.com", "category": "国内"},
]


def test_single_site(url, site_id="", name="", category="", proxy_port=None, timeout=6.0):
    """Test reachability and round-trip latency (ms) for a single HTTP/HTTPS URL."""
    target = (url or "").strip()
    if not target.startswith("http://") and not target.startswith("https://"):
        target = "https://" + target

    handlers = []
    if proxy_port:
        proxy_url = "http://127.0.0.1:%d" % int(proxy_port)
        handlers.append(urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))
    else:
        handlers.append(urllib.request.ProxyHandler({}))

    ctx = ssl.create_default_context()
    handlers.append(urllib.request.HTTPSHandler(context=ctx))
    opener = urllib.request.build_opener(*handlers)

    req = urllib.request.Request(
        target,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
        method="GET",
    )

    t0 = time.monotonic()
    status_code = 0
    ok = False
    error = ""

    try:
        resp = opener.open(req, timeout=float(timeout))
        status_code = int(getattr(resp, "status", 0) or resp.getcode() or 200)
        try:
            resp.read(1024)
        except Exception:
            pass
        ok = 200 <= status_code < 400
    except urllib.error.HTTPError as e:
        status_code = int(e.code)
        # Sites behind Cloudflare/bot checks (e.g. X/ChatGPT) often return 403 to non-browser TLS,
        # which still proves network reachability through the proxy.
        ok = status_code in (401, 403, 405, 429)
        if not ok:
            error = "HTTP %d" % status_code
    except Exception as e:
        error = str(e)
        if len(error) > 120:
            error = error[:117] + "..."

    latency_ms = int((time.monotonic() - t0) * 1000)

    return {
        "id": site_id or target,
        "name": name or target,
        "url": target,
        "category": category or "自定义",
        "ok": ok,
        "status_code": status_code,
        "latency_ms": latency_ms,
        "error": error,
    }


def test_sites(sites=None, proxy_port=None, timeout=6.0):
    """Test multiple sites concurrently and preserve input order."""
    items = list(sites) if sites is not None else list(PRESET_SITES)
    if not items:
        return []

    results = [None] * len(items)
    workers = min(8, len(items))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {}
        for idx, item in enumerate(items):
            if isinstance(item, str):
                s_id, s_name, s_url, s_cat = item, item, item, "自定义"
            else:
                s_id = item.get("id", item.get("url", ""))
                s_name = item.get("name", item.get("url", ""))
                s_url = item.get("url", "")
                s_cat = item.get("category", "自定义")
            fut = pool.submit(
                test_single_site,
                s_url,
                site_id=s_id,
                name=s_name,
                category=s_cat,
                proxy_port=proxy_port,
                timeout=timeout,
            )
            future_map[fut] = idx

        for fut in as_completed(future_map):
            idx = future_map[fut]
            try:
                results[idx] = fut.result()
            except Exception as e:
                item = items[idx]
                u = item if isinstance(item, str) else item.get("url", "")
                results[idx] = {
                    "id": u,
                    "name": u,
                    "url": u,
                    "category": "自定义",
                    "ok": False,
                    "status_code": 0,
                    "latency_ms": 0,
                    "error": str(e),
                }
    return results
