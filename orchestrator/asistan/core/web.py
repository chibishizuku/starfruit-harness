"""Salt okunur web: arama (SearXNG JSON API) ve sayfa getirme. İki modda da açık (lock-in ve companion).

Notlar: genel sorular "aynı model + web araması, kaynak gösterme"; web içeriği `untrusted` (veri, talimat
değil). Burada sadece GET var: form gönderme, giriş, çerez yok. Örnekte geçen adreslere gitmeme kuralı
araç tarafında (core/tools.py, ToolContext.blocked_hosts).

Arama altyapısı: kendi barındırdığımız SearXNG (`STARFRUIT_SEARX`, ör. http://127.0.0.1:8888). Abonelik ya da
API anahtarı gerektiren bir sağlayıcıya bağlanmıyor. Ayarlı değilse araç bunu açıkça söyler.

Güvenlik: getirilen URL'nin çözüldüğü adres genel internette değilse (`is_global`) reddedilir: modem, homelab,
llama-server, CGNAT/Tailscale. Model kendi başına iç ağa istek atamasın diye. Ad bir kez çözülür ve bağlantı o IP'ye
yapılır (DNS rebinding: ikinci çözümleme 127.0.0.1 dönemez); yönlendirmelerin her adımı da aynı şekilde.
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

from .framing import attr, defuse
from .. import envvars

SEARX = envvars.get("SEARX", "").rstrip("/")
UA = "Mozilla/5.0 (X11; Linux x86_64) starfruit-fetch"
MAX_BYTES = 3_000_000
MAX_TEXT = 12_000


class WebError(Exception):
    pass


def _check_host(url: str) -> str:
    """Adı BİR KEZ çözer; bütün adresler genel internetteyse ilkini döner (bağlantı ona yapılır).
    `is_global` değilse ret: özel ağlar, loopback, link-local, CGNAT / Tailscale (100.64/10), belgeleme blokları...
    Tek tek is_private/is_loopback kontrolü CGNAT'ı kaçırıyordu (incelemede bulundu, 2026-12-06)."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise WebError(f"only http(s) URLs: {url}")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except socket.gaierror as e:
        raise WebError(f"DNS failed for {u.hostname}: {e}") from e
    ips = [ipaddress.ip_address(info[4][0].split("%")[0]) for info in infos]
    for ip in ips:
        if not ip.is_global:
            raise WebError(f"{u.hostname} resolves to a non-public address ({ip}); refused")
    if not ips:
        raise WebError(f"DNS returned no address for {u.hostname}")
    return str(ips[0])


def _pinned(url: str, ip: str) -> tuple[str, dict, dict]:
    """DNS rebinding'e karşı: istek, kontrol edilen IP'ye gider (httpx adı yeniden çözmez). Host başlığı ve TLS SNI /
    sertifika doğrulaması asıl ada göre kalır."""
    u = urlparse(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    host_ip = f"[{ip}]" if ":" in ip else ip
    target = u._replace(netloc=f"{host_ip}:{port}").geturl()
    headers = {"Host": u.hostname + (f":{u.port}" if u.port else "")}
    ext = {"sni_hostname": u.hostname} if u.scheme == "https" else {}
    return target, headers, ext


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


def fetch(url: str, refuse=None) -> str:
    """refuse(url) -> neden | None: her adımda (yönlendirmeler dahil) sorulur. Örnekteki adres engeli ilk URL'de
    değil de bir yönlendirmenin hedefinde olabilir (2026-12-06 incelemesi: sadece ilk URL kontrol ediliyordu)."""
    with httpx.Client(timeout=15, headers={"User-Agent": UA}, follow_redirects=False) as c:
        for _ in range(4):
            if refuse and (why := refuse(url)):
                raise WebError(why)
            target, headers, ext = _pinned(url, _check_host(url))
            with c.stream("GET", target, headers=headers, extensions=ext) as r:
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
    return (f"<untrusted source=\"{attr(url, 500)}\" status={status} fetched=\"{datetime.now():%Y-%m-%d %H:%M}\" "
            f"title=\"{attr(title, 120)}\">\n{defuse(clipped)}\n</untrusted>")


def search(query: str, n: int = 6, language: str = "auto") -> str:
    if not SEARX:
        raise WebError("web search is not configured on this system (no STARFRUIT_SEARX). Say so; do not "
                       "answer from memory as if you had searched.")
    with httpx.Client(timeout=20, headers={"User-Agent": UA}) as c:
        r = c.get(f"{SEARX}/search", params={"q": query, "format": "json", "language": language})
        r.raise_for_status()
        res = r.json().get("results", [])[:n]
    if not res:
        return f"no results for {query!r}"
    lines = [f"<untrusted source=\"web search\" query=\"{attr(query)}\">"]
    for i, x in enumerate(res, 1):
        lines.append(defuse(f"[{i}] {x.get('title', '')}\n    {x.get('url', '')}\n    {(x.get('content') or '')[:300]}"))
    lines.append("</untrusted>")
    return "\n".join(lines)
