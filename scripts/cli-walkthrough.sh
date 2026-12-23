#!/usr/bin/env bash
# Run every `kdx ...` line of docs/CLI_REFERENCE.md and docs/TUTORIAL.md, as a new person would,
# in a temporary project, and record each exit code.
#
#     scripts/cli-walkthrough.sh [--keep] [--out FILE] [--timeout SECONDS]
#
# The project is the tutorial's own: `kdx init demo_app` in a fresh folder under /tmp; every line
# runs inside it (a `kdx init` line runs in an empty folder of its own). Lines run in document
# order, stdin is not a terminal, nothing opens a browser (BROWSER=true). A line that fails is
# tried once more with a daemon of the project running (on 127.0.0.1:18123, or a free port when
# that is taken), `kdx stop` last of all. A line that runs until stopped gets 8 seconds. Each
# line ends in one class:
#   ok          exit 0 (alone, or with a running daemon: "ok+daemon")
#   synopsis    a usage pattern, not a command (<NAME>, [--flag], a | b, CAPITALS): not run
#   host        changes this machine (service install/uninstall, container fix): never run
#   forever     follows, serves or waits until stopped; the timeout ending it is its success
#   refusal     an intended refusal or an invented example (an id, address or module that does
#               not exist here); the reason is printed beside it
#   FAIL        anything else: a finding
# Exit codes: 0 no FAIL, 1 at least one FAIL, 2 usage or setup error.
set -u

REPO=$(cd "$(dirname "$0")/.." && pwd)
KEEP=0
OUT=""
LIMIT=20
while [ $# -gt 0 ]; do
  case "$1" in
    --keep) KEEP=1 ;;
    --out) OUT=${2:?--out needs a file}; shift ;;
    --timeout) LIMIT=${2:?--timeout needs seconds}; shift ;;
    -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
  shift
done

if [ -x "$REPO/.venv/bin/kdx" ]; then
  REAL=("$REPO/.venv/bin/kdx")
elif command -v uv >/dev/null 2>&1; then
  REAL=(uv run --quiet --project "$REPO" kdx)
else
  echo "no kdx: run 'uv sync --extra dev' in $REPO first" >&2
  exit 2
fi

WORK=$(mktemp -d /tmp/kdx-walk.XXXXXX)
DAEMON_PID=""
cleanup() {
  if [ -n "$DAEMON_PID" ] && kill -0 "$DAEMON_PID" 2>/dev/null; then
    kill -TERM -- "-$DAEMON_PID" 2>/dev/null || kill -TERM "$DAEMON_PID" 2>/dev/null
    wait "$DAEMON_PID" 2>/dev/null
  fi
  if [ "$KEEP" = 1 ]; then echo "[i] kept $WORK" >&2; else rm -rf "$WORK"; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# `kdx` on PATH is this repository's, whatever the line says
mkdir -p "$WORK/bin" "$WORK/start" "$WORK/logs"
{
  echo '#!/usr/bin/env bash'
  printf 'exec'; printf ' %q' "${REAL[@]}"; echo ' "$@"'
} > "$WORK/bin/kdx"
chmod +x "$WORK/bin/kdx"
export PATH="$WORK/bin:$PATH" BROWSER=true NO_COLOR=1
PROJECT="$WORK/demo_app"

free_port() {
  python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}

# Every line that starts with `kdx `, with its trailing comment removed: doc<TAB>number<TAB>line
lines_of() {
  local doc
  for doc in docs/TUTORIAL.md docs/CLI_REFERENCE.md; do
    grep -nE '^kdx( |$)' "$REPO/$doc" | while IFS= read -r hit; do
      local number=${hit%%:*} text=${hit#*:}
      text=$(printf '%s' "$text" | sed -E 's/[[:space:]]{2,}#.*$//; s/[[:space:]]+$//')
      printf '%s\t%s\t%s\n' "$doc" "$number" "$text"
    done
  done
}

# A usage pattern, not a command: placeholders, optional parts or alternatives
is_synopsis() {
  local bare
  bare=$(printf '%s' "$1" | sed -E "s/'[^']*'//g; s/\"[^\"]*\"//g")
  printf '%s' "$bare" | grep -qE '<|\[|\||\.\.\.|(^|[^A-Za-z])[A-Z][A-Z_]+([^A-Za-z]|$)'
}

is_host_change() {
  case "$1" in
    "kdx service install --print"*) return 1 ;;
    "kdx service install"*|"kdx service uninstall"*|"kdx container fix"*) return 0 ;;
  esac
  return 1
}

# Runs until something stops it: the timeout ending it is its success
is_forever() {
  case "$1" in
    "kdx run"|"kdx run --duration "*|"kdx run --host"*|"kdx run --no-auth"*|"kdx run --ipc-token"*|"kdx run --tls"*) return 0 ;;
    "kdx logs -f"|"kdx events"*|"kdx wizard"|"kdx jobs show "*"--follow"*) return 0 ;;
    "kdx mcp serve"*) return 0 ;;
  esac
  return 1
}

# Intended refusals and invented examples, with the reason. Consulted only for a non-zero exit.
refusal_of() {
  case "$1" in
    *"--target http://192.168."*|*"--target https://nas.lan"*) echo "an invented address" ;;
    "kdx rpc nestdb"*|"kdx nestdb"*) echo "'nestdb' is an invented module in the example" ;;
    "kdx jobs show job-3"*|"kdx jobs cancel job-3"*) echo "job-3 is an invented id" ;;
    "kdx queue show 7"*|"kdx queue cancel 7"*|"kdx queue retry 7"*) echo "task 7 is an invented id" ;;
    "kdx rpc --follow backup run -- --source D:/photos"*) echo "D:/photos is an invented folder" ;;
    "kdx users grant watch "*|"kdx users revoke watch "*) echo "'watch' is an invented account" ;;
    "kdx config set"*" --stdin") echo "the value comes from a pipe; here there is none" ;;
  esac
}

run_line() { # dir line log -> exit code; what runs until stopped gets a few seconds only
  local limit=$LIMIT
  if is_forever "$2" && [ "$limit" -gt 8 ]; then limit=8; fi
  (cd "$1" && timeout --kill-after=5 "$limit" bash -c "$2" </dev/null >"$3" 2>&1)
}

start_daemon() {
  local port=18123 tries=0 # the documented default, so `kdx status --port 18123` finds it
  # a daemon of an earlier line may still be stopping: give the port a few seconds
  until python3 -c 'import socket as k; s = k.socket(); s.setsockopt(k.SOL_SOCKET, k.SO_REUSEADDR, 1); s.bind(("127.0.0.1", 18123))' 2>/dev/null; do
    tries=$((tries + 1))
    if [ $tries -ge 20 ]; then port=$(free_port); break; fi
    sleep 0.5
  done
  (cd "$PROJECT" && exec setsid kdx --no-log-file -y run --ipc-port "$port" >"$WORK/logs/daemon.log" 2>&1) &
  DAEMON_PID=$!
  tries=0
  while [ $tries -lt 60 ]; do
    if (cd "$PROJECT" && kdx status --json >/dev/null 2>&1); then return 0; fi
    sleep 0.5; tries=$((tries + 1))
  done
  echo "[!] the daemon did not answer; see $WORK/logs/daemon.log" >&2
  return 1
}

stop_daemon() {
  [ -n "$DAEMON_PID" ] || return 0
  (cd "$PROJECT" && kdx stop >/dev/null 2>&1) || kill -TERM -- "-$DAEMON_PID" 2>/dev/null
  wait "$DAEMON_PID" 2>/dev/null
  DAEMON_PID=""
}

declare -a DOCS NUMBERS TEXTS CLASSES CODES NOTES
n=0
while IFS=$'\t' read -r doc number text; do
  DOCS[n]=$doc; NUMBERS[n]=$number; TEXTS[n]=$text; CLASSES[n]=""; CODES[n]="-"; NOTES[n]=""
  n=$((n + 1))
done < <(lines_of)
[ "$n" -gt 0 ] || { echo "no kdx lines found under $REPO/docs" >&2; exit 2; }

# Pass 1: no daemon, document order
retry=()
for ((i = 0; i < n; i++)); do
  line=${TEXTS[i]}
  if is_synopsis "$line"; then CLASSES[i]=synopsis; continue; fi
  if is_host_change "$line"; then CLASSES[i]=host; continue; fi
  dir=$PROJECT
  case "$line" in
    "kdx --version"|"kdx init demo_app"*) dir="$WORK/start" ;;
    "kdx init"*) dir=$(mktemp -d "$WORK/init.XXXXXX") ;;
  esac
  [ -d "$dir" ] || { CLASSES[i]=FAIL; NOTES[i]="the tutorial project was not made"; continue; }
  run_line "$dir" "$line" "$WORK/logs/$i.log"
  code=$?
  CODES[i]=$code
  if [ "$code" = 0 ]; then CLASSES[i]=ok
  elif [ "$code" = 124 ] && is_forever "$line"; then CLASSES[i]=forever
  else retry+=("$i")
  fi
done

# Pass 2: what failed, again with the project's daemon running; `kdx stop` last
if [ ${#retry[@]} -gt 0 ] && start_daemon; then
  last=""
  for i in "${retry[@]}"; do
    if [ "${TEXTS[i]}" = "kdx stop" ]; then last=$i; continue; fi
    run_line "$PROJECT" "${TEXTS[i]}" "$WORK/logs/$i.daemon.log"
    code=$?
    if [ "$code" = 0 ]; then CLASSES[i]="ok+daemon"; CODES[i]=0
    elif [ "$code" = 124 ] && is_forever "${TEXTS[i]}"; then CLASSES[i]=forever; CODES[i]=124
    fi
  done
  if [ -n "$last" ]; then
    run_line "$PROJECT" "kdx stop" "$WORK/logs/$last.daemon.log"
    code=$?
    if [ "$code" = 0 ]; then CLASSES[last]="ok+daemon"; CODES[last]=0; fi
  fi
fi
stop_daemon

failures=0
for i in "${retry[@]}"; do
  [ -z "${CLASSES[i]}" ] || continue
  reason=$(refusal_of "${TEXTS[i]}")
  if [ -n "$reason" ]; then CLASSES[i]=refusal; NOTES[i]=$reason
  else
    CLASSES[i]=FAIL; failures=$((failures + 1))
    log="$WORK/logs/$i.log"
    [ -f "$WORK/logs/$i.daemon.log" ] && log="$WORK/logs/$i.daemon.log"
    NOTES[i]=$(grep -v '\[INFO' "$log" | tail -n 2 | tr '\n' ' ' | cut -c1-160)
  fi
done

report() {
  local i
  printf '%-9s %-5s %-24s %s\n' class exit where line
  for ((i = 0; i < n; i++)); do
    printf '%-9s %-5s %-24s %s' "${CLASSES[i]}" "${CODES[i]}" "${DOCS[i]#docs/}:${NUMBERS[i]}" "${TEXTS[i]}"
    [ -z "${NOTES[i]}" ] || printf '   # %s' "${NOTES[i]}"
    printf '\n'
  done
  printf '\n'
  for class in ok ok+daemon forever synopsis host refusal FAIL; do
    local count=0
    for ((i = 0; i < n; i++)); do [ "${CLASSES[i]}" = "$class" ] && count=$((count + 1)); done
    printf '%s=%s ' "$class" "$count"
  done
  printf 'lines=%s\n' "$n"
}

if [ -n "$OUT" ]; then report | tee "$OUT"; else report; fi
[ "$failures" = 0 ]
