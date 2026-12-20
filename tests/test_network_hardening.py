"""Short network failures (DNS, a dropped connection, a timeout, Google busy): what is safe is tried again after a
short wait, what may already have happened (an e-mail that may have gone out) is never repeated, and a run that
could not start tells the robot to try again in a few minutes. Synthetic data only."""
from __future__ import annotations

import imaplib
import smtplib
import socket

import pytest
from helpers import FakeHttp, _Resp
from outreach_helpers import Clock, FakeMailbox, box, engine, make_leads, sheet
from test_mail import FakeGraph, message

from leadgen.enrich.archive import CommonCrawl
from leadgen.net import NetworkDown, Transient
from leadgen.sheets import SheetsClient, SheetsError
from worldreach.mail import smtp as smtp_mod
from worldreach.mail.base import InboxEvent, SendResult
from worldreach.mail.outlook import GraphMailbox
from worldreach.mail.smtp import SmtpMailbox
from worldreach.outreach.store import Store

DNS = "[Errno -3] Temporary failure in name resolution"


# ------------------------------------------------------------------ SMTP: never the same e-mail twice
class DroppingSMTP:
    """An SMTP server whose connection can break before the message (a stale connection) or while it goes out."""
    stale_first = False         # the first connection is dead before the message is sent
    drop_in_data = None         # an exception raised while the message itself goes out
    instances: list = []
    delivered: list = []

    def __init__(self, host, port, timeout=None):
        self.timeout = timeout
        self.stale = DroppingSMTP.stale_first and not DroppingSMTP.instances
        DroppingSMTP.instances.append(self)

    def ehlo(self): pass
    def starttls(self, context=None): pass
    def login(self, user, password): pass
    def quit(self): pass

    def data(self, m):
        if DroppingSMTP.drop_in_data is not None:
            raise DroppingSMTP.drop_in_data
        DroppingSMTP.delivered.append(m)
        return 250, b"2.0.0 OK"

    def send_message(self, msg):          # like smtplib: MAIL FROM, RCPT TO, then DATA
        if self.stale:
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
        self.data(msg.as_bytes())
        return {}


@pytest.fixture
def dropping():
    DroppingSMTP.stale_first, DroppingSMTP.drop_in_data = False, None
    DroppingSMTP.instances, DroppingSMTP.delivered = [], []
    return DroppingSMTP


def test_a_stale_connection_is_opened_again_and_the_message_goes_out_once(dropping):
    dropping.stale_first = True
    mb = SmtpMailbox("me@gmail.com", "x", smtp_factory=dropping)
    res = mb.send(message())
    assert res.ok and len(dropping.delivered) == 1 and len(dropping.instances) == 2


@pytest.mark.parametrize("drop", [smtplib.SMTPServerDisconnected("Connection unexpectedly closed"),
                                  socket.timeout("timed out"), ConnectionResetError(104, "Connection reset by peer")])
def test_a_connection_that_breaks_while_the_message_goes_out_is_never_sent_again(dropping, drop):
    dropping.drop_in_data = drop
    mb = SmtpMailbox("me@gmail.com", "x", smtp_factory=dropping)
    res = mb.send(message())
    assert res.status == "unsure" and not res.ok
    assert len(dropping.instances) == 1          # no second connection, no second try
    dropping.drop_in_data = None
    assert mb.send(message("next@biz.com")).ok   # the next e-mail opens a new connection


def test_a_providers_refusal_while_sending_still_reaches_the_brakes(dropping):
    dropping.drop_in_data = smtplib.SMTPDataError(550, b"5.4.5 Daily user sending limit exceeded")
    assert SmtpMailbox("me@gmail.com", "x", smtp_factory=dropping).send(message()).status == "limit"
    dropping.drop_in_data = smtplib.SMTPDataError(421, b"4.7.0 Try again later, closing connection")
    assert SmtpMailbox("me@gmail.com", "x", smtp_factory=dropping).send(message()).status == "temp"
    assert len(dropping.instances) == 2 and dropping.delivered == []    # one try each, never repeated


def test_a_server_that_refuses_the_connection_is_a_reply_not_a_network_drop():
    def refusing(host, port, timeout=None):
        raise smtplib.SMTPConnectError(421, b"4.7.0 Temporary System Problem. Try again later")
    res = SmtpMailbox("me@gmail.com", "x", smtp_factory=refusing).send(message())
    assert res.status == "temp" and res.code == 421


def test_the_sign_in_check_tells_no_internet_from_a_refused_password():
    def no_dns(host, port, timeout=None):
        raise socket.gaierror(-3, "Temporary failure in name resolution")
    mb = SmtpMailbox("me@gmail.com", "x", smtp_factory=no_dns)
    assert "could not reach" in mb.check() and mb.offline

    class WrongPassword(DroppingSMTP):
        def login(self, user, password):
            raise smtplib.SMTPAuthenticationError(534, b"5.7.9 Application-specific password required")
    mb = SmtpMailbox("me@gmail.com", "x", smtp_factory=WrongPassword)
    assert "app password" in mb.check() and not mb.offline


def test_the_inbox_connection_has_a_time_limit(monkeypatch):
    seen = {}
    monkeypatch.setattr(smtp_mod.imaplib, "IMAP4_SSL", lambda host, port, **kw: seen.update(kw, host=host) or "conn")
    mb = SmtpMailbox("me@gmail.com", "x", timeout=40)
    assert mb.imap_factory() == "conn" and seen == {"host": "imap.gmail.com", "timeout": 40}


def test_outlook_a_dropped_send_request_is_never_repeated(tmp_path):
    class Dropping(FakeGraph):
        drop_at = ""

        def request(self, method, url, headers=None, data=None, timeout=None, **kw):
            if self.drop_at and method == "POST" and url.endswith(self.drop_at):
                raise ConnectionResetError(104, "Connection reset by peer")
            return super().request(method, url, headers=headers, data=data, timeout=timeout, **kw)

    g = Dropping()
    clock = [1_800_000_000.0]
    mb = GraphMailbox("me@outlook.com", "client-id", http=g, token_path=tmp_path / "o.json", now_fn=lambda: clock[0],
                      sleep_fn=lambda s: clock.__setitem__(0, clock[0] + s))
    mb.finish_login(mb.start_login())
    g.drop_at = "/me/messages"                  # the draft could not be made: nothing went out, safe to try again
    assert mb.send(message()).status == "network"
    g.drop_at = "/send"                         # the send request itself broke: it may have gone out
    assert mb.send(message()).status == "unsure"


# ------------------------------------------------------------------ the engine
class FlakyMailbox(FakeMailbox):
    """A pretend mailbox with a bad connection: some sends end "unsure", the sign-in check or the inbox read fail
    a number of times with a DNS error."""

    def __init__(self, *a, unsure=(), check_fails: int = 0, scan_fails: int = 0, **kw):
        super().__init__(*a, **kw)
        self.unsure, self.check_fails, self.scan_fails = set(unsure), check_fails, scan_fails
        self.tried: list[str] = []
        self.checks = 0

    def send(self, msg) -> SendResult:
        to = str(msg["To"]).lower()
        self.tried.append(to)
        if to in self.unsure:
            return SendResult("unsure", 0, "the connection broke while the message was being sent")
        return super().send(msg)

    def check(self) -> str:
        self.checks += 1
        if self.check_fails:
            self.check_fails -= 1
            self.offline = True
            return f"{self.address}: could not reach smtp.gmail.com:587 (gaierror: {DNS})"
        self.offline = False
        return super().check()

    def scan(self, *, known_emails, known_msgids, cursor):
        if self.scan_fails:
            self.scan_fails -= 1
            raise imaplib.IMAP4.abort("socket error: EOF")
        return super().scan(known_emails=known_emails, known_msgids=known_msgids, cursor=cursor)


def test_an_email_that_may_have_gone_out_is_not_sent_again_nor_followed_up(tmp_path):
    clock = Clock()
    mb = FlakyMailbox("sender1@gmail.com", clock=clock, unsure={"owner1@ausbiz1.com"})
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(3)
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=3)
    code, summary = eng.run()
    assert sorted(mb.to()) == ["owner2@ausbiz2.com", "owner3@ausbiz3.com"]
    t = store.thread("owner1@ausbiz1.com")
    assert t["stage"] == "unsure" and t["next_due"] is None and store.msgids(t)
    assert store.sent_on(box(1).key, eng._day()) == 3      # counted for the limits: Gmail counts it if it went
    assert any("may have been sent" in n for n in summary["notes"])
    for day in ("2026-11-11", "2026-11-12", "2026-11-16", "2026-11-17", "2026-11-23"):
        for h in (9, 11, 14):
            clock.set(f"{day} {h:02d}:35")
            engine(store, clock, [box(1)], {mb.address: mb}, leads=leads).run()
    assert mb.tried.count("owner1@ausbiz1.com") == 1                    # never a second copy
    assert mb.to().count("owner2@ausbiz2.com") >= 2                     # the others got their follow-up
    # if it did arrive and they answer, the answer is still seen
    mb.inbox.append(InboxEvent("reply", "owner1@ausbiz1.com", "other", "Who is this?"))
    clock.sleep(3600)
    _, summary = engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=0).run()
    assert summary["other"] == 1 and store.thread("owner1@ausbiz1.com")["stage"] == "replied"


def test_a_follow_up_that_may_have_gone_out_ends_the_conversation(tmp_path):
    clock = Clock()
    mb = FlakyMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(1)
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=1).run()
    mb.unsure.add("owner1@ausbiz1.com")
    clock.sleep(30 * 86400)
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=1)
    eng.run()
    t = store.thread("owner1@ausbiz1.com")
    assert t["stage"] == "unsure" and t["next_due"] is None and t["step"] == 1 and len(store.msgids(t)) == 2
    clock.sleep(30 * 86400)
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=1).run()
    assert mb.tried == ["owner1@ausbiz1.com"] * 2


def test_a_dns_hiccup_at_the_sign_in_check_is_waited_out_and_sending_goes_on(tmp_path):
    clock = Clock()
    mb = FlakyMailbox("sender1@gmail.com", clock=clock, check_fails=1)
    store = Store(str(tmp_path / "o.sqlite"))
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=make_leads(2), max_emails=2)
    code, summary = eng.run()
    assert len(mb.to()) == 2 and mb.checks == 2 and clock.slept >= 10 and not eng.offline
    assert "owner@example.org" not in mb.to()                          # no alert: nothing was wrong with the mailbox


def test_no_internet_at_the_sign_in_check_asks_the_robot_to_try_again_soon_without_an_alert(tmp_path):
    clock = Clock()
    mb = FlakyMailbox("sender1@gmail.com", clock=clock, check_fails=99)
    store = Store(str(tmp_path / "o.sqlite"))
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=make_leads(2), max_emails=2)
    code, summary = eng.run()
    assert mb.sent == [] and mb.checks == 3 and eng.offline and code == 2
    assert any("no internet connection to the mail server" in n for n in summary["notes"])
    assert not eng.alerts


def test_an_inbox_read_that_drops_is_tried_again_and_a_lasting_drop_changes_nothing(tmp_path):
    clock = Clock()
    mb = FlakyMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    leads = make_leads(2)
    engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=2).run()
    # one drop: read again after a short wait, the reply is seen
    mb.scan_fails = 1
    mb.inbox.append(InboxEvent("reply", "owner1@ausbiz1.com", "other", "Who is this?"))
    clock.sleep(3600)
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=0)
    _, summary = eng.run()
    assert summary["other"] == 1 and not eng.offline
    # the connection stays gone: the cursor stays where it was and the robot tries again in a few minutes
    cursor = store.box(box(1).key).get("cursor")
    mb.scan_fails = 99
    clock.sleep(3600)
    eng = engine(store, clock, [box(1)], {mb.address: mb}, leads=leads, max_emails=0)
    _, summary = eng.run()
    assert eng.offline and store.box(box(1).key).get("cursor") == cursor
    assert any("could not read the inbox" in n for n in summary["notes"])


# ------------------------------------------------------------------ Google Sheets
class DownSession:
    """The Sheets API behind a broken connection (fails `failures` times), else one fixed answer."""

    def __init__(self, failures: int, answer=None):
        self.failures, self.answer, self.calls = failures, answer, 0

    def request(self, method, url, timeout=None, **kw):
        self.calls += 1
        if self.failures:
            self.failures -= 1
            raise ConnectionError(f"HTTPSConnectionPool(host='sheets.googleapis.com'): NameResolutionError: {DNS}")
        return self.answer or _Resp(200, {"sheets": []})


def client_for(session) -> tuple[SheetsClient, list]:
    waits: list = []
    c = SheetsClient("sheet-id", session=session)
    c.sleep = waits.append
    return c, waits


def test_the_sheet_is_asked_again_after_a_dns_failure_for_about_a_minute():
    c, waits = client_for(DownSession(3))
    assert c.tabs() == {} and waits == [5, 10, 20]
    c, waits = client_for(DownSession(99))
    with pytest.raises(SheetsError) as exc:
        c.tabs()
    assert exc.value.transient and waits == [5, 10, 20, 40] and sum(waits) <= 90
    c, waits = client_for(DownSession(0, _Resp(503, {"error": {"message": "The service is currently unavailable."}})))
    with pytest.raises(SheetsError) as exc:
        c.tabs()
    assert exc.value.transient
    c, waits = client_for(DownSession(0, _Resp(403, {"error": {"message": "The caller does not have permission"}})))
    with pytest.raises(SheetsError) as exc:
        c.tabs()
    assert not exc.value.transient and waits == []                   # the owner must act: not asked again


def test_an_email_run_that_cannot_reach_the_sheet_is_tried_again_in_a_few_minutes(tmp_path):
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    store = Store(str(tmp_path / "o.sqlite"))
    c, _ = client_for(DownSession(99))
    eng = engine(store, clock, [box(1)], {mb.address: mb}, client=c)
    code, summary = eng.run()
    assert code == 2 and eng.offline and mb.sent == []
    # a Sheet the robot may not open is the owner's to fix, not a network problem
    c, _ = client_for(DownSession(0, _Resp(403, {"error": {"message": "The caller does not have permission"}})))
    eng = engine(store, clock, [box(1)], {mb.address: mb}, client=c)
    code, _ = eng.run()
    assert code == 2 and not eng.offline


def test_the_outreach_sheet_still_works_after_a_short_drop(tmp_path):
    client, session = sheet({"Leads US": []})
    real = session.request
    fails = [2]

    def flaky(*a, **kw):
        if fails[0]:
            fails[0] -= 1
            raise ConnectionError(DNS)
        return real(*a, **kw)
    session.request = flaky
    client.sleep = lambda s: None
    clock = Clock()
    mb = FakeMailbox("sender1@gmail.com", clock=clock)
    eng = engine(Store(str(tmp_path / "o.sqlite")), clock, [box(1)], {mb.address: mb}, client=client)
    code, summary = eng.run()
    assert summary["status"] != "sheet error" and not eng.offline


# ------------------------------------------------------------------ the lead finder
def test_a_temporary_dns_failure_never_marks_a_website_as_dead():
    def router(method, url, params, data):
        raise OSError(f"HTTPSConnectionPool(host='joes-diner.com'): NameResolutionError: {DNS}")

    http = FakeHttp(router)
    exc = http._classify(OSError(f"NameResolutionError: {DNS}"), "https://joes-diner.com/")
    assert isinstance(exc, Transient)
    http.network_ok = lambda fresh=False: False
    assert isinstance(http._classify(OSError(f"NameResolutionError: {DNS}"), "https://joes-diner.com/"), NetworkDown)
    # a domain that really does not exist stays "does not resolve"
    http.network_ok = lambda fresh=False: True
    gone = http._classify(OSError("NameResolutionError: [Errno -2] Name or service not known"), "https://gone.com/")
    assert "does not resolve" in str(gone)


def test_common_crawl_is_asked_again_after_a_dropped_connection(monkeypatch):
    from leadgen.enrich import archive

    calls = []

    def router(method, url, params, data):
        calls.append(url)
        if len(calls) <= 2:                      # the request and its one retry
            return Transient("ConnectionError: Connection aborted (index.commoncrawl.org)")
        return (200, '[{"id": "CC-MAIN-2026-38"}]', "application/json")

    monkeypatch.setattr("leadgen.net.time.sleep", lambda s: None)
    cc = CommonCrawl(FakeHttp(router))
    assert cc.crawl_ids() == [] and len(calls) == 2
    assert cc.crawl_ids() == [] and len(calls) == 2          # not hammered: asked again only after a while
    now = archive.time.time()
    monkeypatch.setattr(archive.time, "time", lambda: now + archive.IDS_RETRY_S + 1)
    assert cc.crawl_ids() == ["CC-MAIN-2026-38"] and len(calls) == 3
