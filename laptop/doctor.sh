#!/usr/bin/env bash
# robots doctor: checks everything the robots need on the laptop and says what to change. Changes nothing itself.
set -uo pipefail
KIT="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
ROBOTS_DIR="${ROBOTS_DIR:-$HOME/robots}"
CONF_DIR="${ROBOTS_CONF_DIR:-$HOME/.config/robots}"
[ -f "$CONF_DIR/env" ] && { set -a; . "$CONF_DIR/env"; set +a; }
PP_HOME="${PP_HOME:-$HOME/.plant-parlour}"
SYSTEMCTL="${ROBOTS_SYSTEMCTL:-systemctl}"
problems=0
warnings=0

ok()   { printf '  \033[32mOK\033[0m    %s\n' "$*"; }
bad()  { printf '  \033[31mFIX\033[0m   %s\n' "$*"; problems=$((problems + 1)); }
hmm()  { printf '  \033[33mLOOK\033[0m  %s\n' "$*"; warnings=$((warnings + 1)); }
head_() { printf '\n\033[1m%s\033[0m\n' "$*"; }
on_wsl() { grep -qi microsoft /proc/version 2>/dev/null; }
win() { (cd /mnt/c 2>/dev/null && "$@" 2>/dev/null | tr -d '\r'); }     # a Windows command, from Ubuntu

head_ "Ubuntu and its services"
if [ "$(ps -p 1 -o comm= 2>/dev/null)" = systemd ]; then ok "the service manager (systemd) runs"
else bad "systemd is off: run  bash $KIT/install.sh  again (it switches it on)"; fi
if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" = yes ]; then ok "the robots run without an open window (linger)"
else bad "the robots stop when the window closes:  sudo loginctl enable-linger $USER"; fi

head_ "The robots"
CONF_DIR="${ROBOTS_CONF_DIR:-$HOME/.config/robots}"
for id in wr wr2 wr3 ar cg cgw pp; do
  case "$id" in
    wr) f=worldreach ;; wr2) f=worldreach-2 ;; wr3) f=worldreach-3 ;; ar) f=review-leads ;; cg) f=clinicgrowth ;;
    cgw) f=clinicgrowth-intl ;; pp) f=plant-parlour-v2 ;;
  esac
  dir="$ROBOTS_DIR/$f"
  case "$id" in wr2|wr3) [ -d "$dir/.git" ] || continue ;; esac          # made by  robots intl go
  if [ -f "$CONF_DIR/retired-$id" ]; then ok "$id: retired (replaced by Aurenflow International 2/3)"; continue; fi
  if [ ! -d "$dir/.git" ]; then bad "$id: not installed (bash $KIT/install.sh)"; continue; fi
  if [ "$id" = pp ]; then settings="$PP_HOME/settings.env"; status="$PP_HOME/status.json"
  else settings="$dir/settings.txt"; status="$dir/data/robot-status.json"; fi
  ver="$(git -C "$dir" rev-parse --short HEAD) on $(git -C "$dir" rev-parse --abbrev-ref HEAD)"
  if [ ! -f "$settings" ]; then hmm "$id ($ver): no settings yet (robots import)"; continue; fi
  if [ "$id" != pp ] && [ ! -f "$dir/data/outreach.sqlite" ] && [ -z "$(ls "$dir"/data/*.sqlite 2>/dev/null)" ]; then
    hmm "$id: no memory (data/*.sqlite): it would start from zero and could e-mail businesses again - robots import first"
  fi
  state="$("$SYSTEMCTL" --user is-active "robot-$id.service" 2>/dev/null | head -n 1)"
  enabled="$("$SYSTEMCTL" --user is-enabled "robot-$id.service" 2>/dev/null | head -n 1)"
  age="$(python3 - "$status" <<'EOF' 2>/dev/null
import json, sys, time
d = json.load(open(sys.argv[1]))
b = float(d.get("heartbeat") or (d.get("scheduler") or {}).get("heartbeat") or 0)
print(int(time.time() - b) if b else "")
EOF
)"
  if [ "$enabled" != enabled ]; then hmm "$id ($ver): switched off ($id on)"
  elif [ "$state" = active ] && [ -n "$age" ] && [ "$age" -lt 300 ]; then ok "$id ($ver): running, last sign of life ${age}s ago"
  else bad "$id ($ver): switched on but not running ($id log shows why)"; fi
done

head_ "Internet"
if getent hosts github.com >/dev/null 2>&1; then ok "internet names (DNS) work"; else bad "no internet names: check Wi-Fi or the cable"; fi
if timeout 6 bash -c ': </dev/tcp/smtp.gmail.com/587' 2>/dev/null; then ok "Gmail's sending server answers"
else bad "Gmail's sending server does not answer (port 587): no internet, or the network blocks it"; fi
if timeout 6 bash -c ': </dev/tcp/imap.gmail.com/993' 2>/dev/null; then ok "Gmail's inbox server answers (replies)"
else bad "Gmail's inbox server does not answer (port 993)"; fi
remote="$(curl -sI -m 8 https://www.google.com 2>/dev/null | tr -d '\r' | sed -n 's/^[Dd]ate: //p' | head -n 1)"
if [ -n "$remote" ]; then
  skew=$(( $(date +%s) - $(date -d "$remote" +%s 2>/dev/null || date +%s) ))
  if [ "${skew#-}" -le 120 ]; then ok "the clock is right (within ${skew#-}s)"
  else bad "the clock is ${skew}s off: the timetable would be wrong. In PowerShell:  wsl --shutdown , then open Ubuntu again"; fi
fi

head_ "Disk and memory"
free_gb=$(df -Pk "$HOME" | awk 'NR==2 {print int($4/1048576)}')
if [ "$free_gb" -ge 10 ]; then ok "${free_gb} GB free"; elif [ "$free_gb" -ge 3 ]; then hmm "only ${free_gb} GB free"; else bad "only ${free_gb} GB free: the robots' memory can't grow"; fi
mem_gb=$(awk '/MemTotal/ {print int($2/1048576)}' /proc/meminfo)
ok "Ubuntu may use ${mem_gb} GB of memory"

if on_wsl; then
  head_ "Windows (the laptop must not sleep while the robots work)"
  sb="$(win powercfg.exe /q SCHEME_CURRENT SUB_SLEEP STANDBYIDLE | grep -i 'AC Power Setting Index' | grep -o '0x[0-9a-f]*')"
  if [ "$sb" = 0x00000000 ]; then ok "plugged in, Windows never sleeps"
  elif [ -n "$sb" ]; then bad "Windows sleeps after $((sb)) seconds when plugged in: run laptop/windows/setup-windows.ps1 again (or Settings > System > Power > Sleep: Never)"
  else hmm "could not read Windows' sleep setting"; fi
  lid="$(win powercfg.exe /q SCHEME_CURRENT SUB_BUTTONS LIDACTION | grep -i 'AC Power Setting Index' | grep -o '0x[0-9a-f]*')"
  if [ "$lid" = 0x00000000 ]; then ok "closing the lid while plugged in does nothing"
  elif [ -n "$lid" ]; then hmm "closing the lid puts the laptop to sleep: keep it open, or run setup-windows.ps1 again"; fi
  if win schtasks.exe /Query /TN "Robots - keep Ubuntu running" >/dev/null; then ok "Windows keeps Ubuntu running after you sign in"
  else bad "the Windows task that keeps Ubuntu running is missing: run laptop/windows/setup-windows.ps1"; fi
  wslconfig="$(ls /mnt/c/Users/*/.wslconfig 2>/dev/null | head -n 1)"
  if [ -n "$wslconfig" ] && grep -qi '^vmIdleTimeout *= *-1' "$wslconfig"; then ok "Ubuntu is never shut down for being idle (.wslconfig)"
  else hmm "no vmIdleTimeout=-1 in .wslconfig: run setup-windows.ps1 again"; fi
  [ "$(win powershell.exe -NoProfile -Command '(Get-NetAdapter -Physical | Where-Object Status -eq Up | Select-Object -First 1).MediaType' | head -n 1)" = "802.3" ] \
    && ok "on a network cable" || hmm "on Wi-Fi: a cable to the router never drops at night (the tablet's old problem)"
fi

head_ "The AI helper (optional)"
if command -v ollama >/dev/null 2>&1; then
  if curl -fsS --noproxy '*' -m 3 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then ok "Ollama runs"
  else bad "Ollama is installed but not running:  sudo systemctl restart ollama"; fi
  model="${LOCAL_AI_MODEL:-qwen3:4b}"
  ollama list 2>/dev/null | grep -q "^$model" && ok "model $model downloaded" || hmm "model $model not downloaded: robots ai pull"
  if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then ok "graphics card: $(nvidia-smi -L | head -n 1 | sed 's/ (UUID.*//')"
  else hmm "the graphics card is not visible in Ubuntu (update the NVIDIA driver in Windows); the AI then runs slowly on the processor"; fi
  [ -n "${LOCAL_AI_URL:-}" ] && [ "${LOCAL_AI:-yes}" != no ] && ok "switched on for the robots" || hmm "switched off for the robots (robots ai on)"
else
  ok "not installed (robots ai install adds it; the robots work the same without it)"
fi

echo
echo "Reminder: the robots must be OFF on the tablet (two copies would e-mail the same businesses twice)."
if [ "$problems" -gt 0 ]; then printf '\033[31m%d thing(s) to fix\033[0m, %d to look at.\n' "$problems" "$warnings"; exit 1; fi
printf '\033[32mAll good\033[0m (%d thing(s) to look at).\n' "$warnings"
