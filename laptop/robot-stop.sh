#!/usr/bin/env bash
# systemd runs this to stop a robot ( X off , a restart, the laptop shutting down):  robot-stop.sh STOPFILE PID
# It asks the robot to stop the way  wr off  does on the tablet (the robot.stop file): the job it is on saves its work
# first. Then it waits for the robot to end (up to 4 minutes); after that systemd stops whatever is left.
stopfile="$1"
pid="${2:-}"
mkdir -p "$(dirname "$stopfile")" && touch "$stopfile"
[ -n "$pid" ] || exit 0
for _ in $(seq 1 120); do
  kill -0 "$pid" 2>/dev/null || exit 0
  sleep 2
done
exit 0
