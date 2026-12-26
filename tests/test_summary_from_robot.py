"""SUMMARY_FROM_ROBOT (owner, 26 Dec 2026): only the daily summary goes out from another robot's mailbox."""
from __future__ import annotations

import types

from worldreach import cli
from worldreach import mail as M
from worldreach.outreach import summary as SUM


class _Store:
    def box(self, key):
        return {}

    def close(self):
        pass


def _run(tmp_path, monkeypatch, settings):
    sent = []

    class Box:
        def __init__(self, cfg):
            self.cfg = cfg

        def send(self, msg):
            sent.append((self.cfg.address, str(msg["To"])))
            return types.SimpleNamespace(ok=True, status="sent")

        def close(self):
            pass

    o = {"sender": {"notify_email": "owner@example.org"}, "mode": "live", "markets": []}
    monkeypatch.setattr(cli, "load_all", lambda need_markets=True: (settings, o, []))
    monkeypatch.setattr(cli, "open_store", lambda: _Store())
    monkeypatch.setattr(cli, "lead_counts", lambda m: {})
    monkeypatch.setattr(cli, "robot_lines", lambda s: [])
    monkeypatch.setattr(SUM, "summary_email", lambda *a, **k: ("subject", "body"))
    monkeypatch.setattr(M, "open_mailbox", lambda cfg: Box(cfg))
    assert cli.cmd_summary(types.SimpleNamespace(send=True)) == 0
    return sent


def test_summary_goes_from_the_other_robots_mailbox_when_set(tmp_path, monkeypatch):
    other = tmp_path / "wr"
    other.mkdir()
    (other / "settings.txt").write_text("MAILBOX_1=gmail\nMAILBOX_1_ADDRESS=good@gmail.com\nMAILBOX_1_PASSWORD=x\n")
    mine = {"MAILBOX_1": "gmail", "MAILBOX_1_ADDRESS": "spammy@gmail.com", "MAILBOX_1_PASSWORD": "y"}
    assert _run(tmp_path, monkeypatch, mine) == [("spammy@gmail.com", "owner@example.org")]
    assert _run(tmp_path, monkeypatch, {**mine, "SUMMARY_FROM_ROBOT": str(other)}) == [("good@gmail.com",
                                                                                         "owner@example.org")]
