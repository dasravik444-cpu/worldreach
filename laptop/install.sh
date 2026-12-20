#!/usr/bin/env bash
# The five outreach robots on the laptop, in one step. Run it in the Ubuntu window (Windows' Ubuntu, WSL), as your
# own Ubuntu user, after laptop/windows/setup-windows.ps1 (laptop/README.md, step 3):
#
#   curl -fsSL https://raw.githubusercontent.com/dasravik444-cpu/worldreach/laptop/laptop/install.sh | bash
#
# It installs what Ubuntu needs, the five robots (each in its own folder under ~/robots, as on the tablet), their
# Python packages, one service per robot (they restart by themselves and survive a restart of the laptop) and the
# commands  robots  wr  ar  cg  cgw  pp . Safe to run again: finished steps are skipped, and the robots' memory and
# settings are never touched. It switches NO robot on and sends nothing: that comes after  robots import .
set -uo pipefail

GITHUB="${ROBOTS_GIT_BASE:-https://github.com/dasravik444-cpu}"
BRANCH="${ROBOTS_BRANCH:-laptop}"                 # the branch the robots follow (main once the laptop work is merged)
PP_BRANCH="${ROBOTS_PP_BRANCH:-$BRANCH}"          # Plant Parlour's (its default branch has another name)
ROBOTS_DIR="${ROBOTS_DIR:-$HOME/robots}"
CONF_DIR="${ROBOTS_CONF_DIR:-$HOME/.config/robots}"
UNIT_DIR="${ROBOTS_UNIT_DIR:-$HOME/.config/systemd/user}"
BIN="${ROBOTS_BIN:-$HOME/.local/bin}"
PP_HOME="${PP_HOME:-$HOME/.plant-parlour}"
SKIP_SYSTEM="${ROBOTS_SKIP_SYSTEM:-0}"            # tests: no apt, sudo, systemd checks or linger
SKIP_PIP="${ROBOTS_SKIP_PIP:-0}"                  # tests: no Python packages
SYSTEMCTL="${ROBOTS_SYSTEMCTL:-systemctl}"
PACKAGES="python3 python3-venv python3-pip git nano curl ca-certificates sqlite3 tzdata unzip zstd pciutils"

STEP=0
step() { STEP=$((STEP + 1)); printf '\n\033[1;36m[%d/8] %s\033[0m\n' "$STEP" "$*"; }
say()  { printf '\033[1;32m%s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*" >&2; }
die()  { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }
retry() { local n="$1" i; shift; for i in $(seq 1 "$n"); do "$@" && return 0; [ "$i" -lt "$n" ] && sleep 10; done; return 1; }

# id | repository | folder in ~/robots | kind
# wr2 and wr3 (Aurenflow International 2 and 3) are made by  robots intl go  (laptop/intl.py); this script only
# keeps them up to date once their folders exist.
ROBOTS="wr|worldreach|worldreach|runsh
wr2|worldreach|worldreach-2|runsh
wr3|worldreach|worldreach-3|runsh
ar|review-leads|review-leads|ar
cg|clinic-growth|clinicgrowth|runsh
cgw|clinic-growth|clinicgrowth-intl|runsh
pp|plant-parlour-v2|plant-parlour-v2|pp"

on_wsl() { grep -qi microsoft /proc/version 2>/dev/null; }

windows_home() {      # the Windows user's folder, seen from Ubuntu (/mnt/c/Users/NAME), or "" when not on Windows
  on_wsl || return 0
  local p=""
  if command -v cmd.exe >/dev/null 2>&1; then
    p="$(cd /mnt/c 2>/dev/null && cmd.exe /c 'echo %USERPROFILE%' 2>/dev/null | tr -d '\r')"
    [ -n "$p" ] && command -v wslpath >/dev/null 2>&1 && p="$(wslpath -u "$p" 2>/dev/null)"
  fi
  if [ -z "$p" ] || [ ! -d "$p" ]; then
    p="$(ls -d /mnt/c/Users/*/Downloads 2>/dev/null | grep -v -e '/Public/' -e '/Default' -e '/All Users/' | head -n 1)"
    p="${p%/Downloads}"
  fi
  [ -d "$p" ] && echo "$p"
}

# ------------------------------------------------------------------------------------------------------------
checks() {
  [ "$(id -u)" != 0 ] || [ "$SKIP_SYSTEM" = 1 ] || die "Please run this as your own Ubuntu user, not as root (open the Ubuntu window and paste the line there)."
  command -v curl >/dev/null 2>&1 || [ "$SKIP_SYSTEM" = 1 ] || die "curl is missing: sudo apt-get install -y curl"
  if [ "$SKIP_SYSTEM" != 1 ] && ! grep -qi ubuntu /etc/os-release 2>/dev/null; then
    warn "This is not Ubuntu ($(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown}")): it may still work."
  fi
}

system_packages() {
  step "What Ubuntu needs (Python, git...)"
  if [ "$SKIP_SYSTEM" = 1 ]; then echo "  (skipped)"; return 0; fi
  # shellcheck disable=SC2086
  if dpkg -s $PACKAGES >/dev/null 2>&1; then echo "  already there"; return 0; fi
  echo "  Ubuntu asks for your Ubuntu password (the one you chose when Ubuntu was installed)."
  sudo env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=5 update -q || warn "  (some package lists did not load: carrying on)"
  # shellcheck disable=SC2086
  sudo env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=5 install -y -q --no-install-recommends $PACKAGES \
    || die "Could not install the packages. Check the internet and paste the line again."
}

services_ready() {
  step "Services: the robots start with the laptop and restart by themselves"
  if [ "$SKIP_SYSTEM" = 1 ]; then echo "  (skipped)"; return 0; fi
  if [ "$(ps -p 1 -o comm= 2>/dev/null)" != systemd ]; then
    if on_wsl; then
      warn "  Ubuntu's service manager (systemd) is off. Switching it on..."
      printf '[boot]\nsystemd=true\n' | sudo tee -a /etc/wsl.conf >/dev/null
      die "Now close this window, open Windows PowerShell and type:   wsl --shutdown
Then open Ubuntu again and paste the same line once more: it carries on from here."
    fi
    die "This Linux does not run systemd, which the robots need to keep running."
  fi
  # linger: the robots run from the moment the laptop starts, also when no Ubuntu window is open
  if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]; then
    sudo loginctl enable-linger "$USER" || die "Could not let the robots run without an open window (loginctl enable-linger)."
  fi
  "$SYSTEMCTL" --user daemon-reload >/dev/null 2>&1 || die "The service manager for your user does not answer. Close Ubuntu, type  wsl --shutdown  in PowerShell, open Ubuntu and paste the line again."
  echo "  ok"
}

# ------------------------------------------------------------------------------------------------------------
clone_one() {        # clone_one REPO FOLDER BRANCH
  local repo="$1" dir="$ROBOTS_DIR/$2" branch="$3"
  if [ -d "$dir/.git" ]; then
    retry 3 git -C "$dir" fetch -q origin || { warn "  $2: could not reach GitHub, keeping the version it has"; return 0; }
    if [ "$(git -C "$dir" rev-parse --abbrev-ref HEAD)" != "$branch" ]; then
      if [ -n "$(git -C "$dir" status --porcelain --untracked-files=no)" ]; then
        warn "  $2: has changes of its own, left on $(git -C "$dir" rev-parse --abbrev-ref HEAD)"; return 0
      fi
      git -C "$dir" checkout -q -B "$branch" "origin/$branch" || die "  $2: there is no branch $branch on GitHub"
      git -C "$dir" branch -q --set-upstream-to="origin/$branch" "$branch"
    else
      git -C "$dir" pull -q --ff-only || warn "  $2: could not update (it has changes of its own): kept as it is"
    fi
  else
    retry 3 git clone -q -b "$branch" "$GITHUB/$repo" "$dir" || die "Could not download $repo from GitHub. Check the internet and paste the line again."
  fi
  echo "  $2: $(git -C "$dir" rev-parse --short HEAD) (branch $branch)"
}

code() {
  step "The robots' code (from GitHub, into ~/robots)"
  mkdir -p "$ROBOTS_DIR"
  local id repo folder kind
  while IFS='|' read -r id repo folder kind; do
    case "$id" in wr2|wr3) [ -d "$ROBOTS_DIR/$folder/.git" ] || continue ;; esac     # made by  robots intl go
    if [ "$id" = pp ]; then clone_one "$repo" "$folder" "$PP_BRANCH"; else clone_one "$repo" "$folder" "$BRANCH"; fi
  done <<< "$ROBOTS"
}

venv_for() {         # venv_for DIR EXTRA...: what run.sh would install, made here once (run.sh then finds it ready)
  local dir="$1"; shift
  if cmp -s "$dir/requirements.txt" "$dir/.venv/.installed"; then echo "  $(basename "$dir"): ready"; return 0; fi
  echo "  $(basename "$dir"): installing (a few minutes)..."
  python3 -m venv "$dir/.venv" || die "Could not make a Python environment in $dir (sudo apt-get install -y python3-venv)"
  "$dir/.venv/bin/python" -m pip install -q --disable-pip-version-check --upgrade pip >/dev/null || true
  retry 3 "$dir/.venv/bin/python" -m pip install -q --disable-pip-version-check -r "$dir/requirements.txt" "$@" \
    || die "Could not install $(basename "$dir")'s Python packages. Check the internet and paste the line again."
  cp "$dir/requirements.txt" "$dir/.venv/.installed"
}

new_venvs() {         # Aurenflow International 2 and 3, once  robots intl go  made their folders
  local f
  for f in worldreach-2 worldreach-3; do
    [ -d "$ROBOTS_DIR/$f/.git" ] && venv_for "$ROBOTS_DIR/$f"
  done
  return 0
}

python_packages() {
  step "Python packages for each robot"
  if [ "$SKIP_PIP" = 1 ]; then echo "  (skipped)"; return 0; fi
  venv_for "$ROBOTS_DIR/worldreach"
  new_venvs
  venv_for "$ROBOTS_DIR/review-leads" "duckdb>=1.1"
  venv_for "$ROBOTS_DIR/clinicgrowth"
  venv_for "$ROBOTS_DIR/clinicgrowth-intl"
  # Plant Parlour keeps its environment with its data (as on the tablet): ~/.plant-parlour/venv
  mkdir -p "$PP_HOME" && chmod 700 "$PP_HOME"
  if [ ! -x "$PP_HOME/venv/bin/python" ] || ! cmp -s "$ROBOTS_DIR/plant-parlour-v2/requirements.txt" "$PP_HOME/venv/.installed"; then
    echo "  plant-parlour-v2: installing (a few minutes)..."
    python3 -m venv "$PP_HOME/venv" || die "Could not make Plant Parlour's Python environment."
    "$PP_HOME/venv/bin/python" -m pip install -q --disable-pip-version-check --upgrade pip >/dev/null || true
    retry 3 "$PP_HOME/venv/bin/python" -m pip install -q --disable-pip-version-check --only-binary=:all: \
      -r "$ROBOTS_DIR/plant-parlour-v2/requirements.txt" "duckdb>=1.1" "curl_cffi>=0.7" "pytest>=8" \
      || die "Could not install Plant Parlour's Python packages. Check the internet and paste the line again."
    cp "$ROBOTS_DIR/plant-parlour-v2/requirements.txt" "$PP_HOME/venv/.installed"
  else
    echo "  plant-parlour-v2: ready"
  fi
  # duckdb's web add-on, used by every lead finder for the Overture Maps open data: downloaded once and kept
  "$PP_HOME/venv/bin/python" -c 'import duckdb; duckdb.sql("INSTALL httpfs; LOAD httpfs")' >/dev/null 2>&1 \
    && echo "  map data access OK" || warn "  The map data add-on did not download: it is tried again on the first lead search."
}

# ------------------------------------------------------------------------------------------------------------
settings_file() {
  step "The laptop's own settings (~/.config/robots/env)"
  mkdir -p "$CONF_DIR"
  local win downloads backups
  win="$(windows_home)"
  if [ -n "$win" ]; then downloads="$win/Downloads"; backups="/mnt/c/RobotBackups"
  else downloads="$HOME/Downloads"; backups="$HOME/RobotBackups"; fi
  if [ ! -f "$CONF_DIR/env" ]; then
    cat > "$CONF_DIR/env" <<EOF
# The robots' laptop settings (laptop/install.sh). After a change:  robots restart
ROBOT_HOST=laptop
# Where getkey and robots import look for files (your Windows Downloads folder)
DOWNLOAD_DIR=$downloads
# A second copy of every daily backup, outside Ubuntu (C:\\RobotBackups on Windows): never with the passwords
ROBOT_BACKUP_ROOT=$backups
# The AI helper (robots ai install switches it on): empty = off
LOCAL_AI_URL=
LOCAL_AI_MODEL=qwen3:4b
EOF
    echo "  written"
  else
    echo "  kept as it is"
  fi
  # The branch Plant Parlour's own updater follows (pp update and its morning update): always the one installed here
  if grep -q '^PP_UPDATE_BRANCH=' "$CONF_DIR/env"; then
    sed -i "s|^PP_UPDATE_BRANCH=.*|PP_UPDATE_BRANCH=$PP_BRANCH|" "$CONF_DIR/env"
  else
    printf 'PP_UPDATE_BRANCH=%s\n' "$PP_BRANCH" >> "$CONF_DIR/env"
  fi
  chmod 600 "$CONF_DIR/env"
  grep -q '^DOWNLOAD_DIR=' "$CONF_DIR/env" && echo "  Downloads folder: $(grep '^DOWNLOAD_DIR=' "$CONF_DIR/env" | cut -d= -f2-)"
}

unit() {             # unit ID FOLDER KIND: the robot's service file
  local id="$1" dir="$ROBOTS_DIR/$2" kind="$3" backups
  backups="$(grep '^ROBOT_BACKUP_ROOT=' "$CONF_DIR/env" 2>/dev/null | cut -d= -f2-)"
  local kit="$ROBOTS_DIR/worldreach/laptop"
  {
    echo "# The robot $id on the laptop (made by laptop/install.sh; it writes this file again on every run)."
    echo "[Unit]"
    echo "Description=Outreach robot $id"
    echo "After=network-online.target"
    echo "Wants=network-online.target"
    echo "StartLimitIntervalSec=0"
    echo
    echo "[Service]"
    echo "Type=simple"
    echo "WorkingDirectory=$dir"
    echo "EnvironmentFile=-$CONF_DIR/env"
    echo "Environment=ROBOT_HOST=laptop PYTHONUNBUFFERED=1 PYTHONUTF8=1"
    [ -n "$backups" ] && echo "Environment=ROBOT_BACKUP_DIR=$backups/$id"
    if [ "$kind" = pp ]; then
      echo "Environment=PP_HOME=$PP_HOME PP_UPDATE_BRANCH=$PP_BRANCH"
      echo "ExecStart=$PP_HOME/venv/bin/python -m leadgen tablet serve"
      echo "KillMode=mixed"                         # the scheduler gets the stop signal and lets its job finish
    else
      echo "ExecStartPre=/bin/rm -f $dir/data/robot.stop"
      echo "ExecStart=/bin/bash $dir/scripts/run.sh robot serve"
      echo "ExecStop=/bin/bash $kit/robot-stop.sh $dir/data/robot.stop \$MAINPID"
    fi
    echo "TimeoutStopSec=300"
    echo "Restart=always"
    echo "RestartSec=20"
    echo "Nice=5"
    echo
    echo "[Install]"
    echo "WantedBy=default.target"
  } > "$UNIT_DIR/robot-$id.service.new"
  mv -f "$UNIT_DIR/robot-$id.service.new" "$UNIT_DIR/robot-$id.service"
}

services() {
  step "One service per robot (none is switched on yet)"
  mkdir -p "$UNIT_DIR"
  local id repo folder kind
  local made=""
  while IFS='|' read -r id repo folder kind; do
    case "$id" in wr2|wr3) [ -d "$ROBOTS_DIR/$folder/.git" ] || continue ;; esac
    unit "$id" "$folder" "$kind"; made="$made robot-$id"
  done <<< "$ROBOTS"
  netwatch_unit; made="$made robots-netwatch"
  "$SYSTEMCTL" --user daemon-reload >/dev/null 2>&1 || [ "$SKIP_SYSTEM" = 1 ] || warn "  (the service manager did not reload)"
  [ "$SKIP_SYSTEM" = 1 ] || "$SYSTEMCTL" --user enable --now robots-netwatch.service >/dev/null 2>&1 || true
  echo " $made"
}

netwatch_unit() {     # the connection watch (laptop/netwatch.py): logs every internet drop; reads only, sends nothing
  local kit="$ROBOTS_DIR/worldreach/laptop"
  {
    echo "# The laptop's connection watch (made by laptop/install.sh; it writes this file again on every run)."
    echo "[Unit]"
    echo "Description=Robots: connection watch (logs internet drops)"
    echo "StartLimitIntervalSec=0"
    echo
    echo "[Service]"
    echo "Type=simple"
    echo "ExecStart=/usr/bin/python3 $kit/netwatch.py serve"
    echo "Restart=always"
    echo "RestartSec=30"
    echo "Nice=10"
    echo
    echo "[Install]"
    echo "WantedBy=default.target"
  } > "$UNIT_DIR/robots-netwatch.service.new"
  mv -f "$UNIT_DIR/robots-netwatch.service.new" "$UNIT_DIR/robots-netwatch.service"
}

commands() {
  step "The commands: robots, wr, wr2, wr3, ar, cg, cgw, pp"
  mkdir -p "$BIN"
  local kit="$ROBOTS_DIR/worldreach/laptop" c
  for c in robots wr wr2 wr3 ar cg cgw pp; do ln -sfn "$kit/robots.sh" "$BIN/$c"; done
  if ! grep -q 'robots: the commands' "$HOME/.bashrc" 2>/dev/null; then
    printf '\n[ -d "$HOME/.local/bin" ] && case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) PATH="$HOME/.local/bin:$PATH" ;; esac  # robots: the commands\n' >> "$HOME/.bashrc"
  fi
  echo "  ok (open a new Ubuntu window, or type  source ~/.bashrc , for them to work here)"
}

selftest() {
  step "Self-test of Plant Parlour (its updates compare against it; 2-5 minutes)"
  if [ "$SKIP_PIP" = 1 ]; then echo "  (skipped)"; return 0; fi
  (cd "$ROBOTS_DIR/plant-parlour-v2" && PP_HOME="$PP_HOME" ROBOT_HOST=laptop "$PP_HOME/venv/bin/python" -m leadgen tablet record-tests) \
    || warn "  Some tests failed on this laptop: they are noted, and updates are only refused when NEW ones fail."
}

services_only() {     # robots intl go: the new robots' Python packages, services and commands; nothing else
  if [ "$SKIP_PIP" != 1 ]; then new_venvs; fi
  services
  commands
}

main() {
  if [ "${1:-}" = --services-only ]; then services_only; return $?; fi
  printf '\n\033[1mThe outreach robots - laptop setup\033[0m  (branch %s)\n' "$BRANCH"
  checks
  system_packages
  services_ready
  code
  python_packages
  settings_file
  services
  commands
  [ "${ROBOTS_SKIP_SELFTEST:-$SKIP_PIP}" = 1 ] || selftest
  echo
  say "Done. Nothing is switched on and nothing was sent."
  cat <<EOF
Next (laptop/README.md, step 4 onwards):
  1. On the TABLET: switch the robots off and pack their memory (laptop/tablet/export.sh)
  2. Copy the folder robots-move-... into the laptop's Downloads folder, then here:   robots import
  3. robots doctor      (checks the laptop)
  4. wr check   ar check   cg check   cgw check   pp check
  5. robots on
  Optional, the free AI helper on the graphics card:   robots ai install
EOF
}

# This script may arrive through a pipe (curl ... | bash): everything above is only definitions, so nothing runs unless
# the whole script arrived; questions (the sudo password) are answered on the screen.
if (exec </dev/tty) 2>/dev/null; then main "$@" </dev/tty; else main "$@" </dev/null; fi
