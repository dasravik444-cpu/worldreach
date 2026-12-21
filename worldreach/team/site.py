"""Read a business's own website: the home page and up to two pages about it (about / services / story).
Standard library only. Text only; nothing is stored but what the preview shows."""
from __future__ import annotations

import html
import re
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (compatible; site-reader; one visit per page)"
MAX_BYTES = 600_000
ABOUT = re.compile(r"about|story|who-we-are|our-team|services|what-we-do|history", re.I)
_DROP = re.compile(r"<(script|style|noscript|svg|nav|footer|header|form)\b.*?</\1>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
# a customer's review ("I've been going to Daria for six years") is not the business speaking about itself
_TESTIMONIAL = re.compile(r"^\W*(i|i'm|i've|i’ve|i’m|my|me|we've been going|highly recommend)\b|[\"“”]|\b(5 stars?|"
                          r"highly recommend|best (salon|gym|studio|experience)|amazing experience)\b", re.I)
# menu, heading and link fragments ("Founder · Colorist Rachel on Instagram", "About | Classical Pilates")
_FRAGMENT = re.compile(r"[|·•»>]|\b(instagram|facebook|tiktok|click here|read more|learn more|book now)\b", re.I)
_HREF = re.compile(r"""<a\b[^>]*href=["']([^"'#]+)["']""", re.I)


def fetch(url: str, timeout: float = 15) -> tuple[str, str]:
    """(final URL, html); ("", "") when the page cannot be read."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if "html" not in (r.headers.get("Content-Type") or "html"):
                return "", ""
            raw = r.read(MAX_BYTES)
            return r.geturl(), raw.decode(r.headers.get_content_charset() or "utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return "", ""


def text_of(page: str) -> str:
    page = _DROP.sub(" ", page)
    page = re.sub(r"<(br|p|div|li|h[1-6]|tr|section|article)\b[^>]*>", "\n", page, flags=re.I)
    text = html.unescape(_TAG.sub(" ", page))
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if len(ln) > 2)


def sentences(text: str) -> list[str]:
    """Sentences of 6 to 45 words (menus, buttons and copyright lines are not facts)."""
    out = []
    for ln in text.split("\n"):
        for s in re.split(r"(?<=[.!?])\s+", ln):
            n = len(s.split())
            if 6 <= n <= 45 and not re.search(r"cookie|copyright|©|all rights|privacy|javascript", s, re.I) \
                    and not _TESTIMONIAL.search(s) and not _FRAGMENT.search(s) and re.search(r"[.!]$", s.strip()):
                out.append(s.strip())
    seen, uniq = set(), []
    for s in out:
        if s.lower() not in seen:
            seen.add(s.lower())
            uniq.append(s)
    return uniq


def read_site(website: str, max_pages: int = 3) -> list[tuple[str, str]]:
    """[(page URL, page text)] for the home page and up to two 'about' pages on the same site."""
    if not website:
        return []
    url = website if website.startswith("http") else "https://" + website
    final, page = fetch(url)
    if not page and url.startswith("https://"):
        final, page = fetch("http://" + url[8:])
    if not page:
        return []
    pages = [(final, text_of(page))]
    host = urllib.parse.urlparse(final).netloc
    links = []
    for href in _HREF.findall(page):
        link = urllib.parse.urljoin(final, href)
        if urllib.parse.urlparse(link).netloc == host and ABOUT.search(urllib.parse.urlparse(link).path) \
                and link not in links and link.rstrip("/") != final.rstrip("/"):
            links.append(link)
    for link in links[: max_pages - 1]:
        u, p = fetch(link)
        if p:
            pages.append((u, text_of(p)))
    return pages
