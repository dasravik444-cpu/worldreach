"""The laptop's connection watch (laptop/netwatch.py): what it calls each failure, and when it writes a line."""
import importlib.util
import struct
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("netwatch", Path(__file__).parents[1] / "laptop" / "netwatch.py")
nw = importlib.util.module_from_spec(spec)
sys.modules["netwatch"] = nw
spec.loader.exec_module(nw)

T0 = 1797800000.0      # 20 Dec 2026, evening


def test_it_tells_wsl_dns_faults_apart_from_a_real_outage():
    assert nw.classify(True, True, True, True) == "up"
    assert nw.classify(False, True, False, True) == "wsl-dns"         # the internet works, Ubuntu's lookups fail
    assert nw.classify(False, True, False, False) == "wsl-dns"
    assert nw.classify(True, True, False, True) == "no-gmail"
    assert nw.classify(False, False, False, False) == "down"


def test_it_writes_only_changes_and_counts_the_time_away():
    w = nw.Watch(now=T0)
    assert w.seen("up", T0 + 60) is None                                 # nothing new: no line
    assert w.seen("down", T0 + 120).startswith("DOWN [down]")
    assert w.seen("down", T0 + 180) is None
    assert w.seen("wsl-dns", T0 + 240).startswith("CHANGED [down -> wsl-dns] after 2m 00s")
    assert w.seen("up", T0 + 300) == ("UP again after 1m 00s (wsl-dns: the internet works, but Ubuntu's name"
                                      " lookup (WSL's DNS relay) is failing)")
    st = w.status(T0 + 300)
    assert st["state"] == "up" and st["drops_today"] == 1 and st["away_today_s"] == 180


def test_time_away_still_counts_while_the_connection_is_down():
    w = nw.Watch(now=T0)
    w.seen("down", T0 + 60)
    assert w.status(T0 + 160)["away_today_s"] == 100


def test_its_dns_question_and_answer_check():
    q = nw.dns_packet("smtp.gmail.com", 0x1234)
    assert q[:2] == b"\x12\x34" and b"\x04smtp\x05gmail\x03com\x00" in q
    ok = struct.pack(">HHHHHH", 0x1234, 0x8180, 1, 1, 0, 0)
    assert nw.dns_answered(ok, 0x1234)
    assert not nw.dns_answered(ok, 0x9999)                                       # someone else's answer
    assert not nw.dns_answered(struct.pack(">HHHHHH", 0x1234, 0x8183, 1, 0, 0, 0), 0x1234)   # no such name
    assert not nw.dns_answered(b"\x12", 0x1234)


def test_the_show_command_without_a_watch_yet(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(nw, "STATUS", tmp_path / "netwatch.json")
    monkeypatch.setattr(nw, "LOG", tmp_path / "netwatch.log")
    nw.show()
    assert "has not run yet" in capsys.readouterr().out
