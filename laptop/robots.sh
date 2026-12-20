#!/usr/bin/env bash
# The robots on the laptop: one script, called by six names (laptop/install.sh makes them):
#
#   robots                 all at once:  robots status | on | off | restart | doctor | import | ai | update | intl
#   wr wr2 wr3 ar cg cgw pp  one robot, with the same words as on the tablet:  wr status,  ar on,  cg log,  pp check ...
#
# wr2 and wr3 (Aurenflow International 2 and 3) exist once  robots intl go  has made them from the clinic robots cg and
# cgw, which are then retired (~/.config/robots/retired-cg): they stay off and leave the lists.
#
# Each robot runs as its own service (systemd, inside Windows' Ubuntu): it starts when the laptop starts, comes back by
# itself if it ever stops, and stays off after  X off  until  X on . Nothing here sends an e-mail by itself.
set -uo pipefail

SELF="$(readlink -f "${BASH_SOURCE[0]}")"
KIT="$(dirname "$SELF")"                                   # ~/robots/worldreach/laptop
ROBOTS_DIR="${ROBOTS_DIR:-$HOME/robots}"
CONF_DIR="${ROBOTS_CONF_DIR:-$HOME/.config/robots}"
ENV_FILE="$CONF_DIR/env"
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; fi
export ROBOT_HOST=laptop PYTHONUTF8=1
PP_HOME="${PP_HOME:-$HOME/.plant-parlour}"
SYSTEMCTL="${ROBOTS_SYSTEMCTL:-systemctl}"
KNOWN="wr wr2 wr3 ar cg cgw pp"
OLLAMA_URL="http://127.0.0.1:11434"

say()  { printf '\033[1;32m%s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*" >&2; }
die()  { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }

# robot ID: sets NAME REPO FOLDER KIND for one robot
robot() {
  case "$1" in
    wr)  NAME="WorldReach (Aurenflow International)"; REPO=worldreach;       FOLDER=worldreach;        KIND=runsh ;;
    wr2) NAME="Aurenflow International 2 (UK, IE)";   REPO=worldreach;       FOLDER=worldreach-2;      KIND=runsh ;;
    wr3) NAME="Aurenflow International 3 (US west)";  REPO=worldreach;       FOLDER=worldreach-3;      KIND=runsh ;;
    ar)  NAME="AR (Aurenflow India)";                REPO=review-leads;     FOLDER=review-leads;      KIND=ar ;;
    cg)  NAME="Clinic Growth India";                 REPO=clinic-growth;    FOLDER=clinicgrowth;      KIND=runsh ;;
    cgw) NAME="Clinic Growth World";                 REPO=clinic-growth;    FOLDER=clinicgrowth-intl; KIND=runsh ;;
    pp)  NAME="Plant Parlour";                       REPO=plant-parlour-v2; FOLDER=plant-parlour-v2;  KIND=pp ;;
    *)   return 1 ;;
  esac
  ID="$1"
  DIR="$ROBOTS_DIR/$FOLDER"
  UNIT="robot-$1.service"
}

retired() { [ -f "$CONF_DIR/retired-$1" ]; }

# The robots this laptop has: wr2/wr3 only once they exist, cg/cgw only until they are retired.
all_ids() {
  local id out=""
  for id in $KNOWN; do
    case "$id" in
      wr2|wr3) robot "$id"; [ -d "$DIR/.git" ] || continue ;;
      cg|cgw)  retired "$id" && continue ;;
    esac
    out="$out $id"
  done
  echo $out
}

unit_state() { "$SYSTEMCTL" --user is-active "$1" 2>/dev/null | head -n 1; }
unit_enabled() { "$SYSTEMCTL" --user is-enabled "$1" 2>/dev/null | head -n 1; }

# The robot's own heartbeat (seconds since it last reported in), from its status file; "" when there is none.
beat_age() {
  local f
  case "$1" in
    pp) f="$PP_HOME/status.json" ;;
    *)  robot "$1"; f="$DIR/data/robot-status.json" ;;
  esac
  [ -f "$f" ] || return 0
  python3 - "$f" <<'EOF' 2>/dev/null
import json, sys, time
d = json.load(open(sys.argv[1]))
beat = d.get("heartbeat") or (d.get("scheduler") or {}).get("heartbeat") or 0
print(int(time.time() - float(beat)) if float(beat) > 0 else "")
EOF
}

# One robot's command inside its folder, exactly as the tablet runs it inside Ubuntu.
inside() {
  case "$KIND" in
    pp) (cd "$DIR" && PP_HOME="$PP_HOME" ROBOT_BACKUP_DIR="${ROBOT_BACKUP_ROOT:+$ROBOT_BACKUP_ROOT/$ID}" \
           "$PP_HOME/venv/bin/python" -m leadgen tablet "$@") ;;
    *)  (cd "$DIR" && ROBOT_BACKUP_DIR="${ROBOT_BACKUP_ROOT:+$ROBOT_BACKUP_ROOT/$ID}" bash android/inside.sh "$@") ;;
  esac
}

installed() { [ -d "$DIR/.git" ] && { [ "$KIND" != pp ] || [ -x "$PP_HOME/venv/bin/python" ]; }; }

# Has this robot's memory and settings been brought over (or set up here)?
has_settings() {
  case "$KIND" in
    pp) [ -f "$PP_HOME/settings.env" ] ;;
    *)  [ -f "$DIR/settings.txt" ] ;;
  esac
}

switch_line() {
  local st en age
  st="$(unit_state "$UNIT")"; en="$(unit_enabled "$UNIT")"; age="$(beat_age "$ID")"
  if [ "$st" = active ] && [ -n "$age" ] && [ "$age" -lt 300 ]; then
    echo "Switch: ON - running (last sign of life ${age}s ago)"
  elif [ "$st" = active ] || [ "$st" = activating ]; then
    echo "Switch: ON - starting (if this stays, type  $ID log )"
  elif [ "$en" = enabled ]; then
    echo "Switch: ON but not running just now - it starts again by itself in a minute ($ID log shows why)"
  else
    echo "Switch: OFF ($ID on starts it)"
  fi
}

robot_on() {
  if retired "$ID"; then
    warn "$NAME was replaced by Aurenflow International 2/3 ($(cat "$CONF_DIR/retired-$ID")): it stays off."
    warn "(To use it again: rm $CONF_DIR/retired-$ID  - but never with the same mailboxes as wr2/wr3.)"
    return 1
  fi
  installed || die "$NAME is not installed on this laptop yet:  bash $KIT/install.sh"
  if [ -f "$CONF_DIR/moved-out" ]; then
    warn "The robots' memory is on the tablet now ($(cat "$CONF_DIR/moved-out")). Running them here as well would"
    warn "e-mail the same businesses twice. Bring it back first: on the tablet  .../export.sh , then here  robots import"
    return 1
  fi
  if ! has_settings; then
    warn "$NAME has no settings here yet. Bring everything over from the tablet first:  robots import"
    warn "(or set it up fresh:  $ID settings )"
    return 1
  fi
  "$SYSTEMCTL" --user enable --now "$UNIT" >/dev/null 2>&1 || "$SYSTEMCTL" --user enable --now "$UNIT" || return 1
  say "$NAME is on. It works by itself from now on, also after the laptop restarts ($ID status shows what it does)."
}

robot_off() {
  if [ "$(unit_state "$UNIT")" = active ]; then
    echo "Stopping $NAME - the job it is on saves its work first (up to 4 minutes)..."
  fi
  "$SYSTEMCTL" --user disable --now "$UNIT" >/dev/null 2>&1 || "$SYSTEMCTL" --user disable --now "$UNIT" || true
  say "$NAME is off. It stays off (also after a restart) until:  $ID on"
}

robot_log() {
  local n="${1:-40}"
  case "$KIND" in
    pp)
      local f="$PP_HOME/logs/$(TZ=Asia/Kolkata date +%F).log"
      [ -f "$f" ] || f="$(ls -1 "$PP_HOME"/logs/20*.log 2>/dev/null | tail -n 1)"
      if [ -n "$f" ] && [ -f "$f" ]; then tail -n "$n" "$f"; else echo "No log yet."; fi ;;
    *) inside robot log "$n" ;;
  esac
  echo "--- the service itself (journalctl --user -u $UNIT):"
  journalctl --user -u "$UNIT" -n 8 --no-pager -o cat 2>/dev/null || true
}

robot_update() {
  installed || die "$NAME is not installed on this laptop yet:  bash $KIT/install.sh"
  local before after branch
  before="$(git -C "$DIR" rev-parse --short HEAD)"
  if [ "$KIND" = pp ]; then
    inside update; local code=$?
    if [ "$code" = 10 ]; then "$SYSTEMCTL" --user try-restart "$UNIT"; say "Updated; Plant Parlour restarted."; return 0; fi
    return "$code"
  fi
  branch="$(git -C "$DIR" rev-parse --abbrev-ref HEAD)"
  git -C "$DIR" pull --ff-only --quiet || die "The update stopped (git pull) - check the internet and type  $ID update  again."
  after="$(git -C "$DIR" rev-parse --short HEAD)"
  if [ "$before" = "$after" ]; then echo "Already the newest version ($after, branch $branch)."; return 0; fi
  say "Updated $before -> $after (branch $branch)."
  if [ "$(unit_state "$UNIT")" = active ]; then
    echo "The robot takes the new version when its current job ends (it restarts by itself)."
  fi
}

whatsapp_note() {
  cat <<EOF
WhatsApp messages are still sent by hand, from your phone (WhatsApp Business), never by the laptop: WhatsApp bans
numbers that send automatically. Open the Google Sheet's "WhatsApp Queue" tab on your phone and tap each "Open Chat"
link: the message is typed for you, you press Send. (On the laptop:  $ID whatsapp list  shows what is waiting.)
EOF
}

one_robot() {
  ID="$1"; shift
  robot "$ID" || die "No robot called $ID."
  local cmd="${1:-status}"; [ $# -gt 0 ] && shift
  case "$cmd" in
    on|start)        robot_on ;;
    off|stop)        robot_off ;;
    restart)         robot_off >/dev/null; robot_on ;;
    status)          switch_line
                     if ! installed; then echo "Not installed on this laptop yet:  bash $KIT/install.sh"
                     elif ! has_settings; then echo "No settings here yet:  robots import  (from the tablet) or  $ID settings"
                     elif [ "$KIND" = pp ]; then inside status; else inside robot status; fi ;;
    log|logs)        robot_log "$@" ;;
    update)          robot_update ;;
    run)             if [ "$KIND" = pp ]; then inside run "$@"; else inside robot run "$@"; fi ;;
    mail)            inside robot mail ;;                         # AR: the 24-hour report to you now
    settings)        if [ "$KIND" = pp ]; then inside setup; else inside settings; fi ;;
    whatsapp)        if [ "${1:-}" = list ]; then inside whatsapp list 2>/dev/null || whatsapp_note; else whatsapp_note; fi ;;
    help|-h|--help)  robot_help ;;
    *)
      installed || die "$NAME is not installed on this laptop yet:  bash $KIT/install.sh"
      if [ "$KIND" = pp ]; then
        case "$cmd" in
          selftest|tests) inside record-tests ;;
          *)              inside "$cmd" "$@" ;;
        esac
      else
        inside "$cmd" "$@"
      fi ;;
  esac
}

robot_help() {
  cat <<EOF
$ID - $NAME, on the laptop. The same words as on the tablet:
  $ID              how it is doing (= $ID status)
  $ID on / $ID off  switch it on / off (it stays that way, also after a restart)
  $ID restart      off and on in one step
  $ID log [N]      the end of today's log
  $ID settings     its settings (passwords, Sheet, mailboxes)
  $ID check        test the settings, the Sheet and the mailboxes (sends nothing)
  $ID run JOB      one of its jobs now
  $ID update       the newest version
Everything else works as on the tablet ($ID report, $ID preview, $ID emails --dry-run, ...).
EOF
}

# ------------------------------------------------------------------ all robots
all_status() {
  local id st age en
  printf '%-5s %-38s %-9s %-14s %s\n' ROBOT NAME SWITCH RUNNING "LAST SIGN OF LIFE"
  for id in $ALL; do
    robot "$id"
    if ! installed; then printf '%-5s %-38s %s\n' "$id" "$NAME" "not installed"; continue; fi
    st="$(unit_state "$UNIT")"; en="$(unit_enabled "$UNIT")"; age="$(beat_age "$id")"
    printf '%-5s %-38s %-9s %-14s %s\n' "$id" "$NAME" "$([ "$en" = enabled ] && echo ON || echo OFF)" \
      "${st:-unknown}" "$([ -n "$age" ] && echo "${age}s ago" || echo -)"
  done
  if ai_up; then echo "AI helper: on ($(ai_model)) - it adds a suggested answer to your reply alerts"
  elif [ -n "${LOCAL_AI_URL:-}" ]; then echo "AI helper: switched on but Ollama is not answering (robots ai status)"
  else echo "AI helper: off (robots ai install)"; fi
}

pick() { if [ $# -eq 0 ]; then echo "$ALL"; else echo "$*"; fi; }

# ------------------------------------------------------------------ the laptop's AI (Ollama)
ai_model() { echo "${LOCAL_AI_MODEL:-qwen3:4b}"; }
ai_up() { curl -fsS --noproxy '*' -m 3 "$OLLAMA_URL/api/tags" >/dev/null 2>&1; }

set_env() {          # set_env KEY VALUE: in ~/.config/robots/env
  mkdir -p "$CONF_DIR"
  touch "$ENV_FILE"
  if grep -q "^$1=" "$ENV_FILE"; then
    python3 - "$ENV_FILE" "$1" "$2" <<'EOF'
import sys
path, key, value = sys.argv[1:4]
lines = open(path).read().splitlines()
open(path, "w").write("\n".join(f"{key}={value}" if l.startswith(key + "=") else l for l in lines) + "\n")
EOF
  else
    printf '%s=%s\n' "$1" "$2" >> "$ENV_FILE"
  fi
}

restart_running() {
  local id
  for id in $ALL; do
    robot "$id"
    [ "$(unit_state "$UNIT")" = active ] && "$SYSTEMCTL" --user restart "$UNIT"
  done
  return 0
}

ai() {
  local sub="${1:-status}"
  case "$sub" in
    install)
      if ! command -v ollama >/dev/null 2>&1; then
        say "Installing Ollama (free, runs the AI on the laptop's graphics card; about 1.5 GB)..."
        curl -fsSL https://ollama.com/install.sh | sh || die "Ollama did not install - check the internet and try again."
      fi
      for _ in $(seq 1 20); do ai_up && break; sleep 1; done
      ai_up || die "Ollama is installed but not answering. Try:  sudo systemctl restart ollama"
      ai pull && ai on && ai test ;;
    pull)
      say "Downloading the model $(ai_model) (about 2.5 GB, once)..."
      ollama pull "$(ai_model)" ;;
    on)
      set_env LOCAL_AI_URL "$OLLAMA_URL"; set_env LOCAL_AI yes
      restart_running
      say "AI helper on: reply alerts get a suggested answer (check it before you send it)." ;;
    off)
      set_env LOCAL_AI no
      restart_running
      say "AI helper off: the robots work exactly as before." ;;
    test)
      ai_up || die "Ollama is not answering (robots ai install)."
      local t0 t1
      t0=$(date +%s)
      LOCAL_AI_URL="$OLLAMA_URL" LOCAL_AI=yes python3 - "$KIT/../worldreach/outreach/localai.py" <<'EOF' || die "The test did not work."
import importlib.util, sys
spec = importlib.util.spec_from_file_location("localai", sys.argv[1])
localai = importlib.util.module_from_spec(spec)
spec.loader.exec_module(localai)
localai.reset()
h = localai.reply_help(business="Blue Lotus Cafe", our_business="Aurenflow", sender_name="Ravik",
                       their_text="Hi, sounds interesting. What exactly would you do for us and what does it cost?",
                       offer="more customers from online ads and automations", rules="Never quote a price.")
if not h:
    sys.exit("no answer from the AI")
print(localai.describe(h))
EOF
      t1=$(date +%s)
      say "The AI answered in $((t1 - t0)) seconds."
      if command -v nvidia-smi >/dev/null 2>&1; then
        nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader 2>/dev/null | sed 's/^/Graphics card: /'
      fi ;;
    status)
      if ! command -v ollama >/dev/null 2>&1; then echo "Ollama: not installed (robots ai install)"; return 0; fi
      if ai_up; then echo "Ollama: running"; else echo "Ollama: installed, NOT running (sudo systemctl start ollama)"; fi
      echo "Model: $(ai_model)$(ollama list 2>/dev/null | grep -q "^$(ai_model)" && echo ' (downloaded)' || echo ' (not downloaded: robots ai pull)')"
      echo "Switch: $([ "${LOCAL_AI:-yes}" != no ] && [ -n "${LOCAL_AI_URL:-}" ] && echo on || echo off)" ;;
    *) die "robots ai install | status | test | on | off | pull" ;;
  esac
}

# ------------------------------------------------------------------ to the tablet and back
MOVED="$CONF_DIR/moved-out"          # the robots' memory went to the tablet: the laptop's robots stay off

export_all() {
  local downloads="${DOWNLOAD_DIR:-$HOME/Downloads}" stamp out id ans
  stamp="$(date +%Y%m%d-%H%M)"; out="$downloads/robots-move-$stamp"
  echo "This switches the robots OFF on the laptop and packs their memory for the tablet (the backup device)."
  echo "They stay off here until you bring them back with  robots import . Type MOVE and press Enter to go on:"
  read -r ans || true
  [ "$ans" = MOVE ] || die "Stopped: nothing was changed."
  mkdir -p "$out" || die "Could not write to $downloads."
  for id in $ALL; do
    robot "$id"
    installed || continue
    if [ "$(unit_state "$UNIT")" = active ] || [ "$(unit_enabled "$UNIT")" = enabled ]; then
      echo "  $id: switching off..."; robot_off >/dev/null
    fi
    echo "  $id: packing..."
    if [ "$KIND" = pp ]; then
      tar -C "$PP_HOME" --exclude=./venv --exclude=./update --exclude=./backups --exclude='*/__pycache__' \
        -czf "$out/pp-data.tar.gz" . || die "  pp: packing failed (is the disk full?)"
      tar -C "$DIR" --exclude=./.git --exclude='*/__pycache__' --exclude=./.pytest_cache -czf "$out/pp-code.tar.gz" . || true
    else
      tar -C "$DIR" --exclude=./.git --exclude=./.venv --exclude='*/__pycache__' --exclude=./.pytest_cache \
        --exclude=./.ruff_cache --exclude=./data/backups -czf "$out/$id.tar.gz" . || die "  $id: packing failed (is the disk full?)"
    fi
  done
  (cd "$out" && sha256sum ./*.tar.gz | sed 's| \./| |' > manifest.txt) || die "Could not write the checksums."
  mkdir -p "$CONF_DIR"; printf 'moved to the tablet on %s (robots-move-%s)\n' "$(date '+%F %T')" "$stamp" > "$MOVED"
  say "Done. The robots on the laptop are OFF and stay off."
  echo "Their memory is in your Downloads folder: robots-move-$stamp ($(du -sh "$out" | cut -f1))."
  echo "Copy that folder into the tablet's Download folder (USB cable or Quick Share), then in Termux on the tablet:"
  echo "    curl -fsSL https://raw.githubusercontent.com/dasravik444-cpu/worldreach/${ROBOTS_KIT_BRANCH:-laptop}/laptop/tablet/import.sh | bash"
  warn "It holds your Gmail app passwords: never upload it anywhere; delete it on the laptop once the tablet has it."
}

# ------------------------------------------------------------------ main
ALL="$(all_ids)"
me="$(basename "$0")"
case "$me" in
  wr|wr2|wr3|ar|cg|cgw|pp) one_robot "$me" "$@"; exit $? ;;
esac

cmd="${1:-status}"; [ $# -gt 0 ] && shift
case "$cmd" in
  status)   all_status ;;
  on)       for id in $(pick "$@"); do one_robot "$id" on; done ;;
  off)      for id in $(pick "$@"); do one_robot "$id" off; done ;;
  restart)  for id in $(pick "$@"); do one_robot "$id" restart; done ;;
  update)   for id in $(pick "$@"); do echo "== $id"; one_robot "$id" update; done ;;
  doctor)   exec bash "$KIT/doctor.sh" "$@" ;;
  import)   python3 "$KIT/import_tablet.py" "$@" && rm -f "$CONF_DIR/moved-out" ;;
  export)   export_all ;;
  ai)       ai "$@" ;;
  intl)     python3 "$KIT/intl.py" "$@" ;;
  stats)    for id in $ALL; do robot "$id"; f="$DIR/data/stats.json"; [ "$KIND" = runsh ] && [ -f "$f" ] && echo "$f"; done ;;
  net)      python3 "$KIT/netwatch.py" show ;;
  wr|wr2|wr3|ar|cg|cgw|pp) one_robot "$cmd" "$@" ;;
  help|-h|--help)
    cat <<EOF
robots - your outreach robots on this laptop ($(echo $ALL | wc -w)):
  robots              how each one is doing
  robots on / off     switch all on / off (or some:  robots on wr cg )
  robots restart      off and on again
  robots doctor       checks the laptop: services, internet, sleep settings, disk, the AI
  robots import       bring the robots' memory and settings over from the tablet
  robots export       the other way: switch them off here and pack them for the tablet (when you travel)
  robots update       the newest version of every robot
  robots ai install   the free AI helper (Ollama) on the graphics card;  robots ai status | test | on | off
  robots intl         the plan that turns cg/cgw into Aurenflow International 2/3 ( robots intl go  does it)
  robots stats        where each robot's numbers file is (data/stats.json, for the desktop widget)
  robots net          the internet connection: drops today and the last changes (the connection watch)
One robot:  $ALL  - with the same words as on the tablet ( wr help ).
EOF
    ;;
  *) die "Unknown: robots $cmd  (robots help)" ;;
esac
