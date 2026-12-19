"""The other robots' memories, read before every first e-mail (owner, 19 Dec 2026: no business gets two pitches).

The three Aurenflow International robots (~/robots/worldreach, worldreach-2, worldreach-3) and the clinic robots
that came before them (~/robots/clinicgrowth, clinicgrowth-intl) keep the same tables. A first e-mail is never
sent to an address, a business (its lead key) or a company domain another robot has already written to, nor to
anything another robot has on its Do Not Contact list (an opt-out, a bounce). The memories are opened read-only:
nothing here ever changes another robot.

PEERS in settings.txt lists the folders to read (comma-separated); empty = every sibling folder named worldreach* or
clinicgrowth* next to this one. PEERS=none switches the check off.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .. import settings as S

PATTERNS = ("worldreach*", "clinicgrowth*")
MEMORY = "data/outreach.sqlite"


@dataclass
class Peers:
    emails: set[str] = field(default_factory=set)
    lead_keys: set[str] = field(default_factory=set)
    domains: set[str] = field(default_factory=set)
    suppressed: set[str] = field(default_factory=set)
    read: list[str] = field(default_factory=list)          # the memories read (for  wr status )
    problems: list[str] = field(default_factory=list)


def folders(settings: dict | None = None, root: Path | None = None) -> list[Path]:
    root = (root or S.ROOT).resolve()
    raw = str((settings or {}).get("PEERS") or "").strip()
    if raw.lower() in ("none", "no", "off"):
        return []
    if raw:
        found = [Path(p.strip()).expanduser() for p in raw.split(",") if p.strip()]
    else:
        found = sorted({p for pat in PATTERNS for p in root.parent.glob(pat) if p.is_dir()})
    return [p for p in found if p.resolve() != root and (p / MEMORY).is_file()]


def load(settings: dict | None = None, root: Path | None = None) -> Peers:
    out = Peers()
    for folder in folders(settings, root):
        db = folder / MEMORY
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=20)
            try:
                for email, key, dom in con.execute("SELECT email, lead_key, domain FROM threads"):
                    if email:
                        out.emails.add(str(email).lower())
                    if key:
                        out.lead_keys.add(str(key))
                    if dom:
                        out.domains.add(str(dom).lower())
                out.suppressed |= {str(v).lower() for (v,) in con.execute("SELECT value FROM suppression") if v}
            finally:
                con.close()
            out.read.append(folder.name)
        except sqlite3.Error as exc:
            out.problems.append(f"{folder.name}: {exc}")
    return out
