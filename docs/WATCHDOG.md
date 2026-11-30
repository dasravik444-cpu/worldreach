# The watchdog: an e-mail when the robot stops

A robot that has stopped cannot tell you so: the tablet is off or asleep, Termux was swiped away, the internet is
gone. So the robot checks in with a free outside service, **healthchecks.io**, every 10 minutes (also during long
jobs). When the check-ins stop for longer than you allow, healthchecks.io e-mails you. A failed e-mail run or lead
search (a mailbox paused, a login refused, no connection to the mail server) is reported at once, with what went
wrong; the next good check-in marks it well again (you get an "up" e-mail).

## Set it up once (5 minutes, on the phone)

1. Open **healthchecks.io**, tap **Sign Up**, use your own e-mail address (the one you read on the phone).
2. In the project that opens, there is a check called "My First Check". Tap it, then **Edit** (or the
   name) and call it `WorldReach tablet`.
3. Tap **Change Schedule**: **Period 1 hour**, **Grace Time 1 hour**. Save. (You hear about a stop within about 2
   hours; shorter gives false alarms when the tablet's Wi-Fi drops for a moment.)
4. Copy the check's **ping URL** (it looks like `https://hc-ping.com/` followed by a long code).
5. On the tablet, in Termux:

       wr set HEARTBEAT_URL https://hc-ping.com/your-long-code
       wr check

   The last line of  wr check  should say `watchdog: healthchecks.io answered`.
6. Optional: under **Integrations** you can add the healthchecks.io phone app, Telegram or Signal, for a phone
   notification as well as the e-mail.

## When the alert comes

On the tablet:

    wr status

- `Robot: not running` - start it again with  `wr on` .
- Running, but a job "failed" - `wr log` shows the last lines; send a screenshot.
- Nothing works in Termux - restart the tablet; the robot starts by itself (Termux:Boot), then `wr status` .

`wr off` also stops the check-ins, so healthchecks.io will e-mail you then too: that is expected. Pause the check
on healthchecks.io if you switch the robot off on purpose for a while.
