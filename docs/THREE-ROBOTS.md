# Aurenflow International 1, 2 and 3

Your decision of 19 December 2026: the two clinic robots become two more Aurenflow International robots. All three send
the Aurenflow PDF, to every kind of business, each in its own part of the world:

| Robot | Command | Folder | Writes first e-mails to | Mailboxes |
|---|---|---|---|---|
| Aurenflow International 1 | `wr` | ~/robots/worldreach | US Eastern time: New York, Boston, Philadelphia, Washington, Atlanta, Miami, Orlando, Tampa, Charlotte, Raleigh, Columbus, Indianapolis | WorldReach's two |
| Aurenflow International 2 | `wr2` | ~/robots/worldreach-2 | UK and Ireland (it takes over the UK and Irish businesses WorldReach found and has not written to) | the two from `cg` |
| Aurenflow International 3 | `wr3` | ~/robots/worldreach-3 | the rest of the US: Austin, Nashville, Dallas, Houston, Chicago, Denver, Phoenix, Los Angeles, Seattle and more | the two from `cgw` |

Not Canada, Australia or New Zealand: their laws forbid e-mailing addresses collected by software.

## What stays the same
- Each mailbox keeps its warm-up step, its daily limit, its pauses and its brakes exactly as they are now.
- Follow-ups and replies stay with the robot that wrote first. WorldReach finishes its open conversations in the UK,
  Ireland, Austin and Nashville; only NEW first e-mails there come from wr2 and wr3.
- AR (India) and Plant Parlour are not touched.

## What is new
- **One Google Sheet**: WorldReach's. The lead tabs ("Leads US", "Leads UK", "Leads IE") and "Do Not Contact" are
  shared; each robot has its own Outreach, Replies, Dashboard, WhatsApp Queue and Outreach Report tabs - wr2's end in
  "(Intl 2)", wr3's in "(Intl 3)".
- **No business gets two pitches**: before every first e-mail a robot looks into the other robots' memories (also the
  old clinic robots'). A business, address or company another robot wrote to - or that said no, or bounced - is
  skipped.
- **The numbers file** for your desktop widget: `data/stats.json` in each robot's folder ( `robots stats` lists them),
  rewritten after every e-mail run and every 15 minutes: e-mails sent, businesses written to, replies, interested,
  clients closed - each for the last 24 hours and in total. A client counts as closed when you type **Customer**,
  **Client**, **Signed**, **Won** or **Closed** in the Status cell of that business in the Sheet.
- Your morning summary and reply alerts say which robot they come from.

## The switch (only after your yes)
Type these in the Ubuntu window, one at a time:

```
robots intl
```
shows exactly what will be done and changes nothing.

```
robots intl go
```
does it: makes wr2 from cgw and wr3 from cg (their mailboxes), gives WorldReach its US East cities, and switches cg and cgw off for
good (their folders and memory stay).

```
wr2 check
wr3 check
```
test the mailboxes and the Sheet (they send nothing).

```
robots on
robots
```
switches everything on and shows all of them: wr, wr2, wr3, ar and pp should say ON and active.

## The overview PDF
All three send the same PDF (your own copy, with your phone). Theirs is edition INT-2026-12b; the newest is
INT-2026-12d. Save the new PDF into Downloads, then:

```
wr pdf
wr2 pdf
wr3 pdf
```
