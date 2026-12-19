"""Which of the Aurenflow International robots this copy is, and the cities it works (owner, 19 Dec 2026).

Three robots run the same code from three folders on the laptop, each with its own settings.txt, mailboxes, memory
(data/) and switch:

    wr   ~/robots/worldreach     Aurenflow International 1   the US Eastern time zone cities
    wr2  ~/robots/worldreach-2   Aurenflow International 2   the UK and Ireland
    wr3  ~/robots/worldreach-3   Aurenflow International 3   the rest of the US (Central, Mountain, Pacific)

The territory (TERRITORY in settings.txt, a name from config/territories.toml or a list such as "us/austin, gb")
decides two things only: the cities its lead search works, and the businesses its FIRST e-mails go to. Follow-ups
and replies always stay with the robot that wrote first, wherever the business is, so a conversation is never cut
off when a city moves to another robot. Without TERRITORY a robot works every city of its MARKETS, as before.

All three read the same country lead tabs ("Leads US", "Leads UK" ...) and the same "Do Not Contact" tab of one
Google Sheet; their own tabs (Outreach, Replies, Dashboard ...) carry the robot's suffix. Before a first e-mail each
robot also looks into the other robots' memories (read-only): a business another robot has written to, or that
opted out or bounced there, is never written to again (outreach/peers.py).
"""
from __future__ import annotations

import re
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib  # type: ignore

from . import settings as S

ROOT = S.ROOT
# robot id -> (name for the owner, suffix of its own Sheet tabs)
ROBOTS = {
    "wr": ("Aurenflow International 1", ""),
    "wr2": ("Aurenflow International 2", " (Intl 2)"),
    "wr3": ("Aurenflow International 3", " (Intl 3)"),
}
SHARED_TABS = ("dnc",)                 # the one tab every robot reads and writes as it is


def robot_id(settings: dict | None = None, root: Path | None = None) -> str:
    """ROBOT_ID in settings.txt, else the folder's name: worldreach -> wr, worldreach-2 -> wr2."""
    own = str((settings or {}).get("ROBOT_ID") or "").strip().lower()
    if own:
        return own
    m = re.fullmatch(r"worldreach-?(\d+)", (root or ROOT).name.lower())
    return f"wr{m.group(1)}" if m and m.group(1) != "1" else "wr"


def label(settings: dict | None = None, root: Path | None = None) -> str:
    own = str((settings or {}).get("ROBOT_LABEL") or "").strip()
    rid = robot_id(settings, root)
    return own or ROBOTS.get(rid, (f"Aurenflow International ({rid})", ""))[0]


def tab_suffix(settings: dict | None = None, root: Path | None = None) -> str:
    s = settings or {}
    if "TAB_SUFFIX" in s:
        return str(s["TAB_SUFFIX"])
    rid = robot_id(s, root)
    return ROBOTS.get(rid, ("", f" ({rid})"))[1]


def own_tabs(tabs: dict, suffix: str) -> dict:
    return {k: (v if k in SHARED_TABS or not suffix else f"{v}{suffix}") for k, v in tabs.items()}


# ---------------------------------------------------------------------------------------------------- territory
def load_territories(root: Path | None = None) -> dict[str, list[str]]:
    path = (root or ROOT) / "config" / "territories.toml"
    if not path.is_file():
        return {}
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return {k: [str(x).strip().lower() for x in (v.get("cities") or [])] for k, v in raw.items() if isinstance(v, dict)}


def territory(settings: dict | None = None, root: Path | None = None) -> list[str] | None:
    """The robot's cities as ["us/new-york", "gb", ...] (a bare market = all its cities); None = no limit."""
    raw = str((settings or {}).get("TERRITORY") or "").strip().lower()
    if not raw or raw in ("all", "*"):
        return None
    named = load_territories(root)
    if raw in named:
        return list(named[raw])
    parts = [p.strip() for p in re.split(r"[,\s]+", raw) if p.strip()]
    unknown = [p for p in parts if "/" not in p and len(p) != 2]
    if unknown:
        raise ValueError(f"TERRITORY: unknown territory {', '.join(unknown)} (names: {', '.join(named) or 'none'})")
    return parts


def cities_in(order: list[tuple[str, str]], terr: list[str] | None) -> list[tuple[str, str]]:
    """The cities of `order` (market, city) that belong to the territory, in the territory's own order for named
    cities (they are searched in the order the owner listed them), then whole markets in their fleet order."""
    if terr is None:
        return list(order)
    have = set(order)
    out: list[tuple[str, str]] = []
    for part in terr:
        if "/" in part:
            code, city = part.split("/", 1)
            if (code, city) in have and (code, city) not in out:
                out.append((code, city))
        else:
            out += [x for x in order if x[0] == part and x not in out]
    return out


def covers(terr: list[str] | None, market: str, city: str) -> bool:
    """Does the territory hold this business's city? (No territory, or a lead whose city is not known while the
    territory holds its whole market: yes.)"""
    if terr is None:
        return True
    market = (market or "").lower()
    if market in terr:
        return True
    return bool(city) and f"{market}/{city.lower()}" in terr
