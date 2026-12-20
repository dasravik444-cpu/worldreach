# The four Aurenflow robots now (20 Dec 2026)

All four run on the laptop (WSL Ubuntu), each as its own background service. `robots` shows all of them.
Mailboxes are named by number only. Their addresses and passwords live in each robot's `settings.txt`, never in this
public repository. Plant Parlour (`pp`) runs on the same laptop too, but it is not an Aurenflow robot.

## The rules all four share

- **Replies to interested businesses close on a call.**
  - The AI reply helper's drafts (shown only to the owner) and the automatic reply to a "yes, send it" both end with
    the same choice: *call or WhatsApp me on* the owner's number, or a short Google Meet if they are free.
  - The number is read from the settings: `SENDER_PHONE` for wr/wr2/wr3, `OUTREACH_SENDER_PHONE` for AR. It is
    never written by the AI and never stored in git.
  - Nothing is sent by itself except the reply to a plain "yes".
- **One brochure, on every outreach e-mail** (owner, 20 Dec 2026).
  - The approved 3-page Aurenflow brochure, `Aurenflow-Business-Ads-v5.pdf` (edition INT-2026-12e), is attached to
    every first e-mail, every follow-up and the reply to a "yes", on all four robots.
  - wr/wr2/wr3 take it from Downloads with `wr pdf` / `wr2 pdf` / `wr3 pdf` (into `data/brochure.pdf`). AR takes it
    with `ar import` (into `data/attachment-in.pdf`).
  - The e-mails say the overview is attached. They no longer ask "Shall I send the overview?".
- **No business is written to by two robots.**
  - All four share the Do Not Contact list in WorldReach's Google Sheet.
  - Before any first e-mail, wr, wr2 and wr3 read each other's memory, and the old clinic robots' memory
    (`outreach/peers.py`).
- **Old clinic replies still reach the owner.** The clinic robots (cg, cgw) are retired, and their 1,181
  conversations get no more e-mails. A clinic that answers one of their old mailboxes (now wr2's and wr3's) still
  reaches the owner as a reply alert. A "no" goes on Do Not Contact.
- **Volumes are the owner's decision.** Daily limits, warm-ups and brakes are not changed without his say.

## The robots

| | wr: Aurenflow International 1 | wr2: Aurenflow International 2 | wr3: Aurenflow International 3 | ar: AR (Aurenflow India) |
|---|---|---|---|---|
| Claude session | "Aurenflow international" | "aurenflow international 2" | "aurenflow international 3" | "Aurenflow main" |
| Territory (lead search and first e-mails) | US Eastern time zone (`TERRITORY=us-east`) | UK + Ireland (`TERRITORY=uk-ireland`) | Rest of the US: Central, Mountain, Pacific (`TERRITORY=us-west`) | India |
| Cities | New York, Boston, Philadelphia, Washington DC, Atlanta, Miami, Orlando, Tampa, Charlotte, Raleigh, Columbus, Indianapolis | 14 UK cities and 4 Irish cities (Manchester, Dublin and Leeds searched so far) | Austin, Nashville, Dallas, Houston, Chicago, Denver, Phoenix, Los Angeles, Seattle, San Antonio, Fort Worth, San Diego, San Francisco, San Jose, Portland, Minneapolis, Salt Lake City, Las Vegas | Bengaluru, Kolkata, Chennai, Delhi, Mumbai, Hyderabad, Pune, Gurugram, Noida, Ahmedabad, Chandigarh and more (`config/in/fleet.toml` in review-leads) |
| Mailboxes | 1 and 2 | 1 and 2 (the old cgw mailboxes) | 1 and 2 (the old cg mailboxes) | account 1 and account 2 |
| Commands | `wr`, `wr status`, `wr check`, `wr on` / `wr off`, `wr pdf`, `wr report`, `wr log` | the same with `wr2` | the same with `wr3` | `ar`, `ar status`, `ar check`, `ar on` / `ar off`, `ar report`, `ar log` |
| Folder (code: branch `laptop`) | `~/robots/worldreach` (this repo) | `~/robots/worldreach-2` (this repo) | `~/robots/worldreach-3` (this repo) | `~/robots/review-leads` (the review-leads repo) |
| Memory | `data/outreach.sqlite`, plus lead stocks `data/<country>-<city>.sqlite` | as wr | as wr | `data/outreach-in.sqlite` and `data/outreach-in-2.sqlite` (one per account), plus lead stocks `data/<city>.sqlite` |
| Stats for the desktop widget | `data/stats.json` | `data/stats.json` | `data/stats.json` | not written yet |
| Leads come from | the shared country tabs in WorldReach's Sheet | the shared country tabs in WorldReach's Sheet | the shared country tabs in WorldReach's Sheet | AR's own Sheet |
| Own Sheet tabs | its own tabs (no suffix) | its own tabs, suffix " (Intl 2)" | its own tabs, suffix " (Intl 3)" | its own Sheet |

**Follow-ups and replies.** For wr, wr2 and wr3, they stay with the robot that wrote first, wherever the business is.
WorldReach finishes its own older UK, Ireland and western US conversations itself.

**Stats file.** The robot rewrites `data/stats.json` every run, and every 15 minutes. It counts e-mails sent,
businesses written to, replies, interested and clients closed, each for the last 24 hours and in total.

More detail: `docs/THREE-ROBOTS.md` (the switch and how the three share work) and `CLAUDE.md`.
