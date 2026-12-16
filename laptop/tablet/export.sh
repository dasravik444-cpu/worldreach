#!/data/data/com.termux/files/usr/bin/bash
# Moving day, on the TABLET, in Termux (laptop/README.md, step 4). Paste:
#
#   curl -fsSL https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/tablet/export.sh | bash
#
# It switches each robot OFF on the tablet with its own command (wr off, ar off, cg off, cgw off, pp stop: they stay off,
# also after a restart of the tablet), waits until each has saved its work, and packs what each robot knows - its
# memory (which business got which e-mail, follow-ups, Do Not Contact, the warm-up), settings, Google key and PDFs - into
# ONE folder in the Download folder: robots-move-DATE. Copy that folder to the laptop's Downloads folder, then on the
# laptop:  robots import . Nothing is deleted on the tablet: to go back, type  wr on  (etc.) there - but never run the
# same robot on both.
#
# The folder holds your Gmail app passwords: copy it by USB cable or Quick Share only, never upload it anywhere, and
# delete it from the tablet once the laptop has imported it.
set -uo pipefail

OUT_BASE="${ROBOTS_EXPORT_DIR:-/sdcard/Download}"
STAMP="$(date +%Y%m%d-%H%M)"
OUT="$OUT_BASE/robots-move-$STAMP"
PDISTRO="${ROBOTS_PROOT:-proot-distro}"                 # tests replace it
WAIT_S="${ROBOTS_EXPORT_WAIT:-300}"

say()  { printf '\033[1;32m%s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*" >&2; }
die()  { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }

# id | Ubuntu (proot-distro) | the robot's folder in it | the command that switches it off
ROBOTS="wr|worldreach|/root/worldreach|wr off
ar|review-leads|/root/review-leads|ar off || robot off
cg|clinicgrowth|/root/clinicgrowth|cg off
cgw|clinicgrowth|/root/clinicgrowth-intl|cgw off"
EXCLUDES=(--exclude=./.git --exclude=./.venv --exclude='*/__pycache__' --exclude=./.pytest_cache --exclude=./.ruff_cache
          --exclude=./data/backups)

guest() { "$PDISTRO" login "$1" -- "${@:2}" </dev/null; }

# Seconds since the robot last reported in (0 = it stopped cleanly; empty = no status file).
beat_age() {
  local raw beat
  raw="$(guest "$1" cat "$2/data/robot-status.json" 2>/dev/null)" || return 0
  beat="$(grep -o '"heartbeat": *[0-9.]*' <<<"$raw" | head -n 1 | grep -o '[0-9]*' | head -n 1)"
  [ -n "$beat" ] || return 0
  if [ "$beat" = 0 ]; then echo 999999; else echo $(( $(date +%s) - beat )); fi
}

wait_stopped() {     # wait_stopped DISTRO DIR: until the robot's heartbeat is older than 3 minutes
  local age i
  for i in $(seq 1 $((WAIT_S / 10))); do
    age="$(beat_age "$1" "$2")"
    [ -z "$age" ] || [ "$age" -gt 180 ] && return 0
    [ "$i" = 1 ] && echo "    waiting for it to finish its current job..."
    sleep 10
  done
  return 1
}

export_one() {       # export_one ID DISTRO DIR OFFCMD
  local id="$1" distro="$2" dir="$3" off="$4"
  if ! guest "$distro" test -d "$dir/.git" 2>/dev/null; then
    warn "  $id: not on this tablet ($distro $dir) - skipped"; return 0
  fi
  echo "  $id: switching off ($off)..."
  bash -c "$off" </dev/null >/dev/null 2>&1 || warn "    ($off did not answer cleanly - checking that it stopped)"
  wait_stopped "$distro" "$dir" || die "  $id still runs after $((WAIT_S / 60)) minutes. Nothing was packed for it. Type  $off  and run this again."
  echo "  $id: packing..."
  guest "$distro" tar -C "$dir" "${EXCLUDES[@]}" -czf - . > "$OUT/$id.tar.gz" \
    || die "  $id: packing failed (is the storage full?). Nothing is lost: run this again."
  echo "  $id: $(du -h "$OUT/$id.tar.gz" | cut -f1)"
}

export_pp() {
  local data="${PP_HOME:-$HOME/.plant-parlour}" code="${PP_REPO:-$HOME/plant-parlour-v2}"
  if [ ! -d "$data" ]; then warn "  pp: not on this tablet ($data) - skipped"; return 0; fi
  echo "  pp: switching off (pp stop)..."
  bash -c "pp stop" </dev/null >/dev/null 2>&1 || warn "    (pp stop did not answer cleanly - checking that it stopped)"
  local i pid
  for i in $(seq 1 $((WAIT_S / 10))); do
    pid="$(cat "$data/scheduler.pid" 2>/dev/null)"
    [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null && break
    sleep 10
  done
  pid="$(cat "$data/scheduler.pid" 2>/dev/null)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then die "  pp still runs. Type  pp stop  and run this again."; fi
  echo "  pp: packing..."
  tar -C "$data" --exclude=./venv --exclude=./update --exclude=./backups --exclude='*/__pycache__' -czf "$OUT/pp-data.tar.gz" . \
    || die "  pp: packing failed (is the storage full?). Run this again."
  if [ -d "$code/.git" ]; then
    tar -C "$code" --exclude=./.git --exclude='*/__pycache__' --exclude=./.pytest_cache -czf "$OUT/pp-code.tar.gz" . || true
  fi
  echo "  pp: $(du -h "$OUT/pp-data.tar.gz" | cut -f1)"
}

main() {
  echo
  echo "This switches the robots OFF on this tablet and packs their memory for the laptop."
  echo "They stay off here. Type MOVE and press Enter to go on (anything else stops):"
  local answer=""
  read -r answer || true
  [ "$answer" = MOVE ] || die "Stopped: nothing was changed."
  [ -d "$OUT_BASE" ] || die "No Download folder at $OUT_BASE: type  termux-setup-storage , tap ALLOW, and run this again."
  mkdir -p "$OUT" || die "Could not write to $OUT_BASE."
  command -v "$PDISTRO" >/dev/null 2>&1 || warn "proot-distro is missing: only Plant Parlour's data can be packed."
  local id distro dir off
  while IFS='|' read -r id distro dir off; do export_one "$id" "$distro" "$dir" "$off"; done <<< "$ROBOTS"
  export_pp
  (cd "$OUT" && sha256sum ./*.tar.gz | sed 's| \./| |' > manifest.txt) || die "Could not write the checksums."
  printf 'moved to the laptop on %s (robots-move-%s)\n' "$(date '+%F %T')" "$STAMP" > "$HOME/.robots-moved-to-laptop"
  echo
  say "Done. The robots on this tablet are OFF and stay off."
  echo "Their memory is in:  Download/robots-move-$STAMP  ($(du -sh "$OUT" | cut -f1))"
  echo "Copy that whole folder into the laptop's Downloads folder (USB cable or Quick Share), then on the laptop type:"
  echo "    robots import"
  warn "It holds your Gmail app passwords: never upload it anywhere, and delete it here once the laptop has it."
}

if (exec </dev/tty) 2>/dev/null; then main "$@" </dev/tty; else main "$@"; fi
