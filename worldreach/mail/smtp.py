"""A mailbox reached over SMTP (sending) and IMAP (reading), signed in with an app password: Gmail, and any mailbox
on your own domain (Google Workspace, Zoho, Fastmail ...).

Reading is private and read-only: only message headers are read to find what concerns outreach; a body is opened
only when the message comes from a business we e-mailed, refers to one of our messages, or is a bounce about one of
them. Nothing is marked as read, moved or deleted."""
from __future__ import annotations

import email
import imaplib
import re
import smtplib
import socket
import ssl
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime

from ..outreach.classify import bounce_reason, bounced_addresses, classify_reply, is_bounce, new_text
from .base import InboxEvent, Mailbox, SendResult, classify_smtp_error, txt

HEADER_FIELDS = "FROM SUBJECT DATE IN-REPLY-TO REFERENCES X-FAILED-RECIPIENTS AUTO-SUBMITTED X-AUTOREPLY PRECEDENCE"
MAX_BODY_BYTES = 3_000_000


def part_text(part) -> str:
    """One part's text. A charset Python does not know (seen in the wild: "ansi_x3.110-1983") or broken bytes must
    never stop the reading of a whole inbox: the bytes are then read as UTF-8, else Latin-1, replacing what fails."""
    try:
        text = part.get_content()
        return text if isinstance(text, str) else str(text)
    except (LookupError, UnicodeError, ValueError, KeyError, TypeError):
        data = part.get_payload(decode=True) or b""
        if not isinstance(data, bytes):
            return str(data)
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("latin-1", "replace")


def message_text(msg) -> str:
    """The readable text of a received message (bounces are multipart/report: every text part)."""
    try:
        part = msg.get_body(preferencelist=("plain", "html")) if hasattr(msg, "get_body") else None
    except (LookupError, UnicodeError, ValueError, KeyError):
        part = None
    if part is None:
        texts = []
        for p in msg.walk():
            if p.get_content_maintype() == "text":
                texts.append(part_text(p))
            elif p.get_content_type() == "message/delivery-status":
                texts.append(str(p))
        return "\n".join(texts)
    text = part_text(part)
    if part.get_content_type() == "text/html":
        text = strip_html(text)
    return text


def sent_time(date_header: str) -> float:
    """When the reply was written (its Date header), 0 when unknown: a reply within 2 minutes of ours is a machine."""
    try:
        return parsedate_to_datetime(date_header).timestamp() if date_header else 0.0
    except (TypeError, ValueError, IndexError, OverflowError):
        return 0.0


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text or "")
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", text)
    return re.sub(r"<[^>]+>", " ", text)


class SmtpMailbox(Mailbox):
    def __init__(self, address: str, password: str, *, smtp_host: str = "smtp.gmail.com", smtp_port: int = 587,
                 imap_host: str = "imap.gmail.com", kind: str = "gmail", smtp_factory=smtplib.SMTP,
                 imap_factory=None, timeout: float = 40):
        self.address = address.lower()
        self.password = password.replace(" ", "")      # Google shows the app password in groups of 4
        self.kind = kind
        self.smtp_host, self.smtp_port, self.imap_host = smtp_host, smtp_port, imap_host
        self.smtp_factory = smtp_factory
        # a timeout, so a server that stops answering cannot hold the whole e-mail run until its time limit
        self.imap_factory = imap_factory or (lambda: imaplib.IMAP4_SSL(self.imap_host, 993, timeout=self.timeout))
        self.timeout = timeout
        self.smtp = None
        self._data_started = False

    # ------------------------------------------------------------------ sending
    def _connect(self) -> None:
        s = self.smtp_factory(self.smtp_host, self.smtp_port, timeout=self.timeout)
        s.ehlo()
        s.starttls(context=ssl.create_default_context())
        s.ehlo()
        try:
            s.login(self.address, self.password)
        except smtplib.SMTPServerDisconnected as exc:
            # Gmail answers a refused password (the normal password instead of an app password) and hangs up;
            # smtplib's next login method then sees the closed connection. It is a login refusal.
            raise smtplib.SMTPAuthenticationError(534, b"the server closed the connection during login (password "
                                                       b"refused; Application-specific password required)") from exc
        self._watch_data(s)
        self.smtp = s

    def _watch_data(self, s) -> None:
        """Note when the message itself starts to go to the server (smtplib's DATA step). A connection that breaks
        from then on may have delivered it already: that send is never repeated (no e-mail twice)."""
        inner = getattr(s, "data", None)
        if inner is None:
            return

        def data(m, *a, **kw):
            self._data_started = True
            return inner(m, *a, **kw)

        try:
            s.data = data
        except AttributeError:
            pass

    def check(self) -> str:
        self.offline = False
        try:
            self._connect()
            return ""
        except smtplib.SMTPAuthenticationError as exc:
            said = txt(exc.smtp_error).replace("\n", " ")[:160]
            hint = (" - it must be an app password (Gmail: 16 letters from myaccount.google.com/apppasswords, with "
                    "2-Step Verification on), not the account's normal password")
            return f"{self.address}: the login was refused ({exc.smtp_code}: {said}){hint}"
        except smtplib.SMTPResponseException as exc:
            # the server answered, with a refusal: not "no internet" (SMTPException is an OSError, so it comes first)
            return f"{self.address}: could not reach {self.smtp_host}:{self.smtp_port} ({type(exc).__name__}: {exc})"
        except (smtplib.SMTPServerDisconnected, OSError, socket.timeout) as exc:
            self.offline = True
            return f"{self.address}: could not reach {self.smtp_host}:{self.smtp_port} ({type(exc).__name__}: {exc})"
        except smtplib.SMTPException as exc:
            return f"{self.address}: could not reach {self.smtp_host}:{self.smtp_port} ({type(exc).__name__}: {exc})"
        finally:
            self.close()

    def send(self, msg: EmailMessage) -> SendResult:
        """Send one message. A connection that breaks BEFORE the message went out (a stale connection, a DNS or
        Wi-Fi drop while connecting) is "network": nothing was sent, trying again is safe (here once at once, in the
        engine after a pause). A connection that breaks WHILE or AFTER the message went out is "unsure": the server
        may have taken it, so it is never sent again."""
        for attempt in (1, 2):
            self._data_started = False
            try:
                if self.smtp is None:
                    self._connect()
                refused = self.smtp.send_message(msg)
                if refused:
                    code, text = next(iter(refused.values()))
                    return SendResult(classify_smtp_error(code, txt(text)), code, txt(text))
                return SendResult("sent")
            except smtplib.SMTPAuthenticationError as exc:
                self.close()
                return SendResult("auth", exc.smtp_code, txt(exc.smtp_error))
            except smtplib.SMTPRecipientsRefused as exc:
                code, text = next(iter(exc.recipients.values()))
                return SendResult(classify_smtp_error(code, txt(text)), code, txt(text))
            except (smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as exc:
                return SendResult(classify_smtp_error(exc.smtp_code, txt(exc.smtp_error)), exc.smtp_code,
                                  txt(exc.smtp_error))
            except smtplib.SMTPConnectError as exc:
                # the server answered the connection with a refusal (e.g. 421): a reply, not a network drop - never
                # tried again here (SMTPException is an OSError, so it must come before the next line)
                self.close()
                return SendResult(classify_smtp_error(exc.smtp_code, txt(exc.smtp_error)), exc.smtp_code,
                                  txt(exc.smtp_error))
            except (smtplib.SMTPServerDisconnected, OSError, socket.timeout) as exc:
                self.close()
                if self._data_started:
                    return SendResult("unsure", 0, f"the connection broke while the message was being sent "
                                                   f"({type(exc).__name__}: {exc})")
                if attempt == 2:
                    return SendResult("network", 0, f"{type(exc).__name__}: {exc}")
            except smtplib.SMTPResponseException as exc:
                return SendResult(classify_smtp_error(exc.smtp_code, txt(exc.smtp_error)), exc.smtp_code,
                                  txt(exc.smtp_error))
            except smtplib.SMTPException as exc:
                return SendResult("temp", 0, f"{type(exc).__name__}: {exc}")
        return SendResult("network")

    def close(self) -> None:
        if self.smtp is not None:
            try:
                self.smtp.quit()
            except Exception:  # noqa: BLE001 - already gone
                pass
            self.smtp = None

    # ------------------------------------------------------------------ reading
    def scan(self, *, known_emails: set[str], known_msgids: dict[str, str], cursor: dict,
             max_messages: int = 400) -> tuple[list[InboxEvent], dict]:
        last_uid, uidvalidity = cursor.get("uid"), cursor.get("validity")
        m = self.imap_factory()
        try:
            m.login(self.address, self.password)
            typ, _ = m.select("INBOX", readonly=True)
            if typ != "OK":
                raise imaplib.IMAP4.error("cannot open INBOX")
            typ, st = m.status("INBOX", "(UIDNEXT UIDVALIDITY)")
            info = st[0].decode() if st and isinstance(st[0], bytes) else str(st[0] if st else "")
            uidnext = int(re.search(r"UIDNEXT (\d+)", info).group(1))
            validity = re.search(r"UIDVALIDITY (\d+)", info).group(1)
            if last_uid is None or uidvalidity != validity:
                # First look (or the mailbox was rebuilt): start from now, never read old mail.
                return [], {"uid": uidnext - 1, "validity": validity}
            if uidnext - 1 <= last_uid:
                return [], {"uid": last_uid, "validity": validity}
            typ, data = m.uid("SEARCH", None, f"UID {last_uid + 1}:*")
            uids = sorted(int(x) for x in (data[0] or b"").split() if int(x) > last_uid)[:max_messages]
            events: list[InboxEvent] = []
            newest = last_uid
            for i in range(0, len(uids), 50):
                batch = uids[i:i + 50]
                typ, data = m.uid("FETCH", ",".join(map(str, batch)),
                                  f"(UID RFC822.SIZE BODY.PEEK[HEADER.FIELDS ({HEADER_FIELDS})])")
                for item in data or []:
                    if not isinstance(item, tuple):
                        continue
                    meta = item[0].decode("latin-1")
                    uid = int(re.search(r"UID (\d+)", meta).group(1))
                    ms = re.search(r"RFC822\.SIZE (\d+)", meta)
                    newest = max(newest, uid)
                    try:
                        headers = {k.lower(): str(v) for k, v in email.message_from_bytes(
                            item[1] or b"", policy=policy.default).items()}
                    except (LookupError, UnicodeError, ValueError, TypeError):
                        continue
                    try:
                        events.extend(self._consider(m, uid, int(ms.group(1)) if ms else 0, headers, known_emails,
                                                     known_msgids))
                    except (LookupError, UnicodeError, ValueError, KeyError, TypeError, AttributeError):
                        continue        # one message that cannot be read is skipped, never the whole inbox
            return events, {"uid": max(newest, uids[-1] if uids else last_uid), "validity": validity}
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001
                pass

    def _consider(self, m, uid: int, size: int, h: dict, known_emails: set[str],
                  known_msgids: dict[str, str]) -> list[InboxEvent]:
        sender = parseaddr(h.get("from", ""))[1].lower()
        subject = h.get("subject", "")
        refs = re.findall(r"<[^>]+>", (h.get("in-reply-to", "") + " " + h.get("references", "")))
        bounce = is_bounce(h.get("from", ""), subject)
        # The conversation this belongs to: by sender, or by our Message-ID in its reply chain (a reply can come
        # from another address of the same business).
        thread_email = sender if sender in known_emails else next((known_msgids[r] for r in refs if r in known_msgids), "")
        if sender == self.address or not (bounce or thread_email) or size > MAX_BODY_BYTES:
            return []
        typ, data = m.uid("FETCH", str(uid), "(BODY.PEEK[])")
        raw = next((x[1] for x in data or [] if isinstance(x, tuple)), b"")
        msg = email.message_from_bytes(raw, policy=policy.default)
        body = message_text(msg)
        if bounce:
            hits = bounced_addresses(h, body, known_emails)
            if not hits and thread_email:
                hits = {thread_email}
            why = bounce_reason(body)
            return [InboxEvent("bounce", e, reply_kind=why, ref=str(uid)) for e in sorted(hits)]
        # every header of the message (helpdesk systems mark theirs), not only the few read to find it
        kind = classify_reply(subject, body, {**{k.lower(): str(v) for k, v in msg.items()}, **h})
        return [InboxEvent("reply", thread_email, kind, new_text(body), str(uid), at=sent_time(h.get("date", "")))]
