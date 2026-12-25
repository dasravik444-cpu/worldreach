import json
import sqlite3
import time

from worldreach.team import ppreport


def test_report_reads_plant_parlour_without_changing_it(tmp_path):
    (tmp_path / "state" / "reports").mkdir(parents=True)
    db = tmp_path / "state" / "outreach.sqlite"
    c = sqlite3.connect(db)
    c.executescript("CREATE TABLE sends(id INTEGER PRIMARY KEY, email TEXT, lead_key TEXT, step INT, sent_at REAL, status TEXT);"
                    "CREATE TABLE threads(email TEXT PRIMARY KEY, stage TEXT, next_due REAL);"
                    "CREATE TABLE replies(id INTEGER PRIMARY KEY, kind TEXT, received_at REAL);")
    now = time.time()
    c.executemany("INSERT INTO sends(email,lead_key,step,sent_at,status) VALUES(?,?,?,?,?)",
                  [("a@x", "a", 0, now, "sent"), ("b@x", "b", 1, now, "sent"), ("c@x", "c", 0, now, "bounced")])
    c.execute("INSERT INTO threads VALUES('a@x','active',?)", (now,))
    c.commit()
    c.close()
    day = ppreport.datetime.fromtimestamp(now, ppreport.IST).date().isoformat()
    (tmp_path / "state" / "reports" / f"report-{day}.json").write_text(json.dumps(
        {"date": day, "status": "complete", "new_leads_today": 0, "leads_total": 5,
         "plan_progress": {"percent": 100.0, "parts_done": 3, "parts_total": 3}}))
    (tmp_path / "status.json").write_text(json.dumps(
        {"scheduler": {"heartbeat": now}, "jobs": {"outreach": {"last_code": 2, "last_finished": now}}}))
    before = db.stat().st_mtime
    subject, body = ppreport.build(tmp_path, now)
    assert "2 sent, 1 bounced - needs a look" in subject
    assert "1 first e-mails, 1 follow-ups" in body
    assert "needs a new area" in body
    assert "problem (exit code 2)" in body
    assert db.stat().st_mtime == before
