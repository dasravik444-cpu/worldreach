"""Never a claim without its evidence: does a written fact say only what the quoted sentence says?

The check is plain word overlap: every key word of the claim (not a small frame word like "you", "the", "website")
must appear in the quote, and every number exactly. A fact that adds anything ("for nearly 40 years" from "since
1987", "the best in town" from "a friendly team") fails.
"""
from __future__ import annotations

import re

# Words that carry no fact: grammar, and the frame of our own opening line ("I was on the X website and saw that you").
FRAME = {
    "i", "me", "my", "we", "us", "our", "you", "your", "you're", "youre", "you've", "youve", "yours", "they", "their",
    "them", "it", "its", "it's", "he", "she", "his", "her", "a", "an", "the", "and", "or", "but", "of", "in", "on",
    "at", "for", "to", "by", "with", "from", "as", "so", "that", "this", "these", "those", "there", "here", "which",
    "who", "what", "when", "where", "is", "are", "was", "were", "be", "been", "being", "am", "has", "have", "had",
    "do", "does", "did", "can", "will", "would", "also", "still", "all", "just", "very", "s", "re", "ve", "d", "ll",
    # the opening line's own frame
    "website", "site", "page", "web", "saw", "see", "seen", "noticed", "notice", "read", "reading", "looked",
    "looking", "came", "across", "line", "lines", "says", "said", "mention", "mentions", "mentioned", "liked",
}
NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                "eight": "8", "nine": "9", "ten": "10", "twelve": "12", "twenty": "20", "fifty": "50",
                "hundred": "100"}
_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def words(text: str) -> list[str]:
    t = (text or "").lower().replace("\u2019", "'").replace("\u2018", "'").replace("&", " and ")
    return [NUMBER_WORDS.get(w, w) for w in _WORD.findall(t)]


def stem(w: str) -> str:
    """A rough stem, enough to match "bookings" with "booking" and "families" with "family"."""
    w = w.split("'")[0]
    if w.isdigit() or len(w) <= 3:
        return w
    for suf, rep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", ""), ("ly", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: len(w) - len(suf)] + rep
    return w


def key_words(text: str, ignore=()) -> set[str]:
    skip = {stem(w) for w in FRAME} | {stem(w) for w in ignore}
    return {stem(w) for w in words(text) if w not in FRAME and stem(w) not in skip}


def missing(claim: str, quote: str, ignore=()) -> list[str]:
    """The claim's key words that the quote does not contain (empty = supported)."""
    have = {stem(w) for w in words(quote)}
    return sorted(w for w in key_words(claim, ignore) if w not in have)


def supported(claim: str, quote: str, ignore=()) -> bool:
    """True when the claim says something (at least one key word) and all of it is in the quote."""
    return bool(quote.strip()) and bool(key_words(claim, ignore)) and not missing(claim, quote, ignore)


def norm_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()


def quoted_in(quote: str, page_text: str) -> bool:
    """Is the quote really on the page (spacing and case aside)?"""
    q = norm_space(quote).lower()
    return bool(q) and q in norm_space(page_text).lower()
