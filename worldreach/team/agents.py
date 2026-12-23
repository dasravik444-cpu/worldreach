"""The four agents. Each returns a plain dict; any error means "no team e-mail", and today's e-mail stays.

    research(lead)       local model picks ONE sentence from the business's own website (by number, so the quote is
                         always verbatim) and states the fact in a few words; the fact must be supported by it.
    qualify(lead, pages) rules first (fit.misfit, chain words, many locations), then the local model: small and
                         owner-run? A chain, franchise or big company is dropped.
    write(lead, ...)     Gemini Flash writes ONE opening sentence around the fact; the rest of today's approved
                         e-mail (offer, question, footer) stays word for word.
    check(...)           rules (evidence, length, spam words, links, prices, promises) and the local model as a second
                         reader. Any fail -> today's e-mail.
"""
from __future__ import annotations

import re

from . import evidence as EV
from . import llm
from . import site as SITE

CHAIN_WORDS = re.compile(r"\b(franchise|franchising|locations nationwide|\d{2,} locations|our locations|"
                         r"find a location|nationwide|corporate office|headquarters|inc\. 500|publicly traded)\b", re.I)
MONEY = re.compile(r"(\$|£|€|\bfree\b|\bguarantee|\bdiscount|\b\d+% off)", re.I)
ADDRESS_LIKE = re.compile(r"(#\s?\d+|\b\d{5}(-\d{4})?\b|\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b|"
                          r"\b\d{3}\s?\d{3}\b|\b\d+\s+\w+\s+(st|street|ave|avenue|blvd|boulevard|rd|road|dr|drive|"
                          r"ln|lane|way|suite|ste)\b)", re.I)
PROMISE = re.compile(r"\b(guarantee[sd]?|double|triple|10x|skyrocket|boost your|best in)\b", re.I)


def research(lead) -> dict:
    pages = SITE.read_site(lead.website)
    out = {"pages": [u for u, _ in pages], "fact": "", "quote": "", "url": "", "why": ""}
    if not pages:
        out["why"] = "website could not be read"
        return out | {"_pages": []}
    numbered, where = [], []
    for url, text in pages:
        for s in SITE.sentences(text):
            numbered.append(s)
            where.append(url)
            if len(numbered) >= 80:
                break
    if not numbered:
        out["why"] = "no full sentences on the website"
        return out | {"_pages": pages}
    listing = "\n".join(f"{i}. {s}" for i, s in enumerate(numbered, 1))
    system = ("You read a small business's website for a short, friendly sales e-mail. Pick the ONE sentence that "
              "states the most specific, checkable fact about THIS business, written BY the business about itself (never a customer review), that its owner is proud of (how long it "
              "has been open, who founded or runs it, a speciality, what customers can do there, an award). Ignore "
              "generic slogans, opening hours, addresses and anything about other companies. Then restate that fact in "
              "at most 12 words, using only words that are in the sentence. Answer JSON: "
              '{"sentence": <number or 0 if none is specific>, "fact": "<at most 12 words>"}')
    try:
        ans = llm.local(system, f"Business: {lead.business} ({lead.category_label})\n\nSentences:\n{listing}")
        n = int(ans.get("sentence") or 0)
        fact = str(ans.get("fact") or "").strip()
    except (llm.ModelError, ValueError, TypeError) as exc:
        out["why"] = f"researcher failed: {exc}"
        return out | {"_pages": pages}
    if not 1 <= n <= len(numbered) or not fact:
        out["why"] = "no specific fact on the website"
        return out | {"_pages": pages}
    quote, url = numbered[n - 1], where[n - 1]
    ignore = EV.words(lead.business)
    if not EV.supported(fact, quote, ignore):
        out.update(quote=quote, url=url, why=f'fact not supported by the sentence ("{fact}": '
                                              f'{", ".join(EV.missing(fact, quote, ignore))} not in it)')
        return out | {"_pages": pages}
    out.update(fact=fact, quote=quote, url=url)
    return out | {"_pages": pages}


def qualify(lead, pages, misfit: str = "") -> dict:
    if misfit:
        return {"keep": False, "why": f"rules: {misfit}"}
    text = "\n".join(t for _, t in pages)[:4000]
    m = CHAIN_WORDS.search(text)
    if m:
        return {"keep": False, "why": f'rules: the website says "{m.group(0)}"'}
    if not text:
        return {"keep": True, "why": "no website text to judge; kept by today's rules"}
    system = ("You decide whether a business is a small, independent, owner-run local business (one or a few "
              "locations, the owner likely reads the e-mail) or a chain, franchise, national brand or large company. "
              'Answer JSON: {"small_owner_run": true|false, "reason": "<at most 15 words>"}')
    try:
        ans = llm.local(system, f"Name: {lead.business}\nKind: {lead.category_label}\nWebsite text:\n{text}")
    except llm.ModelError as exc:
        return {"keep": True, "why": f"qualifier failed ({exc}); kept by today's rules"}
    keep = bool(ans.get("small_owner_run", True))
    return {"keep": keep, "why": str(ans.get("reason") or "")[:140]}


def write(lead, fact: dict, today_intro: str) -> dict:
    prompt = (
        "You write the opening sentence of a short cold e-mail from a small marketing agency to a local business.\n"
        f"Business: {lead.business} ({lead.category_label}).\n"
        f'A fact from their own website: "{fact["fact"]}" (their sentence: "{fact["quote"]}").\n'
        f'Today the e-mail opens with: "{today_intro}"\n'
        "Write ONE replacement opening sentence (12 to 28 words) that mentions that fact in plain words, warmly and "
        "without flattery, as the sender (\"I noticed ...\", \"Your website says ...\"), never as a customer. Speak to them as 'you' and 'your' (the e-mail already greets them by name); it must read well in front of the e-mail's next sentence. Use only the words and facts of their sentence: no numbers, names or claims that are not in it, no "
        "superlatives, no questions, no exclamation marks, no links, no prices. Do not mention our offer. "
        'Answer JSON: {"opening": "<the sentence>"}')
    note = ""
    try:
        if llm.writer_backend() == "local":
            raise llm.ModelError("TEAM_WRITER=local")
        ans = llm.gemini(prompt)
        by = llm.writer_model()
    except llm.ModelError as exc:
        # Gemini not reachable (no key, no billing, offline): the laptop's model writes instead, and the preview says so
        try:
            ans = llm.local("You write one sentence for a sales e-mail. Answer only JSON.", prompt)
            by, note = llm.local_model(), f"writer: {llm.local_model()} stood in ({exc})"
        except llm.ModelError as exc2:
            return {"opening": "", "why": f"writer failed: {exc}; {exc2}", "by": ""}
    return {"opening": re.sub(r"\s+", " ", str(ans.get("opening") or "")).strip(), "why": note, "by": by}


def check(lead, fact: dict, opening: str, body: str, footer: str, lint_fn) -> dict:
    problems = []
    if not opening:
        problems.append("no opening written")
    else:
        n = len(opening.split())
        if not 8 <= n <= 32:
            problems.append(f"opening is {n} words")
        if "?" in opening or "!" in opening or "http" in opening.lower() or "www." in opening.lower():
            problems.append("question, exclamation or link in the opening")
        if MONEY.search(opening) or PROMISE.search(opening):
            problems.append("price, offer or promise words in the opening")
        claim = re.sub(re.escape(lead.business), " ", opening, flags=re.I)
        frame = EV.words(lead.business) + EV.words(lead.category_label) + [
            "came", "across", "found", "impressed", "glad", "great", "love", "loved", "nice", "enjoyed", "learn",
            "learned", "know", "knowing", "proud", "pride", "pleasure", "lovely", "really", "how", "clearly", "clear"]
        frame += ["website", "mention", "mentions", "noticed", "notice", "see", "saw", "read", "say", "says", "list",
                  "lists", "share", "shares", "describe", "describes", "page", "about", "state", "states", "highlight",
                  "highlights", "feature", "features", "note", "notes"]
        extra = [w for w in EV.missing(claim, fact["quote"] + " " + fact["fact"], frame) if not w.isalpha() or len(w) > 3]
        nums = [w for w in EV.words(opening) if w.isdigit() and w not in EV.words(fact["quote"])]
        if nums:
            problems.append(f"number not in their sentence: {', '.join(nums)}")
        if extra:                       # every content word must come from their own sentence (21 Dec review)
            problems.append(f"words not backed by their sentence: {', '.join(extra[:6])}")
        if re.match(r"\W*(i've|i’ve|i have been|i'm a|my )", opening, re.I):
            problems.append("written as a customer, not as us")
        # their own "we" copied into our sentence reads as if we said it (23 Dec live: "Your website says we understand
        # insurance agencies ..."); and a street address or postcode is no fact to open with ("6102 Samuell Blvd #104")
        if re.search(r"\b(we|we're|we’re|we've|we’ve|our|ours|us)\b", opening, re.I):
            problems.append("their 'we' or 'our' copied into our sentence")
        if ADDRESS_LIKE.search(opening) or any(not 1800 <= int(n) <= 2099 for n in re.findall(r"\b\d{4,}\b", opening)):
            problems.append("a street address, postcode or long number in the opening")
    words_main = len(EV.words(body.replace(footer, "")))
    if words_main > 95:
        problems.append(f"e-mail is {words_main} words without the footer")
    problems += [f"lint: {w}" for w in lint_fn(body)]
    if not problems:
        system = ("You are a strict fact checker. Does the OPENING claim anything about the business that the SOURCE "
                  "does not say? Friendly framing ('I came across', 'I was glad to see') is fine. Answer JSON: "
                  '{"unsupported_claim": true|false, "what": "<at most 12 words>"}')
        try:
            ans = llm.local(system, f'SOURCE: "{fact["quote"]}"\nOPENING: "{opening}"')
            if ans.get("unsupported_claim"):
                problems.append(f"second reader: {str(ans.get('what') or 'unsupported claim')[:100]}")
        except llm.ModelError as exc:
            problems.append(f"second reader unavailable ({exc})")
    return {"ok": not problems, "problems": problems}
