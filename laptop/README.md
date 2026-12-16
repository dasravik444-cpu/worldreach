# The robots on the laptop

From now on the five outreach robots run on the laptop (HP Victus): **AR**, **WorldReach (wr)**, **Clinic Growth
India (cg)**, **Clinic Growth World (cgw)** and **Plant Parlour (pp)**. The tablet stays as the backup for days
without the laptop. Only ONE device runs them at a time: two would e-mail the same businesses twice.

On the laptop they run in Ubuntu inside Windows (WSL2), each as its own service: they start when you sign in to
Windows, come back by themselves if they ever stop, and nothing like Android closing Termux can happen. A network
cable to the router means no Wi-Fi drops at night. All of it is free.

The commands are the same as on the tablet, typed in the **Ubuntu** window: `wr status`, `ar on`, `cg log`,
`pp check` ... and one more for all five at once: `robots`.

---

## Saturday: moving in (about 1 hour, most of it waiting)

### 1. Windows first (10-30 minutes)
1. Plug the laptop in. Sign in to Windows and let **Windows Update** finish (Settings > Windows Update), restarting
   if it asks. This also brings the NVIDIA driver the AI helper needs.
2. Plug in a **network cable** from the router if you can (the tablet's Wi-Fi dropped every night).

### 2. Ubuntu inside Windows (10 minutes, one restart)
Start menu > type `PowerShell` > right-click **Windows PowerShell** > **Run as administrator**. Paste these three
lines:

```
Set-ExecutionPolicy -Scope Process Bypass -Force
irm https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/windows/setup-windows.ps1 -OutFile $env:TEMP\setup-windows.ps1
& $env:TEMP\setup-windows.ps1
```

It asks before each change (press Enter for yes). The first time it installs Ubuntu and asks you to **restart
Windows**. After the restart an Ubuntu window opens and asks for a **user name and password**: pick a short name
(for example `ravik`) and a password you will remember; they are only for Ubuntu. Then run the same three lines
again: it sets the rest (Ubuntu stays on, starts when you sign in, and the laptop never sleeps while plugged in).

### 3. The robots (15-20 minutes)
Start menu > **Ubuntu 24.04**. Paste:

```
curl -fsSL https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/install.sh | bash
```

It asks for the Ubuntu password once. It downloads the five robots, installs what they need and checks them. It
switches nothing on and sends nothing. Then close the Ubuntu window and open it again (so the new commands work).

### 4. Switch the robots off on the tablet and pack their memory (5-10 minutes)
On the **tablet**, open Termux and paste:

```
curl -fsSL https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/tablet/export.sh | bash
```

Type `MOVE` when it asks. It switches each robot off (they stay off there), waits until each has saved its work and
puts everything they know - which business got which e-mail, follow-ups, the Do Not Contact list, the warm-up,
settings, Google keys, your PDFs - into one folder in the tablet's **Download** folder: `robots-move-DATE`.

### 5. Copy that folder to the laptop
Connect the tablet to the laptop with a **USB cable** (on the tablet choose "File transfer"), open the tablet in
Windows' File Explorer, and copy the whole `robots-move-...` folder from its `Download` folder into the laptop's
**Downloads** folder. (Quick Share works too.) The folder holds your Gmail app passwords: never upload it anywhere.

### 6. Bring it in and switch on (5 minutes)
In the Ubuntu window:

```
robots import
robots doctor
```

`robots import` puts each robot's memory and settings in place and deletes the folder from Downloads afterwards.
`robots doctor` checks the laptop and says what to fix, if anything. Then test each robot's Gmail and Google Sheet
(this sends nothing):

```
wr check
ar check
cg check
cgw check
pp check
```

If all look right:

```
robots on
robots
```

`robots` shows all five: each should say `ON` and `active`, with a last sign of life a few seconds ago.
Delete the `robots-move-...` folder on the tablet too.

### 7. The AI helper (optional, 10 minutes)
```
robots ai install
```

It installs Ollama (free) and a small AI model (Qwen3, 4B) that runs on the laptop's graphics card. From then on,
when a business answers, your alert e-mail also says how the answer reads ("asks a question - wants the price") and
suggests a reply you can check, change and send. It never sends anything itself, never changes what the robot
decided, and never puts prices, links or phone numbers in a suggestion. `robots ai off` switches it off again; the
robots work exactly the same without it.

---

## Every day
- Keep the laptop **plugged in**. Closing the lid is fine; it does not sleep while plugged in.
- After Windows restarts (updates do that sometimes), **sign in**: the robots start by themselves then.
- `robots` shows how all five are doing; `wr status`, `ar`, `cg log` ... work as on the tablet.
- The morning e-mails, the reply alerts and the "it had stopped for a while" e-mails come as before.
- WhatsApp messages are still sent by hand from your phone (the Sheet's WhatsApp Queue tab, "Open Chat").

## When you take the laptop away: the tablet takes over
1. On the laptop, in Ubuntu: `robots export` (type `MOVE`). The robots stop on the laptop and stay off.
2. Copy the new `robots-move-...` folder from the laptop's Downloads to the tablet's Download folder (USB cable).
3. On the tablet, in Termux:
   ```
   curl -fsSL https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/tablet/import.sh | bash
   ```
   Type `MOVE`. It brings each robot on the tablet to its newest version and puts the laptop's memory in place.
4. On the tablet: `wr on`, `ar on`, `cg on`, `cgw on`, `pp start`.

**Back to the laptop:** on the tablet run the export (step 4 of Saturday), copy the folder to the laptop, then
`robots import` and `robots on` on the laptop. The laptop refuses `robots on` while the memory is on the tablet.

## If something is wrong
- `robots doctor` - checks the services, the internet, Gmail's servers, the clock, the sleep settings, the disk, the AI.
- `wr log` (or `ar log`, `cg log` ...) - what the robot did and why something failed.
- `wr off` then `wr on` - starts it fresh.
- Nothing works on the laptop and you need the robots today: make sure they are off on the laptop (`robots off`),
  then use "When you take the laptop away" above.

## What is where (for Claude)
- Code: `~/robots/worldreach`, `~/robots/review-leads`, `~/robots/clinicgrowth`, `~/robots/clinicgrowth-intl`,
  `~/robots/plant-parlour-v2` (git clones, branch `laptop` until merged into each repository's main branch; the
  robots update themselves from it every morning, as on the tablet). Plant Parlour's data: `~/.plant-parlour`.
- Services: `systemctl --user status robot-wr` (robot-ar, robot-cg, robot-cgw, robot-pp); unit files in
  `~/.config/systemd/user`, written by `laptop/install.sh` (run it again any time: it keeps memory and settings).
- Laptop settings: `~/.config/robots/env` (Downloads folder, backup folder, the AI). Second daily backup of every
  robot's memory: `C:\RobotBackups` (never with passwords).
- Windows side: `.wslconfig` (vmIdleTimeout=-1), the scheduled task "Robots - keep Ubuntu running", power settings
  (plugged in: never sleep, lid does nothing).
- The AI: Ollama service on 127.0.0.1:11434, model `qwen3:4b`, used only by `outreach/localai.py` in each robot,
  and only when `LOCAL_AI_URL` is set.
