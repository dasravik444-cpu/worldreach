"""Is this business a fit for a first e-mail? (Relaunch, 11 Dec 2026.)

Wrong ones that went out: a sports-shop chain written to as a gym, the UK's biggest salon supplier as a salon. So a
first e-mail now skips chains and big brands, franchises, suppliers and wholesalers, tourist attractions, shops filed
under a service category, and helpdesk inboxes (customerservice@, support@, online@, catering@, events@, marketing@
...). Businesses with a named owner or manager are written to first (engine._pick).
"""
from __future__ import annotations

import re

# Inboxes read by a helpdesk, a department or nobody: never the owner.
HELPDESK = re.compile(
    r"^(customer[._-]?(services?|care|support|relations|experience)|cs|support|help(desk)?|online|catering|events?|"
    r"marketing|press|media|pr|careers|jobs|recruitment|hr|accounts?|billing|invoices?|orders?|returns|ecommerce|"
    r"webshop|wholesale|trade|webmaster|privacy|legal|compliance)"
    r"([._-]?[a-z]{2})?@", re.I)
SUPPLIER = re.compile(
    r"\b(wholesale|wholesalers?|supplies|suppliers?|distribution|distributors?|cash\s*(?:&|and)\s*carry|"
    r"trade\s+(?:counter|centre|center)|manufactur\w*|salon\s+services|beauty\s+supply)\b", re.I)
# Words that small businesses also use ("Pizza Palace", "The Warehouse Gym", "Fight Arena") are left out on purpose.
ATTRACTION = re.compile(
    r"\b(museum|zoo|aquarium|cathedral|national\s+trust|english\s+heritage|heritage\s+(?:centre|center|site)|"
    r"visitor\s+(?:centre|center)|theme\s+park|safari\s+park|sightseeing|tourist\s+(?:information|attraction)|"
    r"botanic(?:al)?\s+gardens?)\b", re.I)
BIG = re.compile(r"\b(plc|holdings|corporation|franchis\w*|head\s+office|headquarters|nationwide)\b", re.I)
# A shop filed under a service category: "... Sports Store" as a gym, "... Hair Supplies" as a salon.
SHOP = re.compile(r"\b(shop|store|stores|outlet|superstore|megastore|retail|retailer)\b", re.I)
SERVICE_GROUPS = ("fitness", "martial", "salon")
# ... unless the name itself says it is the service ("Joe's Barber Shop", "Nail Studio & Shop").
SERVICE_WORDS = re.compile(r"\b(barber\w*|salon|spa|gym|studio|fitness|yoga|pilates|dojo|academy|karate|boxing|"
                           r"martial|hair|nails?|beauty|tattoo|lash\w*|brows?|massage|crossfit|training)\b", re.I)


def helpdesk(address: str) -> bool:
    return bool(HELPDESK.match((address or "").strip()))


def _chain_hit(name: str, chains) -> str:
    low = f" {name.lower()} "
    for c in chains or ():
        c = str(c).strip().lower()
        if c and re.search(r"(?<![a-z0-9])" + re.escape(c) + r"(?![a-z0-9])", low):
            return c
    return ""


def misfit(lead, chains=()) -> str:
    """Why this business is not written to, or "" when it is a fit."""
    from .templates import category_group

    name = " ".join((lead.business or "").split())
    if not name:
        return ""
    if c := _chain_hit(name, chains):
        return f"chain or big brand ({c})"
    if BIG.search(name):
        return "big company or franchise"
    if SUPPLIER.search(name):
        return "supplier or wholesaler"
    if ATTRACTION.search(name):
        return "tourist attraction"
    if category_group(lead.category_key) in SERVICE_GROUPS and SHOP.search(name) and not SERVICE_WORDS.search(name):
        return f"a shop, not a {lead.category_label or lead.category_key}"
    addresses = list(lead.emails) + list(lead.unverified_emails)
    if addresses and all(helpdesk(a) for a in addresses):
        return "only a helpdesk inbox"
    return ""
