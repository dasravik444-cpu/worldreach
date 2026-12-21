"""The preview for the owner: the next N businesses the robot would write to, today's e-mail beside the team's.

    python -m worldreach.team.preview --robot ~/robots/worldreach --data ~/robots-build/team-copy/wr/data \
        --n 20 --out ~/robots-build/team-copy/wr/team-preview.html

Read-only towards the live robot: its settings.txt and Google key are read, its leads are read from the Sheet (no
write), the other robots' memories are opened read-only. The memory used and changed is the COPY in --data. Nothing
is sent: no mailbox is opened.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
import time
from pathlib import Path


def pick_next(robot: Path, n: int):
    """(engine, items): the next n first e-mails the robot would send, as its own engine picks them."""
    from .. import instance as I
    from .. import settings as S
    from ..mail.verify import Verifier
    from ..outreach import config as C
    from ..outreach import peers as P
    from ..outreach.engine import Engine
    from ..outreach.leads import read_leads
    from ..outreach.store import Store
    from leadgen.sheets import SheetsClient

    settings = S.load(robot / "settings.txt")
    keys = sorted((robot / "secrets").glob("*.json"))
    if keys and not os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE"):
        os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"] = str(keys[0])
    S.export(settings)
    o = C.load(settings=settings)
    try:
        o["territory"] = I.territory(settings)
    except Exception:  # noqa: BLE001 - an older code without territories
        pass
    markets = C.load_markets(o["markets"])
    client = SheetsClient(settings["WR_SHEET_ID"])
    leads = []
    for m in markets:
        leads.extend(read_leads(client, m))
    store = Store(str(S.data_dir() / "outreach.sqlite"))
    boxes = S.mailboxes(settings)
    eng = Engine(o, store, boxes, markets, leads=leads, live=False, max_emails=n,
                 peers=P.load(settings, root=robot), verifier=Verifier())
    eng.by_key = {ld.key: ld for ld in eng.leads}
    per = max(1, -(-n // max(1, len(boxes))))
    items = eng._pick({b.key: per for b in boxes}, new_only=True)[:n]
    return eng, items


def run(robot: Path, n: int) -> tuple[list[dict], dict]:
    from ..mail import body_text
    from ..mail.lint import lint
    from ..outreach import fit as F
    from ..outreach import templates as T
    from . import agents as A
    from . import llm

    t0 = time.time()
    eng, items = pick_next(robot, n)
    rows = []
    for it in items:
        lead = it.lead
        msg = eng._compose(it)
        today_subject, today_body = msg["Subject"], body_text(msg)
        ctx = T.context(lead, eng.o)
        footer, intro = ctx["footer"], ctx["intro"]
        row = {"business": lead.business, "kind": lead.category_label, "city": lead.lead_id, "to": it.email,
               "website": lead.website, "subject": today_subject, "today": today_body, "team": "", "used": "today",
               "fact": {}, "qualify": {}, "check": {}, "notes": []}
        market = eng.markets.get(lead.market)
        fact = A.research(lead)
        pages = fact.pop("_pages", [])
        row["fact"] = fact
        row["qualify"] = q = A.qualify(lead, pages, F.misfit(lead, market.chains if market else ()) or "")
        if not q["keep"]:
            row["used"] = "dropped"
            row["notes"].append("qualifier: not a small owner-run business - no e-mail")
        elif not fact.get("fact"):
            row["notes"].append(f"researcher: {fact.get('why')} - today's e-mail")
        else:
            w = A.write(lead, fact, intro)
            if w.get("why"):
                row["notes"].append(w["why"])
            team_body = today_body.replace(intro, w["opening"], 1) if w["opening"] and intro in today_body else ""
            if w["opening"] and not team_body:
                row["notes"].append("today's opening line not found in the e-mail - kept today's")
            row["opening"], row["writer"] = w["opening"], w.get("by", "")
            c = A.check(lead, fact, w["opening"], team_body or today_body, footer,
                        lambda b: lint(today_subject, b, footer=footer))
            row["check"] = c
            if c["ok"] and team_body:
                row["team"], row["used"] = team_body, "team"
            else:
                row["notes"].append("checker: " + "; ".join(c["problems"]) + " - today's e-mail")
        rows.append(row)
        print(f"  {lead.business[:40]:<41} {row['used']:<8} {'; '.join(row['notes'])[:90]}", flush=True)
    usage = dict(llm.USAGE, seconds=round(time.time() - t0), local_model=llm.local_model(),
                 writer_model=llm.writer_model(), robot=str(robot), n=len(rows))
    return rows, usage


def _esc(s) -> str:
    return html.escape(str(s or ""))


def to_html(rows: list[dict], usage: dict) -> str:
    used = {k: sum(1 for r in rows if r["used"] == k) for k in ("team", "today", "dropped")}
    cost = usage["gemini_in_tokens"] / 1e6 * 0.5 + usage["gemini_out_tokens"] / 1e6 * 3.0
    cards = []
    for i, r in enumerate(rows, 1):
        f = r["fact"] or {}
        fact = (f'<p class="fact"><b>Fact:</b> {_esc(f.get("fact"))}<br><span>Their sentence: "{_esc(f.get("quote"))}"'
                f'<br>{_esc(f.get("url"))}</span></p>' if f.get("fact") else
                f'<p class="fact miss"><b>Researcher:</b> {_esc(f.get("why"))}'
                + (f'<br><span>"{_esc(f.get("quote"))}"</span>' if f.get("quote") else "") + "</p>")
        team = (f"<pre>{_esc(r['team'])}</pre>" if r["team"] else
                f"<div class='none'>{'No e-mail: ' if r['used'] == 'dropped' else 'Today&#39;s e-mail would go: '}"
                f"{_esc('; '.join(r['notes']))}</div>")
        cards.append(f"""<section class="{r['used']}"><h2>{i}. {_esc(r['business'])} <small>{_esc(r['kind'])} ·
{_esc(r['city'])} · {_esc(r['website'])}</small></h2>
<p class="q"><b>Qualifier:</b> {'keep' if r['qualify'].get('keep') else 'DROP'} - {_esc(r['qualify'].get('why'))}</p>
{fact}<div class="cols"><div><h3>Today's e-mail <small>subject: {_esc(r['subject'])}</small></h3><pre>{_esc(r['today'])}</pre></div>
<div><h3>Team's e-mail <small>({_esc(r['used'])}{', written by ' + _esc(r.get('writer')) if r.get('writer') else ''})</small></h3>{team}</div></div></section>""")
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Agent team preview - next {len(rows)} businesses</title>
<style>body{{font:15px/1.45 system-ui,sans-serif;max-width:1200px;margin:24px auto;padding:0 16px;color:#1d1d1f}}
section{{border:1px solid #ddd;border-left:6px solid #999;border-radius:6px;padding:10px 14px;margin:14px 0}}
section.team{{border-left-color:#2e7d32}} section.dropped{{border-left-color:#c62828}}
.cols{{display:grid;grid-template-columns:1fr 1fr;gap:14px}} pre{{white-space:pre-wrap;background:#f6f6f6;padding:10px;border-radius:4px;font:13px/1.4 ui-monospace,monospace}}
h2{{font-size:17px;margin:4px 0}} h2 small,h3 small{{color:#666;font-weight:normal;font-size:12px}} h3{{font-size:14px;margin:6px 0}}
.fact span{{color:#555;font-size:13px}} .miss{{color:#8a5a00}} .none{{color:#555;background:#fafafa;padding:10px;border-radius:4px}}
.sum{{background:#eef4ff;padding:10px 14px;border-radius:6px}}</style></head><body>
<h1>Agent team preview: the next {len(rows)} businesses</h1>
<div class="sum"><p><b>Nothing here was sent.</b> Built {time.strftime('%d %b %Y %H:%M UTC', time.gmtime())} from a copy of
the robot's memory ({_esc(usage['robot'])}). Left: the e-mail the robot would send today. Right: what the team would send.
Green = team e-mail passed every check; grey = today's e-mail would go; red = the qualifier would not e-mail this business.</p>
<p>Team e-mails: <b>{used['team']}</b> · today's e-mail kept: <b>{used['today']}</b> · dropped: <b>{used['dropped']}</b></p>
<p>Models: researcher, qualifier, checker = {_esc(usage['local_model'])} on the laptop ({usage['local_calls']} calls,
{usage['local_seconds']:.0f} s); writer = {(_esc(usage['writer_model']) + f" ({usage['gemini_calls']} calls, about US${cost:.4f})") if usage['gemini_calls'] else
_esc(usage['local_model']) + " standing in: Gemini refused the laptop's key (Google: free tier not available for this project - billing must be switched on in AI Studio). Rerun once it is on and Gemini Flash writes."}.
Whole run {usage['seconds']} s. Claude only built and checked this; it is not called per e-mail.</p></div>
{''.join(cards)}</body></html>"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m worldreach.team.preview")
    ap.add_argument("--robot", required=True, help="the live robot's folder (read only)")
    ap.add_argument("--data", required=True, help="the COPY of its data folder")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    robot, data = Path(a.robot).expanduser().resolve(), Path(a.data).expanduser().resolve()
    if data == (robot / "data").resolve():
        print("--data must be a COPY, not the live robot's data folder")
        return 2
    os.environ["WR_DATA_DIR"] = str(data)
    rows, usage = run(robot, a.n)
    Path(a.out).expanduser().write_text(to_html(rows, usage), encoding="utf-8")
    Path(a.out).expanduser().with_suffix(".json").write_text(json.dumps({"usage": usage, "rows": rows}, indent=1),
                                                             encoding="utf-8")
    print(f"preview: {a.out}  ({usage})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
