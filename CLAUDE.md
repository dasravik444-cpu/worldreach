# Working on this repository (read first)

The owner runs WorldReach on an Android tablet in Termux (8 GB RAM, shared with two other robots: Plant Parlour
`pp`, and the India review robot `robot`) and talks to you from their phone. They are not a programmer: give exact
commands to type, one per line, and say what each does. They want straight answers and no politeness padding.

- Don't make things up: check the code, test it (`python -m pytest -q`, `ruff check --select F,E9 worldreach tests`),
  and ask when something is theirs to decide. Say plainly what works, what was tested and what is still a risk.
- Never ask for app passwords, the Google key file or other secrets in chat: they type them into `wr settings`.
- Never put the owner's phone number, address or e-mail addresses into this repository (settings.txt holds them).
- This robot must never touch the other two: its own Ubuntu (`worldreach`), folder (`~/.worldreach`), job number
  (7811), boot file, and ONE Termux command (`wr`). Don't add other command names to Termux.
- WhatsApp is never automated (the app's terms; the number would be banned). Don't route around a provider's limit
  or block, and don't add tricks to dodge spam filters: the brakes in worldreach/outreach/ramp.py are the product.
- The lead finder (`leadgen/`) came from the owner's review-leads repository; keep fixes there in mind.
- The owner's plan (10 Nov 2026): 2-3 mailboxes plus one WhatsApp number; each mailbox 50, 100, 200 on the first
  three days, then slowly to 500 a day; follow-ups on day 2 and day 5; US and Europe (English-speaking first).
- Changed by the owner (1 Dec 2026): at most 2 e-mails per business (one follow-up, the next working day); the
  brochure PDF on every first e-mail; online ads (Google, Facebook, Instagram, WhatsApp) offered; more kinds of
  business (home services, shops, events, schools, real estate, leisure); a watchdog e-mail when the robot stops.
- Relaunch approved by the owner (11 Dec 2026): first e-mail WITHOUT the PDF, under 90 words, one offer, ending
  "Shall I send the 3-page overview?"; follow-ups on day 4 and day 9; skip chains, suppliers, attractions and
  helpdesk inboxes; automatic replies never count as positive. Volume is ON HOLD: do not change any daily limit,
  ramp, warm-up or brake until the owner decides.
- The owner's decision (13 Dec 2026, replacing "exactly two"): 2 more Gmail mailboxes will be added (mailboxes 3 and
  4), an Outlook one later. Markets: USA, Canada (English-speaking provinces, not Quebec) and Europe (UK and Ireland
  now; other EU countries only after their cold e-mail law is checked). The brochure has a third page listing the 20
  automations we sell, plus custom automations on request.
- Upgrade for the laptop (17 Dec 2026, the owner: "upgrade to the maximum potential ... reach every business that can
  be a client since the brochure update"; built on the `laptop` branch, off until the owner says yes): 7 more kinds
  of business from the 21 automations (law firms, accountants, insurance/mortgage/financial, agencies and
  consultancies, recruiters, property managers, architects/designers; health care still out); the lead finder notes
  what each website shows (online booking, a chat, a review tool, or none seen), and the first e-mail offers the ONE
  automation that fits and says what was seen (templates.offer_for / SEEN: never a claim without its signal); each
  conversation records its offer and the daily summary shows replies per offer; up to 10 mailboxes, all by settings
  (wr set MAILBOX_n ...); SENDING_PLAN=safe switches to the careful limits ([ramp_safe]: Gmail 10 -> 35, at most 40 a
  day). Volume stays the owner's decision: SENDING_PLAN is empty (normal) until he picks.
- Sending hours (owner, 18-19 Dec 2026): in the business's own time zone (each city's timezone), Monday to Friday there:
  about 72% of the day's e-mails 9:00-17:00 (core_share), follow-ups and leftovers 7:00-9:00 and 17:00-20:00, never at
  night; daily totals unchanged (config/outreach.toml). Don't change it without the owner.
- Three robots, one code (owner, 19 Dec 2026; built on branch `aurenflow-three`, switched only after his yes): the
  clinic robots cgw/cg become Aurenflow International 2 and 3 (`wr2` ~/robots/worldreach-2 with cgw's mailboxes, `wr3`
  ~/robots/worldreach-3 with cg's; swapped 20 Dec 2026 to match the owner's session names; switched 19 Dec 2026),
  WorldReach is International 1. TERRITORY (config/territories.toml) decides each robot's lead search and FIRST e-mails:
  wr us-east (12 Eastern cities), wr2 uk-ireland, wr3 us-west (Central, Mountain, Pacific); follow-ups and replies stay
  with the robot that wrote first. No Canada, Australia or New Zealand (software-collected addresses banned there).
  One Sheet (WorldReach's): shared country lead tabs and Do Not Contact, own tabs with " (Intl 2)" / " (Intl 3)"
  (worldreach/instance.py). Before a first e-mail the other robots' memories are read (outreach/peers.py). Each robot
  writes data/stats.json (outreach/stats.py) for the owner's desktop widget (built elsewhere). laptop/intl.py
  ( robots intl / robots intl go ) does the switch: mailboxes keep their warm-up state; the clinic conversations do not
  come along. Every kind of business on the map is in scope; health care is still out until the owner answers whether
  "drop it" meant the clinic conversations or health care as a kind. Volume unchanged. docs/THREE-ROBOTS.md.
- The brochure on every e-mail (owner, 20 Dec 2026, reversing the 11 Dec "no PDF on the first e-mail"): the approved
  Aurenflow-Business-Ads-v5.pdf (INT-2026-12e) on every first e-mail and follow-up ([email] attachment = "brochure",
  attach_follow_ups = true) and the yes reply, on wr/wr2/wr3 and AR alike; first e-mail wording unchanged except that it
  says the overview is attached. Volume unchanged. docs/ROBOTS-NOW.md lists the four robots.
- Volume, PDF and follow-ups (owner, 21 Dec 2026, replacing "volume on hold" and the 20 Dec "PDF on every e-mail"):
  every Gmail mailbox sends at most 30 to 50 cold e-mails a day, follow-ups included ([ramp] gmail = [30, 40, 50],
  max_24h 50); no own domain or Google Workspace for now; NO PDF on the first e-mail (it asks "Shall I send the 3-page
  overview?"), the approved v5 brochure on the follow-ups instead, which say it is attached; every business gets its
  first follow-up 3 to 5 days later: due follow-ups go first (the 5-day window closing soonest first), and a mailbox
  starts only as many new businesses as leave room for the follow-ups owed in the next days (engine._room_for_new).
  The same on AR. Plant Parlour: only its daily limit (50).
- Skip chains before the first e-mail (owner, 22 Dec 2026: "only skip chains for now. Not the full team"): on
  WorldReach (wr) only, settings.txt QUALIFIER=yes switches on outreach/qualify.py. Before a first e-mail it reads the
  business's website and skips franchises, businesses with 3 or more of their own locations, and larger firms (rules
  first, then the laptop's model listing the business's own locations); "nationwide", one or two locations, or no
  readable website never skip a business, and the model being off keeps it. Verdicts are remembered (table
  `qualified`). E-mail wording, follow-ups and every daily limit are unchanged; no researcher or writer text goes
  into a live e-mail. wr2, wr3 and AR stay without it.
- The agent team live (owner, 23 Dec 2026: "Agent team on AR, WorldReach, Intl 2 and Intl 3, running live: researcher,
  qualifier (chain filter already live), writer for the opening only, and the checker gating every e-mail. If an opening
  fails the check, the standard e-mail goes out. Qwen writes openings while the Gemini key is refused"): settings.txt
  TEAM=yes switches on worldreach/team/live.py on wr, wr2 and wr3 (QUALIFIER=yes on all three). For a first e-mail the
  researcher takes one checked fact from the business's own website, the writer makes ONE opening sentence of it, and
  the checker (rules plus the laptop's model) must pass it; otherwise the standard e-mail goes. When the standard
  opening is the SEEN sentence the offer depends on, it stays and the team's sentence goes in front of it. Greeting,
  offer, question, signature, footer, follow-ups and every daily limit are unchanged. A time budget per run (420 s, 12
  openings) keeps sending on time. Everything is logged in table team_log and the Sheet tab "Agent Team" (own suffix
  per robot): fit decision, fact, sentence, page, opening sent or why the standard went, and sent/bounced/replied.
- Spare places to new businesses (owner, 23 Dec 2026: "minimum 100 per day" for each robot; "Yes, push and go live" to
  "once today's due follow-ups are out, each mailbox fills its spare places with new businesses"): _room_for_new also
  allows today's limit minus today's sends minus the follow-ups due by the end of today, so a mailbox is no longer idle
  while its follow-ups fall due on later days; follow-ups owed later may go a day or two after their 3-5 day window.
  Daily limits, the climb to 100, bounce pauses and Gmail refusals are unchanged.
