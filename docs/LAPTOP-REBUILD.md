# Lead finding and outreach on the laptop: findings and a design (19 Dec 2026)

Written for the owner's request "rebuild lead finding and outreach for the laptop, multi-agent designs welcome, after
studying the best existing systems". This note covers what was built, what the numbers say, and what still needs his decision.
Nothing in it changes volume: daily limits, ramps, warm-ups and brakes stay as they are.

## 1. Where we stand (the robots' own memories, 19 Dec 2026)

| Robot | Businesses written to | Replies | Interested |
|---|---|---|---|
| WorldReach (Intl 1) | 3,021 | 5 | 0 |
| Clinic Growth World (becomes Intl 3) | 1,084 | 0 | 0 |
| Clinic Growth India (becomes Intl 2) | 205 | 0 | 0 |

That is about 4,300 businesses and no interested reply. Published benchmarks for cold e-mail reply rates run from
about 1% to 5%, and the best campaigns get above 10%. These figures come mostly from vendors (Instantly, Lemlist,
Belkins, Mailshake, Smartlead), so treat them as rough. We are far below even the low end. So the bottleneck is
**not the number of leads**. It is most likely one or both of these:

1. **Deliverability.** Many e-mails probably land in spam or Promotions. All the robots send from free Gmail
   accounts. The large senders reject that setup for cold e-mail.
2. **The offer.** It comes from an unknown sender in India and asks a US or UK owner to trust an automation.

More leads would only make the same result bigger. That is why the deliverability and offer points come first below.

## 2. What the best systems do (research summary)

- **Sending infrastructure.** Instantly, Smartlead and Belkins all use several secondary domains (for example
  aurenflow-mail.com). Each domain has 2–3 Google Workspace or Microsoft 365 mailboxes with SPF, DKIM and DMARC
  set up. Each mailbox gets weeks of warm-up and sends about 30–50 e-mails a day. Complaints stay under 0.3%, which
  is Google's limit for bulk senders since 2024. Free @gmail.com addresses are not used for cold e-mail.
- **Lead data.** Clay-style "waterfall enrichment" tries several sources one after another until it finds a
  verified address. The address is checked before sending, and the list is narrow: a defined kind of business, size
  and signal.
- **Writing.** The AI SDR products (11x "Alice", Artisan, and others) settled on a pipeline of specialised agents
  rather than one big prompt:
  1. a **researcher** reads the business's site;
  2. a **writer** drafts a short, specific e-mail;
  3. a **checker** rejects anything generic, false or spammy;
  4. a **reply agent** sorts the answers and drafts responses.

  11x's own write-ups say the single-agent version failed and the hierarchical multi-agent one worked.
- **What gets replies.** E-mails under 100 words with one specific observation about the business, one offer and a
  low-effort question. The robots already do this (the 11 Dec relaunch and the 17 Dec signal offers).

## 3. Built on the `aurenflow-three` branch (tested, not switched on)

- **Three robots on one code base.** Each has its own territory, mailboxes, memory and switch. They share Do Not
  Contact, and each checks the other robots' memories before any first e-mail (docs/THREE-ROBOTS.md).
- **Every kind of business on the map.** 30 kinds instead of 25, plus many more Overture Maps categories per
  kind:
  - New kinds: software/IT, engineering and business services, contractors and trades, moving/storage/rental,
    laundry and tailoring.
  - Measured on Austin's 91,786 contactable places: coverage went from **36% to 61%**.
  - The rest is mostly health care (still on hold), places that are not businesses (government, worship, schools,
    charities), and the kinds left out on purpose: suppliers, attractions, tobacco/vape, guns, pawn, payday loans
    and funeral homes. The owner can overrule any of these.
  - Each new kind has its own short wording and one offer.
- **No Android limits.** The laptop runs the lead search for each territory in turn. The per-city lead databases,
  Overture data and website checks run locally.
- **Stats file.** Each robot writes `data/stats.json` for the desktop widget.

## 4. Proposed next design (needs the owner's yes before any of it is built)

Each robot would run a pipeline of small agents. Every stage is a separate step with its own log, so a bad stage
can be switched off on its own:

1. **Finder** (exists). Overture Maps plus the lead finder, per territory city, all kinds.
2. **Researcher** (exists in part: the website signals). It reads the business's site and records 1–2 checkable
   facts: booking, chat, ads, opening hours, reviews. Nothing is claimed without a fact.
3. **Writer.** Today these are the fixed templates. **Owner's decision:** he chose AI for replies only. Letting a
   model write first e-mails (from the researcher's facts, inside the same 90-word, one-offer rules) is a change he
   has to approve.
4. **Checker** (exists: lint, verified address, the brakes). It would also reject an e-mail whose "what we saw"
   line has no matching signal.
5. **Reply agent** (exists: replies-only AI, waiting for `robots ai install`). It sorts answers and drafts replies
   for the owner to approve.

## 5. Decisions only the owner can make

1. **Deliverability (strongest recommendation).** Buy 1–2 secondary domains and move sending to Google Workspace
   mailboxes on them, with SPF, DKIM and DMARC, and a slow warm-up. This costs money every month. Without it, more
   leads and better wording are unlikely to change the 0-interested result.
2. **AI-written first e-mails** (section 4, step 3).
3. **Health care.** Does "drop it" mean the ~890 clinic conversations, or health care as a kind of business?
4. **AR and Indian clinics**, and **new services in the PDF**: still open.
5. **The excluded kinds** listed in section 3.

## Sources

These are mostly vendor publications. Read their numbers as indications, not facts.

- Instantly, Smartlead, Lemlist, Mailshake, Belkins: cold e-mail benchmark and deliverability guides (2025–2026).
- Google's bulk-sender requirements (SPF/DKIM/DMARC, spam rate under 0.3%).
- Clay: waterfall enrichment documentation.
- 11x engineering write-ups, via ZenML and Portkey case studies: the move from a single-agent to a multi-agent SDR.
