#!/bin/bash
# Stops the server after IDLE_MIN minutes with no job (systemd timer, every 2 minutes).
IDLE_MIN=${IDLE_MIN:-20}
STATE=/var/lib/remote-test
pgrep -u runner -f /opt/remote-test/job.sh >/dev/null && exit 0   # a job is running
pgrep -f 'apt-get|dpkg|cloud-init' >/dev/null && exit 0 # setup still running
up=$(cut -d. -f1 /proc/uptime)
[ "$up" -lt $((IDLE_MIN * 60)) ] && exit 0
last=$(stat -c %Y "$STATE/last-activity" 2>/dev/null || echo 0)
[ $(( $(date +%s) - last )) -lt $((IDLE_MIN * 60)) ] && exit 0
logger "remote-test: idle for $IDLE_MIN minutes, stopping"
shutdown -h now
