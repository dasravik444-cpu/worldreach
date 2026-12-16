#!/data/data/com.termux/files/usr/bin/bash
# Back to the TABLET (the backup device), when you take the laptop away: first on the laptop  robots export , copy the
# folder robots-move-DATE it made into the tablet's Download folder, then here in Termux:
#
#   curl -fsSL https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/tablet/import.sh | bash
#
# It brings each robot to its newest version (wr update ...), checks that it is off, and puts the laptop's memory,
# settings and keys into the robot's folder - only the robot's own files, never code. Files the tablet had before are
# kept in ~/.robots-import-backup. Then you switch them on here:  wr on  ar on  cg on  cgw on  pp start
set -uo pipefail

IN_BASE="${ROBOTS_EXPORT_DIR:-/sdcard/Download}"
PDISTRO="${ROBOTS_PROOT:-proot-distro}"
KIT_URL="${ROBOTS_KIT_URL:-https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop}"
say()  { printf '\033[1;32m%s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*" >&2; }
die()  { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }

# id | Ubuntu | the robot's folder | update command | off command
ROBOTS="wr|worldreach|/root/worldreach|wr update|wr off
ar|review-leads|/root/review-leads|ar update|ar off || robot off
cg|clinicgrowth|/root/clinicgrowth|cg update|cg off
cgw|clinicgrowth|/root/clinicgrowth-intl|cgw update|cgw off"

alive() {            # the robot reported in during the last 3 minutes
  local raw beat
  raw="$("$PDISTRO" login "$1" -- cat "$2/data/robot-status.json" </dev/null 2>/dev/null)" || return 1
  beat="$(grep -o '"heartbeat": *[0-9.]*' <<<"$raw" | head -n 1 | grep -o '[0-9]*' | head -n 1)"
  [ -n "$beat" ] && [ "$beat" != 0 ] && [ "$beat" -gt $(( $(date +%s) - 180 )) ]
}

main() {
  local bundle importer id distro dir upd off failed=""
  bundle="$(ls -dt "$IN_BASE"/robots-move-*/ 2>/dev/null | head -n 1)"; bundle="${bundle%/}"
  [ -n "$bundle" ] && [ -f "$bundle/manifest.txt" ] || die "No robots-move-... folder in $IN_BASE. On the laptop type  robots export  and copy its folder here."
  echo "Bringing the robots back onto this tablet from $(basename "$bundle")."
  echo "On the laptop they must be OFF (robots export did that). Type MOVE and press Enter to go on:"
  local answer=""; read -r answer || true
  [ "$answer" = MOVE ] || die "Stopped: nothing was changed."
  importer="${TMPDIR:-${PREFIX:-}/tmp}/robots-import.py"
  if [ -n "${ROBOTS_IMPORTER:-}" ]; then cp "$ROBOTS_IMPORTER" "$importer"
  else curl -fsSL --retry 5 "$KIT_URL/import_tablet.py" -o "$importer" || die "Could not download the import step: check the internet."; fi
  while IFS='|' read -r id distro dir upd off; do
    [ -f "$bundle/$id.tar.gz" ] || continue
    if ! "$PDISTRO" login "$distro" -- test -d "$dir/.git" </dev/null 2>/dev/null; then warn "  $id: not on this tablet - skipped"; failed="$failed $id"; continue; fi
    bash -c "$off" </dev/null >/dev/null 2>&1 || true
    if alive "$distro" "$dir"; then warn "  $id is still running: type  $off  and run this again"; failed="$failed $id"; continue; fi
    echo "  $id: newest version first ($upd)..."
    bash -c "$upd" </dev/null >/dev/null 2>&1 || warn "    (the update did not work - carrying on with the version it has)"
    "$PDISTRO" login "$distro" -- env ROBOTS_DIR=/root python3 - "$bundle" --only "$id" --keep --tablet < "$importer" \
      || { warn "  $id: the import did not work"; failed="$failed $id"; }
  done <<< "$ROBOTS"
  if [ -f "$bundle/pp-data.tar.gz" ]; then
    bash -c "pp stop" </dev/null >/dev/null 2>&1 || true
    bash -c "pp update" </dev/null >/dev/null 2>&1 || true
    "$PDISTRO" login "${PP_CONTAINER:-pp-ubuntu}" --shared-home -- env ROBOTS_DIR=/root PP_HOME=/root/.plant-parlour \
      python3 - "$bundle" --only pp --keep --tablet < "$importer" || { warn "  pp: the import did not work"; failed="$failed pp"; }
  fi
  rm -f "$importer" "$HOME/.robots-moved-to-laptop"
  echo
  if [ -n "$failed" ]; then
    warn "Not brought over:$failed. The folder is kept; fix what is said above and run this again."
    exit 1
  fi
  rm -rf "$bundle"
  say "Done. The robots' memory is on the tablet again; the folder (with your passwords) is deleted."
  echo "Switch them on here:   wr on    ar on    cg on    cgw on    pp start"
  echo "(On the laptop they stay off. To move back there later: the tablet's export.sh, then  robots import  on the laptop.)"
}

if (exec </dev/tty) 2>/dev/null; then main "$@" </dev/tty; else main "$@"; fi
