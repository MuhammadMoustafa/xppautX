#!/bin/sh
# Run one example .ode model headless (xppautX --silent), in a temp dir of
# its own holding a copy of the model's folder. tools/examples_check.sh
# runs this once per model, several at once through xargs -P (W16, W17).
#
# Usage: tools/run_example.sh <model.ode> <xppautX-binary> [timeout-seconds] [result-dir] [interpreted]
#
# With a 5th argument (interpreted: tools/examples_check.sh --interpreted) the
# run is the interpreter's: a copy of the model whose options say compile
# false (tools/interpreted_copy.py; a .ode is converted to a .odex first), so
# no switch and no edit of the model is needed (W661, #734).
#
# Exit status: 0 if the model produced its recorded numerical output
# (exit 0, or exit 1 after a reported runtime error), or did not load
# (exit 1 without output, "noload"), within the timeout, 1 otherwise
# (prints "FAIL <model> exit <status>" or "FAIL
# <model> timeout" and the model's log). With a result dir it also writes
# there, under the model's path with / made _, a .sum file holding
# "<md5> <model>" (the md5 of output.dat with its CRs removed, so a
# Windows build's text-mode line ends hash like Linux's; "none" when the
# model writes nothing by itself: autoX tests; "noload" when it exits 1
# without output, not loading by itself: includes, DLLs; "timeout") and a
# .st file holding the exit status (or "timeout"), and with KEEP_OUTPUT=1
# the output.dat itself as a .dat file (examples_check.sh --keep).
# The timeout is coreutils' timeout where there is one (Linux, Git Bash),
# else (macOS) the shared process-exit runner tools/run_timeout.py.
set -u
TIMEOUT_RUNNER=$(cd "$(dirname "$0")" && pwd)/run_timeout.py
. "$(dirname "$0")/jobs.sh"

# Shared with odexcheck: runtime errors can still produce baseline data.
runtime_exit_ok() {
  [ "$1" -eq 0 ] || { [ "$1" -eq 1 ] && [ -s "$2" ]; }
}
if [ "${1:-}" = --runtime-exit ]; then
  runtime_exit_ok "$2" "$3"
  exit $?
fi
f=$1
bin=$2
timeout_s=${3:-300}
result=${4:-}
interpreted=${5:-}

md5() {
  if command -v md5sum >/dev/null 2>&1; then md5sum | cut -d' ' -f1; else md5 -q; fi
}

run=$(mktemp -d)
cp "$(dirname "$f")"/* "$run"/ 2>/dev/null
rm -f "$run/output.dat"
model=$(basename "$f")
copy_failed=
if [ -n "$interpreted" ]; then
  # the copy of the model with compile false (tools/interpreted_copy.py); a .ode converts first. A model whose
  # copy cannot be made is not run: its record is noload, which the baseline matches only for a model that
  # does not load at all (a .ode that does not convert), so any other model shows as a difference
  helper=$(cd "$(dirname "$0")" && pwd)/interpreted_copy.py
  case "$model" in *.ode) copy_model=${model%.ode}.odex ;; *) copy_model=$model ;; esac
  if uv run --locked python "$helper" --convert "$bin" "$run/$model" "$run/$copy_model" > "$run/copy.log" 2>&1; then
    model=$copy_model
  else
    copy_failed=1
    cat "$run/copy.log" >> "$run/run.log"
  fi
fi
st=0
timed_out=0
tmo=
# (--version: never Windows' own timeout.exe, which only waits)
if timeout --version >/dev/null 2>&1; then tmo=timeout
elif gtimeout --version >/dev/null 2>&1; then tmo=gtimeout
fi
if [ -n "$tmo" ]; then
  [ -n "$copy_failed" ] || ( cd "$run" && exec "$tmo" -k "$KILL_GRACE_S" "$timeout_s" "$bin" "$model" --silent >run.log 2>&1 ) || st=$?
  [ "$st" -eq 124 ] && timed_out=1
else
  [ -n "$copy_failed" ] || ( cd "$run" && exec uv run --locked python "$TIMEOUT_RUNNER" "$timeout_s" "$bin" "$model" --silent >run.log 2>&1 ) || st=$?
  [ "$st" -eq 124 ] && timed_out=1
fi
if [ $timed_out -eq 1 ]; then
  sum=timeout
  st=timeout
elif [ -n "$copy_failed" ]; then
  sum=noload
elif [ "$st" -eq 1 ]; then
  # W133: --silent also exits 1 after a runtime error. The numerical
  # gate still compares the data it wrote; only no output means noload.
  if runtime_exit_ok "$st" "$run/output.dat"; then
    sum=$(tr -d '\r' < "$run/output.dat" | md5)
  else
    sum=noload
  fi
  st=0
elif [ -s "$run/output.dat" ]; then
  sum=$(tr -d '\r' < "$run/output.dat" | md5)
else
  sum=none
fi
if [ -n "$result" ]; then
  name=$(echo "$f" | tr / _)
  echo "$sum $f" > "$result/$name.sum"
  echo "$st" > "$result/$name.st"
  if [ "${KEEP_OUTPUT:-0}" = 1 ] && [ -s "$run/output.dat" ]; then cp "$run/output.dat" "$result/$name.dat"; fi
fi
if [ "$st" != 0 ]; then
  if [ "$st" = timeout ]; then echo "FAIL $f timeout ($timeout_s s)"; else echo "FAIL $f exit $st"; fi
  tail -20 "$run/run.log"
  rm -rf "$run"
  exit 1
fi
rm -rf "$run"
exit 0
