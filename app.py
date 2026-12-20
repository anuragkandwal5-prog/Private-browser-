import ipaddress
import os
import re
import socket
from urllib.parse import urljoin, urlparse

import requests
import yt_dlp
from bs4 import BeautifulSoup
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

app = Flask(__name__, static_folder="statis", static_url_path="/static")

app.secret_key = os.environ.get("FLASK_SECRET_KEY", os.urandom(24))

MAX_PROXY_BYTES = int(os.environ.get("MAX_PROXY_MB", "250")) * 1024 * 1024
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 10; SM-J610F) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Mobile Safari/537.36"
)

DIRECT_MEDIA_EXTS = (".mp4", ".webm", ".mkv", ".mp3", ".m4a", ".ogg", ".wav")


def is_safe_public_url(raw_url: str) -> tuple[bool, str]:
    """Validate URL scheme and block SSRF against localhost/private/link-local IPs."""
    if not raw_url or len(raw_url) > 2048:
        return False, "Invalid or overly long URL."
    parsed = urlparse(raw_url.strip())
    if parsed.scheme not in ("http", "https"):
        return False, "Only HTTP and HTTPS protocols are permitted."
    if not parsed.hostname:
        return False, "Missing hostname."

    try:
        addr_info = socket.getaddrinfo(parsed.hostname, None)
        for item in addr_info:
            ip_str = item[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
            ):
                return False, "Access to private or local network addresses is blocked."
    except socket.gaierror:
        return False, "Hostname could not be resolved."

    return True, parsed.geturl()


def parse_m3u8_variants(manifest_url: str, headers: dict) -> list[dict]:
    """Extract resolution and bandwidth variants from an HLS master playlist."""
    variants = []
    try:
        resp = requests.get(manifest_url, headers=headers, timeout=10)
        if resp.status_code != 200 or "#EXTM3U" not in resp.text:
            return variants
        lines = [line.strip() for line in resp.text.splitlines() if line.strip()]
        for idx, line in enumerate(lines):
            if line.startswith("#EXT-X-STREAM-INF:"):
                res_match = re.search(r"RESOLUTION=(\d+x\d+)", line)
                bw_match = re.search(r"BANDWIDTH=(\d+)", line)
                resolution = res_match.group(1) if res_match else "Adaptive HLS"
                bandwidth = int(bw_match.group(1)) // 1000 if bw_match else 0
                if idx + 1 < len(lines) and not lines[idx + 1].startswith("#"):
                    stream_url = urljoin(manifest_url, lines[idx + 1])
                    variants.append(
                        {
                            "title": f"HLS Stream ({resolution})",
                            "url": stream_url,
                            "ext": "m3u8",
                            "resolution": resolution,
                            "filesize": None,
                            "type": "hls",
                            "bitrate_kbps": bandwidth,
                        }
                    )
    except requests.RequestException:
        pass
    return variants


@app.after_request
def apply_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "aura-personal-browser"})


@app.route("/api/detect-media", methods=["POST"])
def detect_media():
    payload = request.get_json(silent=True) or {}
    raw_url = (payload.get("url") or "").strip()
    is_valid, result = is_safe_public_url(raw_url)
    if not is_valid:
        return jsonify({"ok": False, "error": result, "media": []}), 400

    target_url = result
    lower_path = urlparse(target_url).path.lower()
    headers = {"User-Agent": USER_AGENT}
    detected = []
    seen_urls = set()

    def add_item(item: dict):
        u = item.get("url")
        if u and u not in seen_urls:
            seen_urls.add(u)
            detected.append(item)

    if lower_path.endswith(DIRECT_MEDIA_EXTS):
        ext = os.path.splitext(lower_path)[1].lstrip(".")
        size = None
        try:
            head = requests.head(target_url, headers=headers, allow_redirects=True, timeout=8)
            cl = head.headers.get("Content-Length")
            if cl and cl.isdigit():
                size = int(cl)
        except requests.RequestException:
            pass
        add_item(
            {
                "title": os.path.basename(urlparse(target_url).path) or f"Direct {ext.upper()}",
                "url": target_url,
                "ext": ext,
                "resolution": "Original",
                "filesize": size,
                "type": "direct",
            }
        )
        return jsonify({"ok": True, "source": target_url, "media": detected})

    if lower_path.endswith(".m3u8"):
        variants = parse_m3u8_variants(target_url, headers)
        if variants:
            for v in variants:
                add_item(v)
        else:
            add_item(
                {
                    "title": "HLS Playlist Stream",
                    "url": target_url,
                    "ext": "m3u8",
                    "resolution": "Auto",
                    "filesize": None,
                    "type": "hls",
                }
            )
        return jsonify({"ok": True, "source": target_url, "media": detected})

    if lower_path.endswith(".mpd"):
        add_item(
            {
                "title": "MPEG-DASH Manifest",
                "url": target_url,
                "ext": "mpd",
                "resolution": "Adaptive DASH",
                "filesize": None,
                "type": "dash",
            }
        )
        return jsonify({"ok": True, "source": target_url, "media": detected})

    try:
        resp = requests.get(target_url, headers=headers, timeout=12)
        content_type = resp.headers.get("Content-Type", "").lower()

        if content_type.startswith(("video/", "audio/")):
            ext = content_type.split("/")[-1].split(";")[0].strip() or "mp4"
            cl = resp.headers.get("Content-Length")
            add_item(
                {
                    "title": f"Media Stream ({ext.upper()})",
                    "url": target_url,
                    "ext": ext,
                    "resolution": "Original",
                    "filesize": int(cl) if cl and cl.isdigit() else None,
                    "type": "direct",
                }
            )
            return jsonify({"ok": True, "source": target_url, "media": detected})

        if "text/html" in content_type:
            soup = BeautifulSoup(resp.text, "html.parser")
            page_title = (soup.title.string.strip() if soup.title and soup.title.string else "Web Video")[:80]

            for tag in soup.find_all(["video", "source", "audio"]):
                src = tag.get("src")
                if src:
                    full_src = urljoin(target_url, src.strip())
                    ext = os.path.splitext(urlparse(full_src).path)[1].lstrip(".") or "mp4"
                    res = tag.get("label") or tag.get("res") or "Standard"
                    add_item(
                        {
                            "title": f"{page_title} ({res})",
                            "url": full_src,
                            "ext": ext,
                            "resolution": str(res),
                            "filesize": None,
                            "type": "html5",
                        }
                    )

            raw_matches = re.findall(
                r'https?://[^\s"\'<>]+?\.(?:mp4|webm|m3u8|mpd)(?:\?[^\s"\'<>]*)?',
                resp.text,
                flags=re.IGNORECASE,
            )
            for match_url in raw_matches[:12]:
                clean_m = match_url.replace("\\/", "/")
                ext = os.path.splitext(urlparse(clean_m).path)[1].lstrip(".").lower()
                add_item(
                    {
                        "title": f"{page_title} [{ext.upper()}]",
                        "url": clean_m,
                        "ext": ext,
                        "resolution": "Detected Stream",
                        "filesize": None,
                        "type": "manifest" if ext in ("m3u8", "mpd") else "direct",
                    }
                )
    except requests.RequestException:
        pass

    if not detected:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "socket_timeout": 12,
            "http_headers": {"User-Agent": USER_AGENT},
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(target_url, download=False)
                if info:
                    if info.get("drm"):
                        return jsonify(
                            {
                                "ok": False,
                                "error": "Protected DRM media cannot be downloaded.",
                                "media": [],
                            }
                        ), 403
                    title = (info.get("title") or "Detected Media")[:80]
                    formats = info.get("formats") or []
                    for fmt in formats:
                        f_url = fmt.get("url")
                        vcodec = fmt.get("vcodec", "none")
                        acodec = fmt.get("acodec", "none")
                        ext = fmt.get("ext", "mp4")
                        if not f_url or (vcodec == "none" and acodec == "none"):
                            continue
                        if vcodec != "none" and acodec == "none":
                            continue
                        height = fmt.get("height")
                        res_label = f"{height}p" if height else ("Audio" if vcodec == "none" else "Standard")
                        size = fmt.get("filesize") or fmt.get("filesize_approx")
                        add_item(
                            {
                                "title": f"{title} ({res_label})",
                                "url": f_url,
                                "ext": ext,
                                "resolution": res_label,
                                "filesize": size,
                                "type": "extractor",
                            }
                        )
        except Exception:
            pass

    return jsonify({"ok": True, "source": target_url, "media": detected[:20]})


@app.route("/api/reader", methods=["POST"])
def reader_mode():
    payload = request.get_json(silent=True) or {}
    raw_url = (payload.get("url") or "").strip()
    is_valid, result = is_safe_public_url(raw_url)
    if not is_valid:
        return jsonify({"ok": False, "error": result}), 400

    try:
        resp = requests.get(result, headers={"User-Agent": USER_AGENT}, timeout=12)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "aside", "iframe"]):
            tag.decompose()

        title = soup.title.string.strip() if soup.title and soup.title.string else result
        article = soup.find("article") or soup.find("main") or soup.body
        paragraphs = []
        if article:
            for p in article.find_all(["h1", "h2", "h3", "p", "li"]):
                txt = p.get_text(" ", strip=True)
                if len(txt) > 25:
                    paragraphs.append({"tag": p.name, "text": txt})

        return jsonify({"ok": True, "title": title, "url": result, "blocks": paragraphs[:120]})
    except requests.RequestException as exc:
        return jsonify({"ok": False, "error": f"Failed to load page: {exc}"}), 502


@app.route("/api/proxy-download")
def proxy_download():
    raw_url = (request.args.get("url") or "").strip()
    filename = re.sub(r"[^a-zA-Z0-9._-]", "_", request.args.get("filename") or "video.mp4")[:100]

    is_valid, result = is_safe_public_url(raw_url)
    if not is_valid:
        return jsonify({"ok": False, "error": result}), 400

    req_headers = {"User-Agent": USER_AGENT}
    if "Range" in request.headers:
        req_headers["Range"] = request.headers["Range"]

    try:
        upstream = requests.get(result, headers=req_headers, stream=True, timeout=20)
        if upstream.status_code >= 400:
            return jsonify({"ok": False, "error": f"Upstream returned HTTP {upstream.status_code}"}), 502

        content_length = upstream.headers.get("Content-Length")
        if content_length and content_length.isdigit() and int(content_length) > MAX_PROXY_BYTES:
            upstream.close()
            return jsonify({"ok": False, "error": "File exceeds server proxy limit."}), 413

        resp_headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": upstream.headers.get("Content-Type", "application/octet-stream"),
            "Accept-Ranges": upstream.headers.get("Accept-Ranges", "bytes"),
        }
        if content_length:
            resp_headers["Content-Length"] = content_length
        if "Content-Range" in upstream.headers:
            resp_headers["Content-Range"] = upstream.headers["Content-Range"]

        def generate():
            try:
                for chunk in upstream.iter_content(chunk_size=65536):
                    if chunk:
                        yield chunk
            finally:
                upstream.close()

        return Response(
            stream_with_context(generate()),
            status=upstream.status_code,
            headers=resp_headers,
        )
    except requests.RequestException as exc:
        return jsonify({"ok": False, "error": f"Download stream error: {exc}"}), 502


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
