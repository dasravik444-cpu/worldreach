"""Skip chains, franchises and larger firms before a FIRST e-mail (owner, 22 Dec 2026: "On WorldReach (wr) only, put
the qualifier live, so it skips chains, franchises and larger firms before a first e-mail"). It only ever LEAVES A
BUSINESS OUT: it never writes or changes an e-mail, and follow-ups are not touched.

How it decides, for a business the name rules (fit.misfit) did not already leave out:
  1. Its own website (the home page, a "locations" page if it links one, up to two about/team pages):
     - a franchise ("franchise", "franchising", "franchisee") -> skip;
     - three or more locations, studios, salons, offices ... ("3 locations", links to /locations/a, /locations/b,
       /locations/c, three street addresses on its locations page) -> skip;
     - "nationwide", "locations near you", two locations: NOT a reason on their own (a single shop that ships
       nationwide is still one small business); they are handed to the model as hints.
  2. The laptop's model (Ollama, localai.py) reads the website text and lists the business's OWN locations (not the
     areas it serves), and how many staff the website states or lists; the code
     skips it at 4 or more own locations by the model's count (3 by the rules above) or 25 or more staff. Long history, projects, awards, money won
     or serving customers nationwide are never a reason.
  3. Nothing can be judged (no website, website down, the model off or slow): the business is KEPT, as before.

Each answer is kept in the robot's memory (table `qualified`), so a business is read once. Switched on per robot by
settings.txt QUALIFIER=yes (only WorldReach / wr); off everywhere else, where nothing changes.
Standard library only.
"""
from __future__ import annotations

import html
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import localai

UA = "Mozilla/5.0 (compatible; site-reader; one visit per page)"
MAX_BYTES = 600_000
FETCH_TIMEOUT = 8.0
MAX_NEW_PER_RUN = 25           # new judgments per run of the job (each reads a few pages; the rest wait for next run)
TIME_BUDGET = 240.0            # seconds per run spent judging; then the rest wait for the next run
MIN_LOCATIONS = 3
MIN_AI_PLACES = 4              # the model's own count: one more, as a one-person firm may list a few small offices
NOT_A_PLACE = re.compile(r"\b(county|counties|area|region|state|states|island|usa|united states|america|nationwide|"
                         r"worldwide|online|virtual|remote)\b", re.I)
AI_TIMEOUT = 75.0              # seconds for one answer from the laptop's model
MIN_STAFF = 25                 # people the website itself states or lists ("a team of 40", 30 attorneys listed)

SCHEMA = {"type": "object", "properties": {
    "own_locations": {"type": "array", "items": {"type": "string"}},
    "franchise": {"type": "boolean"},
    "staff_on_website": {"type": "integer"},
    "reason": {"type": "string"}}, "required": ["own_locations", "franchise", "staff_on_website", "reason"]}

_DROP = re.compile(r"<(script|style|noscript|svg|form)\b.*?</\1>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_HREF = re.compile(r"""<a\b[^>]*href=["']([^"'#]+)["']""", re.I)
ABOUT = re.compile(r"about|story|who-we-are|our-team|team|attorneys|lawyers|staff|people", re.I)
LOC_INDEX = re.compile(r"/(our-)?(locations?|studios|salons|clinics|offices|branches|stores|shops|gyms)/?$", re.I)
LOC_PAGE = re.compile(r"/(our-)?(locations?|studios|salons|clinics|offices|branches|stores|shops|gyms)/([a-z0-9][\w-]*)/?$",
                      re.I)
# a franchise business says so: "Own a Franchise", "franchise opportunities", "franchisee", "independently owned and
# operated franchise". Not: "professional sports franchises" (a law firm's clients), franchise law.
FRANCHISE = re.compile(r"\b(own|owning|open|start|become|buy)[ \t]+(a|an|your)[ \t]+([\w-]+[ \t]+)?franchise\b|"
                       r"\bfranchise[ \t]+(opportunit\w*|info\w*|inquir\w*|owners?|partners?|locations?|system|network|"
                       r"program|development|available)\b|\bfranchis(ing|ee|ees|or|ors)\b|\bfranchises available\b|"
                       r"\bowned and operated franchise\b|\bpart of the [\w&' -]{2,40} franchise\b", re.I)
FRANCHISE_LAW = re.compile(r"\bfranchise[ \t]+(law|lawyers?|attorneys?|litigation|disputes?|agreements?|counsel)\b", re.I)
# a customer's review ("I've trained at 5+ martial arts gyms") is not the business describing itself
TESTIMONIAL = re.compile(r"^\W*(i|i'm|i've|i’ve|i’m|my|me|we've been|we have been)\b|\b(i've|i’ve|i have) "
                         r"(trained|been|tried|visited)\b", re.I)
_NUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "twelve": 12, "dozens of": 24, "hundreds of": 100}
COUNTED = re.compile(r"(?<![\d,.#-])\b([2-9]|[1-9]\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|twelve|dozens of|hundreds of)\+?[ \t]+"
                     r"(?:[a-z-]+[ \t]+){0,2}(locations|studios|salons|clinics|offices|branches|stores|shops|gyms|"
                     r"restaurants|spas|centers|centres|cities)\b", re.I)
HINTS = re.compile(r"\b(nationwide|locations near you|find a (location|studio|store|salon|clinic|gym)( near you)?|"
                   r"select your (location|studio)|all locations|our locations|corporate (office|headquarters)|"
                   r"headquarters|publicly traded|inc\. 500|fortune 500)\b", re.I)
# a street address ending in a US state and ZIP, or a UK / Irish postcode
ADDRESS = re.compile(r"\b[A-Z]{2},?\s+\d{5}(?:-\d{4})?\b|\b[A-Z]{1,2}\d[A-Z\d]?\s+\d[A-Z]{2}\b|\b[AC-FHKNPRTV-Y]\d{2}\s?"
                     r"[AC-FHKNPRTV-Y0-9]{4}\b")
# "the only location", "our one location", "single location": the website says it is one place
SINGLE = re.compile(r"\b(the only location|our only location|one location|single location|only one location)\b", re.I)

SYSTEM = (
    "You read a business's website and report facts about its size. Use only the website text.\n"
    "own_locations: every separate place where THIS business has its own studio, shop, salon, clinic, office or "
    "branch, as the website lists them (a city, neighbourhood or street address each; pop-ups and seasonal studios "
    "count). NOT the areas it serves, delivers to, ships to or travels to. One place if the website shows one.\n"
    "franchise: true only if the website says it is a franchise, a franchisee, or sells franchises.\n"
    "staff_on_website: how many employees, lawyers, staff or team members the website itself states or lists by name "
    "(e.g. \"a team of 40\" is 40); 0 when it does not say. Years in business, projects, clients, reviews or money "
    "won are NOT staff.\n"
    'Answer JSON: {"own_locations": ["..."], "franchise": true|false, "staff_on_website": <number>, '
    '"reason": "<at most 15 words, from the website>"}')


def _fetch(url: str) -> tuple[str, str]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as r:
            if "html" not in (r.headers.get("Content-Type") or "html"):
                return "", ""
            raw = r.read(MAX_BYTES)
            return r.geturl(), raw.decode(r.headers.get_content_charset() or "utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return "", ""


def text_of(page: str) -> str:
    page = _DROP.sub(" ", page)
    page = re.sub(r"<(br|p|div|li|h[1-6]|tr|section|article|address)\b[^>]*>", "\n", page, flags=re.I)
    text = html.unescape(_TAG.sub(" ", page))
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if len(ln) > 2)


def _links(base: str, page: str) -> list[str]:
    host = urllib.parse.urlparse(base).netloc.lower().removeprefix("www.")
    out: list[str] = []
    for href in _HREF.findall(page):
        link = urllib.parse.urljoin(base, html.unescape(href.strip()))
        u = urllib.parse.urlparse(link)
        if u.scheme in ("http", "https") and u.netloc.lower().removeprefix("www.") == host:
            link = u._replace(query="", fragment="").geturl()
            if link not in out:
                out.append(link)
    return out


def read(website: str) -> dict:
    """What the website shows: {"pages": [(url, text)], "location_pages": n, "addresses": n}; empty pages when it
    cannot be read."""
    found = {"pages": [], "location_pages": 0, "addresses": 0}
    if not website:
        return found
    url = website if website.startswith("http") else "https://" + website
    final, page = _fetch(url)
    if not page and url.startswith("https://"):
        final, page = _fetch("http://" + url[8:])
    if not page:
        return found
    found["pages"].append((final, text_of(page)))
    links = _links(final, page)
    slugs = {LOC_PAGE.search(urllib.parse.urlparse(lk).path).group(3).lower() for lk in links
             if LOC_PAGE.search(urllib.parse.urlparse(lk).path)}
    index = next((lk for lk in links if LOC_INDEX.search(urllib.parse.urlparse(lk).path)), "")
    if index and index.rstrip("/") != final.rstrip("/"):
        u2, p2 = _fetch(index)
        if p2:
            t2 = text_of(p2)
            found["pages"].append((u2, t2))
            slugs |= {LOC_PAGE.search(urllib.parse.urlparse(lk).path).group(3).lower() for lk in _links(u2, p2)
                      if LOC_PAGE.search(urllib.parse.urlparse(lk).path)}
            found["addresses"] = len({re.sub(r"[\s,]+", " ", m.group(0).upper()) for m in ADDRESS.finditer(t2)})
    found["location_pages"] = len(slugs)
    for lk in [lk for lk in links if ABOUT.search(urllib.parse.urlparse(lk).path)][:2]:
        u3, p3 = _fetch(lk)
        if p3:
            found["pages"].append((u3, text_of(p3)))
    return found


def _counted(text: str, cities: bool = False) -> int:
    """The largest "N locations" the text states (or "N cities" with cities=True: a hint only, as a business with one
    shop may serve several cities)."""
    best = 0
    for m in COUNTED.finditer(text):
        if (m.group(2).lower() == "cities") != cities:
            continue
        line = text[text.rfind("\n", 0, m.start()) + 1: (text.find("\n", m.end()) + 1 or len(text) + 1) - 1]
        if TESTIMONIAL.search(line):
            continue
        n = m.group(1).lower()
        best = max(best, int(n) if n.isdigit() else _NUM.get(n, 0))
    return best


def rules(found: dict) -> tuple[str, list[str]]:
    """(why it is skipped, or "") and the hints for the model."""
    text = "\n".join(t for _, t in found["pages"])
    hints: list[str] = []
    if (m := FRANCHISE.search(text)) and not FRANCHISE_LAW.search(text):
        return f'franchise (its website says "{m.group(0)}")', hints
    n = _counted(text)
    if n >= MIN_LOCATIONS and not SINGLE.search(text):
        return f"{n} or more locations (its website)", hints
    many = max(found["location_pages"], found["addresses"])
    if many >= MIN_LOCATIONS:
        return f"{many} locations listed on its website", hints
    if n == 2 or many == 2:
        hints.append("the website lists two locations")
    if (c := _counted(text, cities=True)) >= 2:
        hints.append(f"the website names {c} cities")
    hints += sorted({m.group(0).lower() for m in HINTS.finditer(text)})
    return "", hints


class Qualifier:
    def __init__(self, store, *, read_fn=None, ask_fn=None, now_fn=time.time, clock=time.monotonic):
        self.store = store
        self.read = read_fn or (lambda website: read(website))
        self.now, self.clock = now_fn, clock
        self.ask = ask_fn or (lambda system, user: localai.ask_json_unbudgeted(
            system, user, SCHEMA, temperature=0, timeout=AI_TIMEOUT, slow_ok=True))
        self.new = 0
        self.started = None
        self.stats = {"judged": 0, "skipped": 0, "kept": 0, "unjudged": 0}
        store.conn.execute("CREATE TABLE IF NOT EXISTS qualified (lead_key TEXT PRIMARY KEY, keep INTEGER NOT NULL, "
                           "why TEXT, by TEXT, at REAL NOT NULL)")

    def cached(self, lead) -> tuple[bool, str] | None:
        r = self.store.conn.execute("SELECT keep, why FROM qualified WHERE lead_key=?", (lead.key,)).fetchone()
        return (bool(r[0]), r[1] or "") if r else None

    def can_judge(self) -> bool:
        if self.started is None:
            self.started = self.clock()
        return self.new < MAX_NEW_PER_RUN and self.clock() - self.started < TIME_BUDGET

    def judge(self, lead) -> tuple[bool, str] | None:
        """(keep, why), or None when it cannot be judged in this run (budget spent): the caller waits for the next
        run. Fails open: when nothing can be judged the business is kept."""
        if (hit := self.cached(lead)) is not None:
            return hit
        if not self.can_judge():
            self.stats["unjudged"] += 1
            return None
        self.new += 1
        found = self.read(lead.website)
        if not found["pages"]:
            return True, "website could not be read; kept"         # not remembered: tried again another day
        why, hints = rules(found)
        if why:
            return self._remember(lead, False, why, "rules")
        # the locations page first (if any), then the home page and the about pages, within the model's reading room
        pages = sorted(found["pages"], key=lambda p: 0 if LOC_INDEX.search(urllib.parse.urlparse(p[0]).path) else 1)
        text = "\n".join(t[:3000] for _, t in pages)[:7000]
        if len(text) < 200:
            return True, "too little website text to judge; kept"     # not remembered
        prompt = (f"Business: {lead.business}\nKind: {lead.category_label or lead.category_key}\n"
                  + (f"Signs on the website (not proof on their own): {'; '.join(hints)}\n" if hints else "")
                  + f"Website text:\n{text}")
        ans = self.ask(SYSTEM, prompt)
        if not isinstance(ans, dict) or not isinstance(ans.get("own_locations"), list):
            return True, "the laptop's AI did not answer; kept"     # not remembered
        places = {re.sub(r"\W+", " ", str(p)).strip().lower() for p in ans["own_locations"]
                  if str(p).strip() and not NOT_A_PLACE.search(str(p))}      # areas served are not its own places
        reason = re.sub(r"\s+", " ", str(ans.get("reason") or "")).strip()[:140]
        if len(places) >= MIN_AI_PLACES:
            return self._remember(lead, False, f"{len(places)} locations: " + ", ".join(sorted(places))[:120], "ai")
        try:
            staff = int(ans.get("staff_on_website") or 0)
        except (TypeError, ValueError):
            staff = 0
        if staff >= MIN_STAFF:
            return self._remember(lead, False, f"larger firm: {staff} staff on its website ({reason})"[:140], "ai")
        return self._remember(lead, True, reason or "small, owner-run", "ai")

    def _remember(self, lead, keep: bool, why: str, by: str) -> tuple[bool, str]:
        self.store.conn.execute("INSERT OR REPLACE INTO qualified(lead_key, keep, why, by, at) VALUES(?,?,?,?,?)",
                                (lead.key, int(keep), why, by, self.now()))
        self.stats["judged"] += 1
        self.stats["kept" if keep else "skipped"] += 1
        return keep, why
