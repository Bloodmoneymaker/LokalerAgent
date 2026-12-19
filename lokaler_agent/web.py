"""Internet-Werkzeuge: Websuche (DuckDuckGo, ohne API-Key) und Webseiten als Text abrufen."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
MAX_PAGE = 20_000


class WebError(Exception):
    pass


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def _real_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    q = parse_qs(urlparse(href).query)
    if "uddg" in q:
        return unquote(q["uddg"][0])
    return href


def web_search(query: str, max_results: int = 8) -> list[dict]:
    try:
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": query, "kl": "de-de"},
                          headers={"User-Agent": UA}, timeout=15)
        r.raise_for_status()
    except requests.RequestException as e:
        raise WebError(f"Suche fehlgeschlagen: {e}") from e

    page = r.text
    links = re.findall(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.S)
    snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', page, re.S)
    results = []
    for i, (href, title) in enumerate(links):
        url = _real_url(html.unescape(href))
        if "duckduckgo.com/y.js" in url:  # Werbung
            continue
        results.append({"title": _clean(title), "url": url,
                        "snippet": _clean(snippets[i]) if i < len(snippets) else ""})
        if len(results) >= max_results:
            break
    return results


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "iframe"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "pre"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.parts.append("## ")
        elif tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        t = "".join(self.parts)
        t = re.sub(r"[ \t\r\f\v]+", " ", t)
        lines = [ln.strip() for ln in t.split("\n")]
        lines = [ln for ln in lines if ln not in ("-", "##", "- ##")]
        t = re.sub(r"\n\s*\n+", "\n\n", "\n".join(lines))
        return t.strip()


def fetch_url(url: str, max_chars: int = MAX_PAGE) -> str:
    if not re.match(r"^https?://", url or "", re.I):
        raise WebError("Nur http(s)-Adressen sind erlaubt.")
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
    except requests.RequestException as e:
        raise WebError(f"Abruf fehlgeschlagen: {e}") from e
    if r.status_code >= 400:
        raise WebError(f"HTTP {r.status_code} für {url}")
    ctype = r.headers.get("Content-Type", "")
    if "html" not in ctype and "text" not in ctype and "json" not in ctype:
        raise WebError(f"Kein Text-Inhalt ({ctype or 'unbekannt'}).")
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    if "html" in ctype:
        p = _TextExtractor()
        p.feed(r.text)
        body = p.text()
        title = p.title.strip()
        out = (f"# {title}\n" if title else "") + f"Quelle: {r.url}\n\n{body}"
    else:
        out = f"Quelle: {r.url}\n\n{r.text}"
    if len(out) > max_chars:
        out = out[:max_chars] + f"\n… (gekürzt, {len(out)} Zeichen gesamt)"
    return out
