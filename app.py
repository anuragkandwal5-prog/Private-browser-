import io
import os
import json
import zipfile
import urllib.parse
import requests
from bs4 import BeautifulSoup
from flask import Flask, request, Response, render_template_string, send_file

app = Flask(__name__)

MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 13; SM-G991B) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Mobile Safari/537.36"
)
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

AD_KEYWORDS = (
    "doubleclick", "googlesyndication", "adservice", "adsystem",
    "taboola", "outbrain", "popads", "propellerads", "criteo",
    "pubmatic", "rubiconproject", "openx", "scorecardresearch",
    "facebook.com/tr", "google-analytics", "googletagmanager",
    "amazon-adsystem", "moatads", "adnxs", "quantserve"
)

AD_SELECTORS = [
    "[id*='ad-']", "[id*='ads-']", "[id*='advert']", "[id*='banner']",
    "[class*='ad-']", "[class*='ads-']", "[class*='advert']", "[class*='sponsor']",
    "[class*='promo']", "[class*='popup']", "[class*='cookie']", "[class*='consent']",
    "ins.adsbygoogle", "iframe[src*='ads']", "iframe[src*='doubleclick']",
    "aside", ".sidebar-ad", ".ad-container", ".ad-slot", "[data-ad]", "[data-ad-slot]"
]

MEDIA_EXTS = (".mp4", ".webm", ".mkv", ".mp3", ".m4a", ".aac", ".ogg", ".wav", ".pdf", ".zip")


def is_ad_url(url: str) -> bool:
    u = (url or "").lower()
    return any(k in u for k in AD_KEYWORDS)


def fetch_remote(target: str, desktop: bool = False, lite: bool = False):
    headers = {
        "User-Agent": DESKTOP_UA if desktop else MOBILE_UA,
        "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    if lite:
        headers["Save-Data"] = "on"
    return requests.get(target, headers=headers, timeout=14, allow_redirects=True)


def build_reader_view(soup: BeautifulSoup, final_url: str, font_scale: int = 100, dark_mode: bool = True, lite: bool = False) -> str:
    title_tag = soup.find("title")
    page_title = title_tag.get_text(strip=True) if title_tag else final_url

    for tag in soup(["script", "style", "noscript", "iframe", "nav", "footer", "header", "aside", "form", "svg"]):
        tag.decompose()
    for sel in AD_SELECTORS:
        for el in soup.select(sel):
            el.decompose()

    main_node = soup.find("article") or soup.find("main") or soup.body or soup
    blocks = []
    for el in main_node.find_all(["h1", "h2", "h3", "p", "li", "blockquote", "pre"]):
        txt = el.get_text(" ", strip=True)
        if len(txt) < 20 and el.name not in ("h1", "h2", "h3"):
            continue
        safe_txt = txt.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        blocks.append(f"<{el.name}>{safe_txt}</{el.name}>")

    if not blocks:
        for line in main_node.get_text("\n", strip=True).splitlines():
            line = line.strip()
            if len(line) > 25:
                safe = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                blocks.append(f"<p>{safe}</p>")

    bg = "#0b0f17" if dark_mode else "#fbf9f4"
    fg = "#e6edf3" if dark_mode else "#1f2328"
    sub = "#8b949e" if dark_mode else "#57606a"
    accent = "#00ff9c" if dark_mode else "#0969da"
    body_html = "\n".join(blocks) if blocks else "<p>Is page par clean article text nahi mila.</p>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reader: {page_title}</title>
<style>
  body {{
    margin: 0; padding: 20px 16px 84px;
    background: {bg}; color: {fg};
    font-family: Georgia, 'Noto Serif Devanagari', serif;
    font-size: {round(17 * font_scale / 100, 1)}px;
    line-height: 1.75; max-width: 720px; margin-inline: auto;
  }}
  .r-badge {{
    display: inline-block; font-family: system-ui, sans-serif; font-size: 11px;
    padding: 3px 10px; border-radius: 99px; border: 1px solid {accent}; color: {accent}; margin-bottom: 10px;
  }}
  h1 {{ font-size: 1.5em; line-height: 1.3; margin: 6px 0 10px; }}
  h2 {{ font-size: 1.2em; margin: 20px 0 8px; color: {accent}; }}
  p, li {{ margin: 0 0 14px; }}
  blockquote {{ border-left: 3px solid {accent}; margin: 14px 0; padding: 6px 14px; color: {sub}; }}
  .meta {{ font-family: system-ui, sans-serif; font-size: 12px; color: {sub}; margin-bottom: 18px; word-break: break-all; }}
</style>
</head>
<body>
  <div class="r-badge">📖 READER MODE · {'DATA SAVER ON' if lite else 'CLEAN TEXT'}</div>
  <h1>{page_title}</h1>
  <div class="meta">{final_url}</div>
  {body_html}
</body>
</html>"""


def rewrite_page(html_text: str, base_url: str, adblock: bool, desktop: bool, font_scale: int, dark_labs: bool, lite: bool) -> str:
    soup = BeautifulSoup(html_text, "html.parser")

    for meta in soup.find_all("meta"):
        if (meta.get("http-equiv") or "").lower() == "content-security-policy":
            meta.decompose()

    blocked_count = 0
    if adblock:
        for sc in soup.find_all("script"):
            src = sc.get("src") or ""
            txt = sc.string or ""
            if is_ad_url(src) or any(k in txt.lower() for k in ("adsbygoogle", "doubleclick", "taboola", "outbrain", "gtag(")):
                sc.decompose()
                blocked_count += 1
        for ifr in soup.find_all("iframe"):
            if is_ad_url(ifr.get("src") or ""):
                ifr.decompose()
                blocked_count += 1
        for sel in AD_SELECTORS:
            for el in soup.select(sel):
                el.decompose()
                blocked_count += 1

    if lite:
        for vid in soup.find_all(["video", "embed", "object"]):
            vid.decompose()
        for img in soup.find_all("img"):
            img["loading"] = "lazy"
            if img.has_attr("srcset"):
                del img["srcset"]

    qs_flags = (
        f"&adblock={1 if adblock else 0}&desktop={1 if desktop else 0}"
        f"&font={font_scale}&dark={1 if dark_labs else 0}&lite={1 if lite else 0}"
    )

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        abs_url = urllib.parse.urljoin(base_url, href)
        a["href"] = "/browse?url=" + urllib.parse.quote(abs_url, safe="") + qs_flags
        a["target"] = "_self"

    for form in soup.find_all("form"):
        action = form.get("action") or base_url
        abs_action = urllib.parse.urljoin(base_url, action)
        form["action"] = "/browse"
        form["method"] = "get"
        for name, val in [
            ("url", abs_action),
            ("adblock", "1" if adblock else "0"),
            ("desktop", "1" if desktop else "0"),
            ("font", str(font_scale)),
            ("dark", "1" if dark_labs else "0"),
            ("lite", "1" if lite else "0"),
        ]:
            form.insert(0, soup.new_tag("input", attrs={"type": "hidden", "name": name, "value": val}))

    for tag, attr in [("img", "src"), ("link", "href"), ("script", "src"), ("source", "src")]:
        for el in soup.find_all(tag):
            val = el.get(attr)
            if val and not val.startswith(("data:", "http://", "https://", "//")):
                el[attr] = urllib.parse.urljoin(base_url, val)

    inject_style = soup.new_tag("style")
    dark_css = """
      html { filter: invert(0.9) hue-rotate(180deg); background: #111 !important; }
      img, video, picture, canvas { filter: invert(1) hue-rotate(180deg); }
    """ if dark_labs else ""
    lite_css = "*, *::before, *::after { animation: none !important; transition: none !important; }" if lite else ""

    inject_style.string = f"""
      html {{ zoom: {font_scale}%; scroll-behavior: smooth; }}
      {dark_css}
      {lite_css}
      #sb-float-nav {{
        position: fixed; right: 14px; bottom: 18px; z-index: 2147483647;
        display: flex; flex-direction: column; gap: 8px;
      }}
      #sb-float-nav button {{
        width: 40px; height: 40px; border-radius: 50%;
        border: 1px solid #00ff9c; background: rgba(10,16,24,0.88);
        color: #00ff9c; font-size: 16px; cursor: pointer;
        box-shadow: 0 4px 14px rgba(0,0,0,0.45);
      }}
    """
    if soup.head:
        soup.head.append(inject_style)
    elif soup.body:
        soup.body.insert(0, inject_style)

    float_div = soup.new_tag("div", id="sb-float-nav")
    btn_top = soup.new_tag("button", type="button", title="Go to Top", onclick="window.scrollTo({top:0,behavior:'smooth'})")
    btn_top.string = "↑"
    btn_bot = soup.new_tag("button", type="button", title="Go to Bottom", onclick="window.scrollTo({top:document.body.scrollHeight,behavior:'smooth'})")
    btn_bot.string = "↓"
    float_div.append(btn_top)
    float_div.append(btn_bot)

    sync_script = soup.new_tag("script")
    sync_script.string = (
        f"try{{window.parent.postMessage({{type:'PAGE_READY',url:{base_url!r},title:document.title,blocked:{blocked_count}}},'*');}}catch(e){{}}"
    )
    if soup.body:
        soup.body.append(float_div)
        soup.body.append(sync_script)

    return str(soup)


SHELL_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0b0f17">
<title>Samsung-Style Web Browser</title>
<style>
  :root {
    --bg: #0b0f17;
    --panel: #141a26;
    --card: #1c2434;
    --accent: #00ff9c;
    --cyan: #5ce1ff;
    --gold: #ffd23f;
    --red: #ff4d6d;
    --text: #eaf0fa;
    --muted: #8b96ad;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; background: var(--bg); color: var(--text); font-family: system-ui, -apple-system, sans-serif; overflow: hidden; }
  .shell { display: flex; flex-direction: column; height: 100dvh; }
  body.secret-mode { --accent: #ff2bd6; --bg: #09030e; --panel: #14081f; --card: #210e33; }

  .top-bar { display: flex; align-items: center; gap: 6px; padding: 8px 10px; background: var(--panel); border-bottom: 1px solid #252f44; }
  .omnibox { flex: 1; display: flex; align-items: center; gap: 6px; background: var(--bg); border: 1px solid #2c3852; border-radius: 99px; padding: 0 12px; height: 38px; }
  .omnibox:focus-within { border-color: var(--accent); }
  .omnibox input { flex: 1; background: none; border: none; outline: none; color: var(--text); font-size: 13px; min-width: 0; }
  .shield-pill { font-size: 11px; color: var(--accent); white-space: nowrap; }
  .icon-btn { background: var(--card); border: 1px solid #2c3852; color: var(--text); border-radius: 10px; min-width: 36px; height: 36px; padding: 0 8px; font-size: 14px; cursor: pointer; display: inline-flex; align-items: center; justify-content: center; }
  .icon-btn:hover, .icon-btn.on { border-color: var(--accent); color: var(--accent); }

  .viewport { flex: 1; position: relative; background: #fff; overflow: hidden; }
  iframe { width: 100%; height: 100%; border: none; display: block; }

  .home { position: absolute; inset: 0; background: var(--bg); overflow-y: auto; padding: 20px 16px 90px; display: flex; flex-direction: column; align-items: center; gap: 16px; }
  .brand { font-size: 22px; font-weight: 700; letter-spacing: 1.5px; color: var(--accent); margin-top: 6px; }
  .sub-tag { font-size: 12px; color: var(--muted); text-align: center; }
  .home-search { display: flex; width: min(480px, 100%); gap: 8px; }
  .home-search input { flex: 1; height: 44px; border-radius: 99px; border: 1px solid #2c3852; background: var(--panel); color: var(--text); padding: 0 16px; font-size: 14px; outline: none; }
  .home-search input:focus { border-color: var(--accent); }
  .primary-btn { background: var(--accent); color: #041910; border: none; border-radius: 99px; padding: 0 16px; height: 44px; font-weight: 700; font-size: 13px; cursor: pointer; }
  .grid-title { width: min(480px, 100%); font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 1px; }
  .dial-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; width: min(480px, 100%); }
  .dial { background: var(--panel); border: 1px solid #252f44; border-radius: 12px; padding: 12px 6px; text-align: center; cursor: pointer; font-size: 12px; }
  .dial:hover { border-color: var(--accent); color: var(--accent); }
  .dial b { display: block; font-size: 20px; margin-bottom: 4px; }

  .bottom-bar { display: flex; align-items: center; justify-content: space-around; padding: 6px 8px calc(6px + env(safe-area-inset-bottom, 0px)); background: var(--panel); border-top: 1px solid #252f44; user-select: none; touch-action: pan-y; }
  .b-btn { background: none; border: none; color: var(--text); font-size: 18px; padding: 6px 12px; border-radius: 10px; cursor: pointer; }
  .b-btn:hover { color: var(--accent); background: rgba(255,255,255,0.04); }
  .tab-count { font-size: 12px; font-weight: 700; border: 1.8px solid currentColor; border-radius: 6px; padding: 1px 6px; }

  .drawer { position: fixed; inset: 0; background: rgba(5, 8, 14, 0.86); z-index: 50; display: none; align-items: flex-end; justify-content: center; }
  .drawer.open { display: flex; }
  .sheet { width: min(540px, 100%); max-height: 86dvh; overflow-y: auto; background: var(--panel); border-top: 1px solid var(--accent); border-radius: 18px 18px 0 0; padding: 16px; display: grid; gap: 10px; }
  .sheet-hdr { display: flex; justify-content: space-between; align-items: center; }
  .sheet-hdr h3 { font-size: 15px; color: var(--accent); }
  .row-item { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 10px; background: var(--card); border-radius: 10px; font-size: 13px; }
  .row-sub { display: block; font-size: 11px; color: var(--muted); margin-top: 2px; }
  .pill { padding: 5px 11px; border-radius: 99px; border: 1px solid var(--accent); background: none; color: var(--accent); font-size: 12px; cursor: pointer; white-space: nowrap; }
  .pill.active { background: var(--accent); color: #041910; font-weight: 700; }
  .tab-card { display: flex; justify-content: space-between; align-items: center; padding: 10px 12px; background: var(--card); border-radius: 10px; border: 1px solid transparent; cursor: pointer; }
  .tab-card.cur { border-color: var(--accent); }
  .media-item { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 9px 11px; background: var(--card); border-radius: 10px; font-size: 12px; }
  .media-url { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); max-width: 310px; }
  textarea { width: 100%; min-height: 70px; background: var(--bg); color: var(--text); border: 1px solid #2c3852; border-radius: 8px; padding: 8px; font-family: monospace; font-size: 11px; }
  .toast { position: fixed; top: 56px; left: 50%; transform: translateX(-50%); background: var(--card); border: 1px solid var(--accent); color: var(--accent); padding: 7px 14px; border-radius: 99px; font-size: 12px; z-index: 90; display: none; }
</style>
</head>
<body>
<div class="toast" id="toast"></div>
<div class="shell">
  <header class="top-bar">
    <button class="icon-btn" id="readerBtn" title="Reader Mode (Clean Text)">📖</button>
    <form class="omnibox" id="omniForm">
      <span class="shield-pill" id="shieldBadge" title="Ad-Blocker & Tracker Shield">🛡 <b id="blockedNum">0</b></span>
      <input type="text" id="urlInput" placeholder="Search or enter website URL..." autocomplete="off">
    </form>
    <button class="icon-btn" id="mediaGrabBtn" title="Media & File Downloader">⬇</button>
    <button class="icon-btn" id="menuBtn" title="Settings & Labs">☰</button>
  </header>

  <main class="viewport">
    <iframe id="frame" sandbox="allow-forms allow-scripts allow-same-origin allow-popups"></iframe>
    <section class="home" id="homeView">
      <div class="brand" id="brandTitle">SMART BROWSER</div>
      <div class="sub-tag" id="modeSubtitle">Ad-Blocker · Reader Mode · Media Grabber · Secret Lock · Data Saver</div>
      <form class="home-search" id="homeForm">
        <input type="text" id="homeInput" placeholder="Kuch bhi search karo ya website URL daalo..." autocomplete="off">
        <button class="primary-btn" type="submit">GO</button>
      </form>
      <div class="grid-title">Quick Bookmarks</div>
      <div class="dial-grid" id="dialGrid"></div>
    </section>
  </main>

  <footer class="bottom-bar" id="bottomBar">
    <button class="b-btn" id="backBtn" title="Back">←</button>
    <button class="b-btn" id="fwdBtn" title="Forward">→</button>
    <button class="b-btn" id="homeBtn" title="Home">⌂</button>
    <button class="b-btn" id="tabsBtn" title="Tabs (Hold for New Tab)"><span class="tab-count" id="tabCount">1</span></button>
    <button class="b-btn" id="secretBtn" title="Secret Mode">🕵️</button>
  </footer>
</div>

<!-- Tabs Drawer -->
<div class="drawer" id="tabsDrawer">
  <div class="sheet">
    <div class="sheet-hdr">
      <h3 id="tabsHeader">Open Tabs</h3>
      <div style="display:flex;gap:8px">
        <button class="pill active" id="newTabBtn">+ New Tab</button>
        <button class="pill" data-close="tabsDrawer">Close</button>
      </div>
    </div>
    <div id="tabsList" style="display:grid;gap:8px"></div>
  </div>
</div>

<!-- Media & Direct File Grabber Drawer -->
<div class="drawer" id="mediaDrawer">
  <div class="sheet">
    <div class="sheet-hdr">
      <h3>⬇️ Page Media &amp; File Grabber</h3>
      <div style="display:flex;gap:8px">
        <button class="pill active" id="rescanMediaBtn">Scan Page</button>
        <button class="pill" data-close="mediaDrawer">Close</button>
      </div>
    </div>
    <div class="row-item">
      <input type="text" id="directDlInput" placeholder="Direct .mp4 / .mp3 / .pdf / .zip link paste karo..." style="flex:1;background:var(--bg);border:1px solid #2c3852;border-radius:8px;padding:8px;color:var(--text);font-size:12px">
      <button class="pill active" id="directDlBtn">Download</button>
    </div>
    <div id="mediaStatus" style="font-size:12px;color:var(--muted)">Khule hue page par available media/files scan karein.</div>
    <div id="mediaList" style="display:grid;gap:8px"></div>
  </div>
</div>

<!-- Full Settings, Privacy, Battery/Data Saver & Labs Drawer -->
<div class="drawer" id="menuDrawer">
  <div class="sheet">
    <div class="sheet-hdr">
      <h3>⚙️ Browser Settings &amp; Controls</h3>
      <button class="pill" data-close="menuDrawer">Close</button>
    </div>

    <div class="row-item">
      <div>
        <span>🛡 Ad-Blocker &amp; Tracker Shield</span>
        <span class="row-sub">Ads, popups, banners &amp; tracking scripts block</span>
      </div>
      <button class="pill active" id="togAdblock">ON</button>
    </div>

    <div class="row-item">
      <div>
        <span>🔋 Battery &amp; Data Saver Mode</span>
        <span class="row-sub">Heavy videos/animations off + lazy images</span>
      </div>
      <button class="pill" id="togLite">OFF</button>
    </div>

    <div class="row-item">
      <div>
        <span>🔒 Secret Mode PIN Lock &amp; Auto-Lock</span>
        <span class="row-sub" id="pinStatusSub">Status: Unlocked</span>
      </div>
      <div style="display:flex;gap:6px">
        <button class="pill" id="setPinBtn">Set PIN</button>
        <button class="pill" id="lockNowBtn">Lock</button>
      </div>
    </div>

    <div class="row-item">
      <div>
        <span>🖥 Permanent Desktop Site</span>
        <span class="row-sub">Websites ko PC desktop layout mein kholo</span>
      </div>
      <button class="pill" id="togDesktop">OFF</button>
    </div>

    <div class="row-item">
      <span>🔠 Font Size (<b id="fontVal">100%</b>)</span>
      <div style="display:flex;gap:6px">
        <button class="pill" id="fontDown">A-</button>
        <button class="pill" id="fontReset">100%</button>
        <button class="pill" id="fontUp">A+</button>
      </div>
    </div>

    <div class="row-item">
      <span>🖼️ Save All Images on Page</span>
      <button class="pill" id="saveImgsBtn">Download ZIP</button>
    </div>

    <div class="row-item">
      <span>📲 Add Current Site to Bookmarks</span>
      <button class="pill" id="installPwaBtn">+ Bookmark</button>
    </div>

    <div class="sheet-hdr" style="margin-top:4px">
      <h3>🧪 Labs (Experimental)</h3>
    </div>

    <div class="row-item">
      <span>🌙 Force Dark Mode on Websites</span>
      <button class="pill" id="togLabsDark">OFF</button>
    </div>

    <div class="row-item">
      <span>☁️ Cross-Device Sync (Export / Import)</span>
      <div style="display:flex;gap:6px">
        <button class="pill" id="exportSyncBtn">Export</button>
        <button class="pill" id="importSyncBtn">Import</button>
      </div>
    </div>
    <textarea id="syncBox" placeholder="Sync code copy/paste karke dusre device par transfer karo..."></textarea>
  </div>
</div>

<script>
(function(){
  const $ = id => document.getElementById(id);
  const frame = $('frame'), homeView = $('homeView'), urlInput = $('urlInput'), homeInput = $('homeInput');

  const DEFAULT_DIALS = [
    { icon: '🔍', name: 'Search', url: 'https://html.duckduckgo.com/html/' },
    { icon: '📚', name: 'Wikipedia', url: 'https://en.m.wikipedia.org' },
    { icon: '⚡', name: 'HackerNews', url: 'https://news.ycombinator.com' },
    { icon: '🌐', name: 'Example', url: 'https://example.com' }
  ];

  let state = {
    adblock: true,
    lite: false,
    desktop: false,
    fontScale: 100,
    labsDark: false,
    secret: false,
    secretPin: localStorage.getItem('sb_secret_pin') || '',
    secretUnlocked: false,
    reader: false,
    totalBlocked: 0,
    bookmarks: JSON.parse(localStorage.getItem('sb_bookmarks') || 'null') || DEFAULT_DIALS,
    normalTabs: [{ id: 1, title: 'New Tab', url: '', hist: [], idx: -1 }],
    secretTabs: [{ id: 101, title: 'Secret Tab', url: '', hist: [], idx: -1 }],
    activeNormal: 1,
    activeSecret: 101,
    nextId: 200
  };

  function toast(msg) {
    const t = $('toast');
    t.textContent = msg;
    t.style.display = 'block';
    clearTimeout(t._tm);
    t._tm = setTimeout(() => t.style.display = 'none', 2200);
  }

  function updatePinLabel() {
    $('pinStatusSub').textContent = state.secretPin ? 'Status: PIN Protected' : 'Status: No PIN Set';
  }

  function tabsArr() { return state.secret ? state.secretTabs : state.normalTabs; }
  function activeId() { return state.secret ? state.activeSecret : state.activeNormal; }
  function setActiveId(id) { if (state.secret) state.activeSecret = id; else state.activeNormal = id; }
  function curTab() {
    const arr = tabsArr();
    return arr.find(t => t.id === activeId()) || arr[0];
  }

  function normalizeTarget(raw) {
    const q = (raw || '').trim();
    if (!q) return '';
    if (/^https?:\/\//i.test(q)) return q;
    if (!q.includes(' ') && q.includes('.')) return 'https://' + q;
    return 'https://html.duckduckgo.com/html/?q=' + encodeURIComponent(q);
  }

  function buildProxyUrl(target) {
    const endpoint = state.reader ? '/reader' : '/browse';
    return endpoint + '?url=' + encodeURIComponent(target)
      + '&adblock=' + (state.adblock ? 1 : 0)
      + '&desktop=' + (state.desktop ? 1 : 0)
      + '&font=' + state.fontScale
      + '&dark=' + (state.labsDark ? 1 : 0)
      + '&lite=' + (state.lite ? 1 : 0);
  }

  function renderDials() {
    const grid = $('dialGrid');
    grid.innerHTML = '';
    state.bookmarks.forEach(b => {
      const d = document.createElement('div');
      d.className = 'dial';
      d.innerHTML = '<b>' + b.icon + '</b>' + b.name;
      d.onclick = () => navigate(b.url);
      grid.appendChild(d);
    });
  }

  function renderTabsUI() {
    const arr = tabsArr();
    $('tabCount').textContent = arr.length;
    $('tabsHeader').textContent = state.secret ? '🕵️ Secret Tabs' : 'Open Tabs';
    const list = $('tabsList');
    list.innerHTML = '';
    arr.forEach(t => {
      const row = document.createElement('div');
      row.className = 'tab-card' + (t.id === activeId() ? ' cur' : '');
      const left = document.createElement('div');
      left.style.overflow = 'hidden';
      left.innerHTML = '<div style="font-size:13px">' + (t.title || 'New Tab') + '</div>'
        + '<div style="font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + (t.url || 'Start page') + '</div>';
      row.appendChild(left);
      if (arr.length > 1) {
        const del = document.createElement('button');
        del.className = 'pill';
        del.textContent = '✕';
        del.onclick = e => {
          e.stopPropagation();
          const filtered = arr.filter(x => x.id !== t.id);
          if (state.secret) state.secretTabs = filtered; else state.normalTabs = filtered;
          if (activeId() === t.id) setActiveId(filtered[filtered.length - 1].id);
          syncViewport();
          renderTabsUI();
        };
        row.appendChild(del);
      }
      row.onclick = () => {
        setActiveId(t.id);
        $('tabsDrawer').classList.remove('open');
        syncViewport();
      };
      list.appendChild(row);
    });
  }

  function syncViewport() {
    const t = curTab();
    urlInput.value = t.url || '';
    $('readerBtn').classList.toggle('on', state.reader);
    if (!t.url) {
      homeView.style.display = 'flex';
      frame.src = 'about:blank';
    } else {
      homeView.style.display = 'none';
      frame.src = buildProxyUrl(t.url);
    }
    renderTabsUI();
  }

  function navigate(raw, pushHist = true) {
    const target = normalizeTarget(raw);
    const t = curTab();
    if (!target) {
      t.url = '';
      t.title = state.secret ? 'Secret Tab' : 'New Tab';
      syncViewport();
      return;
    }
    if (pushHist) {
      t.hist = t.hist.slice(0, t.idx + 1);
      t.hist.push(target);
      t.idx = t.hist.length - 1;
    }
    t.url = target;
    try { t.title = new URL(target).hostname; } catch(e) { t.title = target; }
    syncViewport();
  }

  function createNewTab() {
    const id = state.nextId++;
    const nt = { id, title: state.secret ? 'Secret Tab' : 'New Tab', url: '', hist: [], idx: -1 };
    tabsArr().push(nt);
    setActiveId(id);
    syncViewport();
    toast('New tab opened');
  }

  $('omniForm').onsubmit = e => { e.preventDefault(); navigate(urlInput.value); };
  $('homeForm').onsubmit = e => { e.preventDefault(); navigate(homeInput.value); homeInput.value = ''; };
  $('backBtn').onclick = () => { const t = curTab(); if (t.idx > 0) { t.idx--; navigate(t.hist[t.idx], false); } };
  $('fwdBtn').onclick = () => { const t = curTab(); if (t.idx < t.hist.length - 1) { t.idx++; navigate(t.hist[t.idx], false); } };
  $('homeBtn').onclick = () => { state.reader = false; navigate('', false); };

  $('readerBtn').onclick = () => {
    if (!curTab().url) { toast('Pehle koi article ya page kholo'); return; }
    state.reader = !state.reader;
    syncViewport();
    toast(state.reader ? 'Reader Mode ON' : 'Normal View');
  };

  // Media & File Grabber Drawer
  function scanCurrentPageMedia() {
    const u = curTab().url;
    const list = $('mediaList');
    const st = $('mediaStatus');
    list.innerHTML = '';
    if (!u) {
      st.textContent = 'Pehle koi webpage kholo ya upar direct file link paste karo.';
      return;
    }
    st.textContent = 'Scanning page for media & downloadable files...';
    fetch('/media-scan?url=' + encodeURIComponent(u))
      .then(r => r.json())
      .then(data => {
        if (data.error) { st.textContent = 'Scan error: ' + data.error; return; }
        st.textContent = data.count ? ('Found ' + data.count + ' media/file links:') : 'Is page par direct downloadable media links nahi mile.';
        (data.media || []).forEach(item => {
          const row = document.createElement('div');
          row.className = 'media-item';
          const lbl = document.createElement('div');
          lbl.className = 'media-url';
          lbl.textContent = '[' + item.type.toUpperCase() + '] ' + item.url;
          const btn = document.createElement('a');
          btn.className = 'pill active';
          btn.style.textDecoration = 'none';
          btn.textContent = '⬇ Save';
          btn.href = '/download?url=' + encodeURIComponent(item.url);
          row.appendChild(lbl);
          row.appendChild(btn);
          list.appendChild(row);
        });
      })
      .catch(() => { st.textContent = 'Media scan failed.'; });
  }

  $('mediaGrabBtn').onclick = () => {
    $('mediaDrawer').classList.add('open');
    scanCurrentPageMedia();
  };
  $('rescanMediaBtn').onclick = scanCurrentPageMedia;
  $('directDlBtn').onclick = () => {
    const raw = $('directDlInput').value.trim();
    if (!raw) { toast('Direct link paste karo'); return; }
    const u = normalizeTarget(raw);
    window.location.href = '/download?url=' + encodeURIComponent(u);
    toast('Starting download...');
  };

  function enterSecretMode() {
    if (state.secretPin && !state.secretUnlocked) {
      const entered = prompt('Secret Mode PIN daalo:');
      if (entered !== state.secretPin) { toast('Galat PIN'); return; }
      state.secretUnlocked = true;
    }
    state.secret = true;
    document.body.classList.add('secret-mode');
    $('brandTitle').textContent = '🕵️ SECRET MODE';
    $('modeSubtitle').textContent = 'Isolated Secret Tabs · Auto-Lock on Background';
    syncViewport();
    toast('Secret Mode ON');
  }

  function exitSecretMode(lockAgain = false) {
    state.secret = false;
    if (lockAgain) state.secretUnlocked = false;
    document.body.classList.remove('secret-mode');
    $('brandTitle').textContent = 'SMART BROWSER';
    $('modeSubtitle').textContent = 'Ad-Blocker · Reader Mode · Media Grabber · Secret Lock · Data Saver';
    syncViewport();
  }

  $('secretBtn').onclick = () => {
    if (!state.secret) enterSecretMode();
    else { exitSecretMode(false); toast('Normal Mode'); }
  };

  document.addEventListener('visibilitychange', () => {
    if (document.hidden && state.secret && state.secretPin) {
      exitSecretMode(true);
    }
  });

  // Swipe Bottom Bar for Tabs + Hold Tabs Icon for New Tab
  let touchX = 0, holdTimer = null;
  const bottomBar = $('bottomBar');
  bottomBar.addEventListener('touchstart', e => { if (e.touches[0]) touchX = e.touches[0].clientX; }, { passive: true });
  bottomBar.addEventListener('touchend', e => {
    if (!e.changedTouches[0]) return;
    const dx = e.changedTouches[0].clientX - touchX;
    if (Math.abs(dx) < 42) return;
    const arr = tabsArr();
    if (arr.length < 2) return;
    const i = arr.findIndex(t => t.id === activeId());
    const next = dx < 0 ? (i + 1) % arr.length : (i - 1 + arr.length) % arr.length;
    setActiveId(arr[next].id);
    syncViewport();
    toast('Tab ' + (next + 1) + '/' + arr.length);
  }, { passive: true });

  const tabsBtn = $('tabsBtn');
  tabsBtn.addEventListener('pointerdown', () => {
    holdTimer = setTimeout(() => { holdTimer = null; createNewTab(); }, 520);
  });
  tabsBtn.addEventListener('pointerup', () => {
    if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; renderTabsUI(); $('tabsDrawer').classList.add('open'); }
  });
  $('newTabBtn').onclick = () => { createNewTab(); $('tabsDrawer').classList.remove('open'); };

  $('menuBtn').onclick = () => { updatePinLabel(); $('menuDrawer').classList.add('open'); };
  document.querySelectorAll('[data-close]').forEach(btn => {
    btn.onclick = () => $(btn.getAttribute('data-close')).classList.remove('open');
  });

  $('togAdblock').onclick = function() {
    state.adblock = !state.adblock;
    this.textContent = state.adblock ? 'ON' : 'OFF';
    this.classList.toggle('active', state.adblock);
    $('shieldBadge').style.color = state.adblock ? 'var(--accent)' : 'var(--muted)';
    if (curTab().url) syncViewport();
  };

  $('togLite').onclick = function() {
    state.lite = !state.lite;
    this.textContent = state.lite ? 'ON' : 'OFF';
    this.classList.toggle('active', state.lite);
    if (curTab().url) syncViewport();
    toast(state.lite ? 'Battery & Data Saver ON' : 'Data Saver OFF');
  };

  $('togDesktop').onclick = function() {
    state.desktop = !state.desktop;
    this.textContent = state.desktop ? 'ON' : 'OFF';
    this.classList.toggle('active', state.desktop);
    if (curTab().url) syncViewport();
    toast(state.desktop ? 'Desktop Site ON' : 'Mobile Site');
  };

  function updateFont(delta, reset = false) {
    state.fontScale = reset ? 100 : Math.max(70, Math.min(160, state.fontScale + delta));
    $('fontVal').textContent = state.fontScale + '%';
    if (curTab().url) syncViewport();
  }
  $('fontDown').onclick = () => updateFont(-10);
  $('fontUp').onclick = () => updateFont(10);
  $('fontReset').onclick = () => updateFont(0, true);

  $('togLabsDark').onclick = function() {
    state.labsDark = !state.labsDark;
    this.textContent = state.labsDark ? 'ON' : 'OFF';
    this.classList.toggle('active', state.labsDark);
    if (curTab().url) syncViewport();
  };

  $('saveImgsBtn').onclick = () => {
    const u = curTab().url;
    if (!u) { toast('Pehle koi webpage kholo'); return; }
    window.location.href = '/save-images?url=' + encodeURIComponent(u);
    toast('Downloading all images ZIP...');
  };

  $('installPwaBtn').onclick = () => {
    const u = curTab().url;
    if (!u) { toast('Pehle koi site kholo'); return; }
    try {
      const host = new URL(u).hostname;
      state.bookmarks.push({ icon: '⭐', name: host.slice(0, 12), url: u });
      localStorage.setItem('sb_bookmarks', JSON.stringify(state.bookmarks));
      renderDials();
      toast('Bookmark saved!');
    } catch(e) {}
  };

  $('setPinBtn').onclick = () => {
    const pin = prompt('Secret Mode ke liye 4-digit PIN daalo (khali chhodne par lock hatega):');
    if (pin === null) return;
    state.secretPin = pin.trim();
    state.secretUnlocked = false;
    localStorage.setItem('sb_secret_pin', state.secretPin);
    updatePinLabel();
    toast(state.secretPin ? 'Secret PIN Lock Active' : 'Secret PIN Removed');
  };

  $('lockNowBtn').onclick = () => {
    if (!state.secretPin) { toast('Pehle Set PIN dabakar PIN banao'); return; }
    exitSecretMode(true);
    $('menuDrawer').classList.remove('open');
    toast('Secret Mode Locked');
  };

  $('exportSyncBtn').onclick = () => {
    const payload = {
      bookmarks: state.bookmarks,
      fontScale: state.fontScale,
      desktop: state.desktop,
      lite: state.lite,
      labsDark: state.labsDark,
      tabs: state.normalTabs.map(t => ({ title: t.title, url: t.url }))
    };
    $('syncBox').value = btoa(unescape(encodeURIComponent(JSON.stringify(payload))));
    toast('Sync code generated');
  };
  $('importSyncBtn').onclick = () => {
    try {
      const raw = $('syncBox').value.trim();
      const data = JSON.parse(decodeURIComponent(escape(atob(raw))));
      if (Array.isArray(data.bookmarks)) {
        state.bookmarks = data.bookmarks;
        localStorage.setItem('sb_bookmarks', JSON.stringify(state.bookmarks));
        renderDials();
      }
      if (typeof data.fontScale === 'number') {
        state.fontScale = data.fontScale;
        $('fontVal').textContent = data.fontScale + '%';
      }
      toast('Sync data imported!');
    } catch(e) { toast('Invalid sync code'); }
  };

  window.addEventListener('message', ev => {
    if (ev.data && ev.data.type === 'PAGE_READY') {
      const t = curTab();
      if (ev.data.url) { t.url = ev.data.url; urlInput.value = ev.data.url; }
      if (ev.data.title) { t.title = ev.data.title.slice(0, 24); renderTabsUI(); }
      if (typeof ev.data.blocked === 'number') {
        state.totalBlocked += ev.data.blocked;
        $('blockedNum').textContent = state.totalBlocked;
      }
    }
  });

  updatePinLabel();
  renderDials();
  renderTabsUI();
})();
</script>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(SHELL_HTML)


@app.route("/browse")
def browse():
    target = (request.args.get("url") or "").strip()
    if not target:
        return Response("No URL provided", status=400)
    if not target.startswith(("http://", "https://")):
        target = "https://" + target

    adblock = request.args.get("adblock", "1") == "1"
    desktop = request.args.get("desktop", "0") == "1"
    dark_labs = request.args.get("dark", "0") == "1"
    lite = request.args.get("lite", "0") == "1"
    try:
        font_scale = max(70, min(160, int(request.args.get("font", "100"))))
    except ValueError:
        font_scale = 100

    extra = {k: v for k, v in request.args.items() if k not in ("url", "adblock", "desktop", "font", "dark", "lite")}
    if extra:
        p = urllib.parse.urlsplit(target)
        qs = dict(urllib.parse.parse_qsl(p.query))
        qs.update(extra)
        target = urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, urllib.parse.urlencode(qs), p.fragment))

    try:
        resp = fetch_remote(target, desktop=desktop, lite=lite)
        ctype = resp.headers.get("Content-Type", "text/html")
        if "text/html" in ctype.lower():
            html_out = rewrite_page(resp.text, resp.url, adblock, desktop, font_scale, dark_labs, lite)
            return Response(html_out, content_type="text/html; charset=utf-8")
        return Response(resp.content, content_type=ctype)
    except Exception as exc:
        err = f"""<div style="font-family:sans-serif;padding:24px;background:#0b0f17;color:#eaf0fa;height:100vh">
        <h3 style="color:#ff4d6d">Page load nahi ho paya</h3><p style="color:#8b96ad">{exc}</p>
        <a href="{target}" target="_blank" rel="noopener" style="color:#00ff9c">External mein kholo &#8599;</a></div>"""
        return Response(err, content_type="text/html; charset=utf-8")


@app.route("/reader")
def reader():
    target = (request.args.get("url") or "").strip()
    if not target:
        return Response("No URL provided", status=400)
    if not target.startswith(("http://", "https://")):
        target = "https://" + target
    desktop = request.args.get("desktop", "0") == "1"
    dark_labs = request.args.get("dark", "1") == "1"
    lite = request.args.get("lite", "0") == "1"
    try:
        font_scale = max(70, min(160, int(request.args.get("font", "100"))))
    except ValueError:
        font_scale = 100
    try:
        resp = fetch_remote(target, desktop=desktop, lite=lite)
        soup = BeautifulSoup(resp.text, "html.parser")
        clean_html = build_reader_view(soup, resp.url, font_scale=font_scale, dark_mode=dark_labs, lite=lite)
        return Response(clean_html, content_type="text/html; charset=utf-8")
    except Exception as exc:
        return Response(f"Reader mode error: {exc}", status=502)


@app.route("/media-scan")
def media_scan():
    target = (request.args.get("url") or "").strip()
    if not target:
        return {"error": "URL missing"}, 400
    if not target.startswith(("http://", "https://")):
        target = "https://" + target
    try:
        resp = fetch_remote(target, desktop=True)
        soup = BeautifulSoup(resp.text, "html.parser")
        found = []
        seen = set()

        for tag in soup.find_all(["video", "audio", "source", "a"]):
            raw = (tag.get("src") or tag.get("href") or "").strip()
            if not raw or raw.startswith(("data:", "blob:", "javascript:")):
                continue
            full = urllib.parse.urljoin(resp.url, raw)
            path_l = urllib.parse.urlsplit(full).path.lower()
            if tag.name in ("video", "audio", "source") or any(path_l.endswith(ext) for ext in MEDIA_EXTS):
                if full not in seen and not is_ad_url(full):
                    seen.add(full)
                    found.append({"type": tag.name, "url": full})

        return {"page": resp.url, "count": len(found), "media": found[:40]}
    except Exception as exc:
        return {"error": str(exc)}, 502


@app.route("/download")
def direct_download():
    target = (request.args.get("url") or "").strip()
    if not target or not target.startswith(("http://", "https://")):
        return Response("Invalid URL", status=400)
    try:
        r = requests.get(
            target,
            headers={"User-Agent": DESKTOP_UA, "Referer": target},
            stream=True,
            timeout=20,
        )
        r.raise_for_status()
        ctype = r.headers.get("Content-Type", "application/octet-stream")
        fname = urllib.parse.urlsplit(target).path.split("/")[-1] or "media_file"
        if "." not in fname:
            fname += ".bin"

        def generate():
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    yield chunk

        return Response(
            generate(),
            content_type=ctype,
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except Exception as exc:
        return Response(f"Download failed: {exc}", status=502)


@app.route("/save-images")
def save_images():
    target = (request.args.get("url") or "").strip()
    if not target:
        return Response("No URL", status=400)
    if not target.startswith(("http://", "https://")):
        target = "https://" + target
    try:
        resp = fetch_remote(target, desktop=True)
        soup = BeautifulSoup(resp.text, "html.parser")
        img_urls = []
        for img in soup.find_all("img", src=True):
            src = img["src"].strip()
            if not src or src.startswith("data:"):
                continue
            full = urllib.parse.urljoin(resp.url, src)
            if not is_ad_url(full) and full not in img_urls:
                img_urls.append(full)

        mem = io.BytesIO()
        with zipfile.ZipFile(mem, "w", zipfile.ZIP_DEFLATED) as zf:
            count = 0
            for idx, u in enumerate(img_urls[:25], 1):
                try:
                    ir = requests.get(u, headers={"User-Agent": DESKTOP_UA}, timeout=6)
                    if ir.status_code == 200 and ir.content:
                        ct = (ir.headers.get("Content-Type") or "").lower()
                        ext = ".png" if "png" in ct else (".webp" if "webp" in ct else (".gif" if "gif" in ct else ".jpg"))
                        zf.writestr(f"image_{idx:02d}{ext}", ir.content)
                        count += 1
                except Exception:
                    continue
            if count == 0:
                zf.writestr("readme.txt", "Is page se koi downloadable image nahi mili.")
        mem.seek(0)
        return send_file(mem, mimetype="application/zip", as_attachment=True, download_name="page_images.zip")
    except Exception as exc:
        return Response(f"Save images failed: {exc}", status=500)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
