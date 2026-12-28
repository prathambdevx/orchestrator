#!/bin/bash
# One remote-test job, run as user runner over SSH (through SSM). stdin = tar.gz of the repo.
# Args: <job id> <cwd base64> <command base64> <timeout seconds>. Output streams back; exit code is the command's.
set -u
umask 022
JOB=$1; CWD=$(printf %s "$2" | base64 -d); CMD=$(printf %s "$3" | base64 -d); TMO=$4
[[ "$JOB" =~ ^[0-9]{8}-[0-9]{6}-[0-9a-f]{8}$ ]] || { echo "[remote-test] bad job id" >&2; exit 64; }
[[ "$TMO" =~ ^[0-9]+$ ]] || TMO=7200
[ "$TMO" -gt 14400 ] && TMO=14400
case "$CWD" in /*|*..*) CWD="";; esac
STATE=/var/lib/remote-test; DIR=/srv/jobs/$JOB; JOBHOME=/srv/cache/homes/$JOB
JOBTMP=/tmp/j-${JOB##*-}   # short: some tests put unix sockets under TMPDIR
touch "$STATE/last-activity"
# Remove what finished jobs left in /tmp: entries with nothing changed since the oldest live job started.
sweep_tmp() {
  local age cutoff e
  age=$(ps -eo etimes=,args= | awk '/job\.sh 20/ && $1>m {m=$1} END{print m+0}')
  cutoff=$(( $(date +%s) - age - 60 ))
  find "${1:-/tmp}" -mindepth 1 -maxdepth 1 -user "$(id -un)" ! -name '*.lock' -print0 | while IFS= read -r -d '' e; do
    [ -n "$(find "$e" -newerct "@$cutoff" -print -quit 2>/dev/null)" ] && continue
    chmod -R u+w "$e" 2>/dev/null; rm -rf "$e"
  done
}
cleanup() { [ -n "${JOBPID:-}" ] && kill -TERM -- -"$JOBPID" 2>/dev/null; sleep 1; [ -n "${JOBPID:-}" ] && kill -KILL -- -"$JOBPID" 2>/dev/null
  chmod -R u+w "$JOBTMP" 2>/dev/null; rm -rf "$DIR" "$JOBHOME" "$JOBTMP"; sweep_tmp; touch "$STATE/last-activity"; }
trap cleanup EXIT
trap 'exit 129' HUP INT TERM   # SSH dropped or stopped: still clean up
sweep_tmp
mkdir -p "$DIR/checkout"
tar -xz -C "$DIR/checkout" || { echo "[remote-test] could not unpack the source" >&2; exit 70; }
# Up to 10 jobs at once; the others wait for a slot.
SLOT=""; T0=$SECONDS
while [ -z "$SLOT" ]; do
  for i in 1 2 3 4 5 6 7 8 9 10; do exec {fd}>"$STATE/slot$i.lock"; if flock -n $fd; then SLOT=$i; break; fi; exec {fd}>&-; done
  [ -z "$SLOT" ] && { echo "[remote-test] waiting for a free slot" >&2; sleep 10; }
done
echo "[remote-test] job $JOB, slot $SLOT, $(nproc) CPU" >&2
echo "$(date -u +%FT%TZ) $JOB waited=$((SECONDS-T0))s load=$(cut -d' ' -f1 /proc/loadavg)" >> "$STATE/waits.log" 2>/dev/null
# The Mac's HEAD, origin/main and the history the tests read (shallow); local changes stay as changes on top of HEAD.
if [ -d "$DIR/checkout/.remote-test/git" ]; then
  ( cd "$DIR/checkout" && mv .remote-test/git .git && git config core.bare false && echo .remote-test/ >> .git/info/exclude &&
    git symbolic-ref HEAD refs/heads/main && git update-ref refs/heads/main "$(cat .remote-test/head)" &&
    { [ ! -f .remote-test/origin ] || git update-ref refs/remotes/origin/main "$(cat .remote-test/origin)"; } &&
    git read-tree HEAD && git add -f --pathspec-from-file=.remote-test/tracked --pathspec-file-nul ) || { echo "[remote-test] git setup failed" >&2; exit 70; }
fi
WD="$DIR/checkout/$CWD"; [ -d "$WD" ] || WD="$DIR/checkout"
cd "$WD" || exit 70
curl -s -m 2 -o /dev/null http://169.254.169.254/ && { echo "[remote-test] metadata service reachable: refusing to run" >&2; exit 70; }
# Own HOME per job (no carry-over of ~/.m2, ~/.profile, config); only download caches are shared.
mkdir -p "$JOBHOME" "$JOBTMP"
unset XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS   # as in a client's service
export REMOTE_TEST_JOB="$JOB" HOME="$JOBHOME" TMPDIR="$JOBTMP" LANG=C.UTF-8 JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64 \
  PATH="/home/runner/.bun/bin:/usr/local/bin:/usr/bin:/bin" BUN_INSTALL_CACHE_DIR=/srv/cache/bun \
  npm_config_cache=/srv/cache/npm PLAYWRIGHT_BROWSERS_PATH=/srv/cache/ms-playwright
# setsid: own process group, so leftovers (servers, daemons) are killed at the end; the slot lock is not inherited.
setsid timeout -k 30 "$TMO" bash -c "$CMD" < /dev/null {fd}>&- &
JOBPID=$!
wait $JOBPID
CODE=$?
[ $CODE -eq 124 ] && echo "[remote-test] stopped after $TMO s (timeout)" >&2
exit $CODE
