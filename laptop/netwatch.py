"""The laptop's connection watch (owner, 20 Dec 2026: "make sure network errors don't slow the robots down").

Every minute it checks the internet the way the robots use it and writes a line ONLY when that changes: when the
connection drops (and why) and when it comes back (and after how long). It tells apart:
  up        Ubuntu finds Gmail's and Google's servers by name and reaches Gmail
  wsl-dns   the internet works but Ubuntu's own name lookup (WSL's DNS relay) does not: the robots see
            "Temporary failure in name resolution" although Wi-Fi is fine
  no-gmail  names resolve and the internet works, but Gmail's mail server does not answer
  down      no internet at all (Wi-Fi off or dropped, or Windows asleep)

It only reads: no setting of Windows, Wi-Fi or the robots is changed, and it sends nothing anyone receives (a name
lookup and a connection that is opened and closed again, once a minute). The robots already wait for the internet
and retry by themselves; this log says how often and how long the connection really was away.

  python3 laptop/netwatch.py          run the watch (the service robots-netwatch does this)
  python3 laptop/netwatch.py once     one check, printed
  robots net                          the last changes and today's totals
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import os
import random
import socket
import struct
import sys
import time
from pathlib import Path

NAMES = ("smtp.gmail.com", "imap.gmail.com", "sheets.googleapis.com")
RESOLVERS = ("1.1.1.1", "8.8.8.8")          # asked directly, past WSL's relay, only to tell its faults apart
GMAIL = ("smtp.gmail.com", 465)
PLAIN_IP = ("1.1.1.1", 443)
EVERY_S, WHILE_DOWN_S, CONFIRM_S = 60, 15, 10
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "robots"
LOG, STATUS = STATE_DIR / "netwatch.log", STATE_DIR / "netwatch.json"
MAX_LOG = 1_000_000

WHY = {"wsl-dns": "the internet works, but Ubuntu's name lookup (WSL's DNS relay) is failing",
       "no-gmail": "Gmail's mail server does not answer (the rest of the internet does)",
       "down": "no internet (Wi-Fi off or dropped, or Windows asleep)"}


def classify(system_dns: bool, direct_dns: bool, gmail: bool, plain_ip: bool) -> str:
    if system_dns and gmail:
        return "up"
    if system_dns and plain_ip:
        return "no-gmail"
    if direct_dns or plain_ip:
        return "wsl-dns"
    return "down"


def dns_packet(name: str, ident: int) -> bytes:
    head = struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0)            # one question, recursion wanted
    qname = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0"
    return head + qname + struct.pack(">HH", 1, 1)                      # type A, class IN


def dns_answered(reply: bytes, ident: int) -> bool:
    if len(reply) < 12:
        return False
    rid, flags, _, answers = struct.unpack(">HHHH", reply[:8])
    return rid == ident and flags & 0x8000 and flags & 0x000F == 0 and answers > 0


def ask_resolver(name: str, server: str, timeout: float = 3.0) -> bool:
    ident = random.randrange(1 << 16)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(dns_packet(name, ident), (server, 53))
            return bool(dns_answered(s.recv(512), ident))
    except OSError:
        return False


_pool = concurrent.futures.ThreadPoolExecutor(max_workers=4)


def system_resolves(name: str, timeout: float = 8.0) -> bool:
    try:                                      # getaddrinfo has no timeout of its own: a stuck lookup is a failed one
        return bool(_pool.submit(socket.getaddrinfo, name, 443).result(timeout=timeout))
    except Exception:
        return False


def reaches(addr: tuple[str, int], timeout: float = 6.0) -> bool:
    try:
        with socket.create_connection(addr, timeout=timeout):
            return True
    except OSError:
        return False


def check() -> str:
    system_dns = all(system_resolves(n) for n in NAMES)
    gmail = system_dns and reaches(GMAIL)
    if system_dns and gmail:
        return "up"
    plain = reaches(PLAIN_IP)
    direct = any(ask_resolver(NAMES[0], r) for r in RESOLVERS)
    return classify(system_dns, direct, gmail, plain)


def span(seconds: float) -> str:
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


def write_line(text: str) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if LOG.exists() and LOG.stat().st_size > MAX_LOG:
        LOG.replace(LOG.with_suffix(".log.1"))
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {text}\n")


class Watch:
    """The state between checks: what the connection is, since when, and today's totals."""

    def __init__(self, now: float | None = None):
        self.state, self.since = "up", now if now is not None else time.time()
        self.day, self.drops, self.away_s = "", 0, 0.0

    def _today(self, now: float) -> None:
        day = dt.datetime.fromtimestamp(now).strftime("%Y-%m-%d")
        if day != self.day:
            self.day, self.drops, self.away_s = day, 0, 0.0

    def seen(self, state: str, now: float) -> str | None:
        """Record one confirmed check; the log line when the state changed, else None."""
        self._today(now)
        if state == self.state:
            return None
        old, lasted = self.state, now - self.since
        self.state, self.since = state, now
        if state == "up":
            self.away_s += lasted
            return f"UP again after {span(lasted)} ({old}: {WHY[old]})"
        if old == "up":
            self.drops += 1
            return f"DOWN [{state}] {WHY[state]}"
        self.away_s += lasted
        return f"CHANGED [{old} -> {state}] after {span(lasted)}: {WHY[state]}"

    def status(self, now: float) -> dict:
        away = self.away_s + (now - self.since if self.state != "up" else 0)
        return {"state": self.state, "since": int(self.since), "checked": int(now), "day": self.day,
                "drops_today": self.drops, "away_today_s": int(away)}


def save(status: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATUS.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, indent=1), encoding="utf-8")
    tmp.replace(STATUS)


def serve() -> None:
    w = Watch()
    write_line("watch started")
    while True:
        state = check()
        if state != w.state:                  # a single failed check can be a blip: look again before believing it
            time.sleep(CONFIRM_S)
            state = check()
        now = time.time()
        line = w.seen(state, now)
        if line:
            write_line(line)
        save(w.status(now))
        time.sleep(EVERY_S if w.state == "up" else WHILE_DOWN_S)


def show() -> None:
    if STATUS.exists():
        st = json.loads(STATUS.read_text(encoding="utf-8"))
        since = dt.datetime.fromtimestamp(st["since"]).strftime("%H:%M on %d %b")
        print(f"Connection now: {st['state'].upper()} since {since};"
              f" today {st['drops_today']} drop(s), away {span(st['away_today_s'])} in all")
    else:
        print("The connection watch has not run yet (robots-netwatch service).")
    if LOG.exists():
        print("Last changes:")
        for line in LOG.read_text(encoding="utf-8").splitlines()[-15:]:
            print("  " + line)


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if arg == "once":
        print(check())
    elif arg == "show":
        show()
    else:
        serve()
