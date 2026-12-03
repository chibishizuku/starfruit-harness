"""Salt okunur web: arama (SearXNG JSON API) ve sayfa getirme. İki modda da açık (lock-in ve companion).

Notlar: genel sorular "aynı model + web araması, kaynak gösterme"; web içeriği `untrusted` (veri, talimat
değil). Burada sadece GET var: form gönderme, giriş, çerez yok. Örnekte geçen adreslere gitmeme kuralı
araç tarafında (core/tools.py, ToolContext.blocked_hosts).

Arama altyapısı: kendi barındırdığımız SearXNG (`ASISTAN_SEARX`, ör. http://127.0.0.1:8888). Abonelik ya da
API anahtarı gerektiren bir sağlayıcıya bağlanmıyor. Ayarlı değilse araç bunu açıkça söyler.

Güvenlik: getirilen URL'nin çözüldüğü adres özel/yerel ağdaysa reddedilir (modem, homelab, llama-server).
Model kendi başına iç ağa istek atamasın diye; yönlendirmelerin her adımı da kontrol edilir.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

SEARX = os.environ.get("ASISTAN_SEARX", "").rstrip("/")
UA = "Mozilla/5.0 (X11; Linux x86_64) asistan-fetch"
MAX_BYTES = 3_000_000
MAX_TEXT = 12_000


class WebError(Exception):
    pass


def _check_host(url: str) -> None:
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise WebError(f"only http(s) URLs: {url}")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except socket.gaierror as e:
        raise WebError(f"DNS failed for {u.hostname}: {e}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise WebError(f"{u.hostname} resolves to a local/private address ({ip}); refused")


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "section", "article", "td"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    p = _Text()
    p.feed(html)
    text = re.sub(r"[ \t]+", " ", "".join(p.out))
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return p.title.strip(), text


def fetch(url: str) -> str:
    with httpx.Client(timeout=15, headers={"User-Agent": UA}, follow_redirects=False) as c:
        for _ in range(4):
            _check_host(url)
            with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                ctype = r.headers.get("content-type", "")
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        break
                status = r.status_code
                break
        else:
            raise WebError("too many redirects")
    if "html" in ctype or body.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        title, text = html_to_text(body.decode(errors="replace"))
    elif ctype.startswith("text/") or "json" in ctype:
        title, text = "", body.decode(errors="replace")
    else:
        raise WebError(f"unsupported content type {ctype!r} (only html/text)")
    clipped = text[:MAX_TEXT] + (f"\n...[{len(text) - MAX_TEXT} chars cut]" if len(text) > MAX_TEXT else "")
    return (f"<untrusted source=\"{url}\" status={status} fetched=\"{datetime.now():%Y-%m-%d %H:%M}\" "
            f"title=\"{title[:120]}\">\n{clipped}\n</untrusted>")


def search(query: str, n: int = 6, language: str = "auto") -> str:
    if not SEARX:
        raise WebError("web search is not configured on this system (no ASISTAN_SEARX). Say so; do not "
                       "answer from memory as if you had searched.")
    with httpx.Client(timeout=20, headers={"User-Agent": UA}) as c:
        r = c.get(f"{SEARX}/search", params={"q": query, "format": "json", "language": language})
        r.raise_for_status()
        res = r.json().get("results", [])[:n]
    if not res:
        return f"no results for {query!r}"
    lines = [f"<untrusted source=\"web search\" query=\"{query}\">"]
    for i, x in enumerate(res, 1):
        lines.append(f"[{i}] {x.get('title', '')}\n    {x.get('url', '')}\n    {(x.get('content') or '')[:300]}")
    lines.append("</untrusted>")
    return "\n".join(lines)
