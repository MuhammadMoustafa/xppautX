#!/bin/sh
# Build xppautX with AddressSanitizer, LeakSanitizer and
# UndefinedBehaviorSanitizer (make asan, into build/asan) and run the checks
# under it: the --silent smoke run (same checksum as verify.sh), the unit
# tests, the protocol (servercheck.py), browser mode (webcheck.py) and
# autoX (autoxcheck.py).
#
# Any sanitizer report fails the script, whether or not the check that
# provoked it noticed: every report goes to a file in build/asan/reports
# (log_path), and that directory must end up empty. A leak is reported when
# a process exits, so the checks must let the programs exit (File/Quit),
# not kill them. tools/lsan.supp lists the only leaks tolerated, all in code
# we do not own.
#
# Slow (the checks run several times slower than in verify.sh), so not part
# of verify.sh; CI runs it: on Linux with gcc (LeakSanitizer too), on
# macOS with Apple clang (macos-sanitizers, --no-leaks: Apple Silicon
# runners have no LeakSanitizer) and on Windows with MSYS2's CLANG64 clang
# (W23: --no-leaks, no LeakSanitizer there), from its shell or Git Bash
# with C:\msys64\clang64\bin first on PATH:
#   MAKE=mingw32-make tools/asancheck.sh --no-leaks --builddir build/clang-asan CC=clang CXX=clang++
# Usage: tools/asancheck.sh [--no-leaks] [--builddir DIR] [--skip-build]
#                            [--only LIST] [VAR=value ...]
#   --no-leaks      no LeakSanitizer (detect_leaks=0), where it does not exist
#   --builddir DIR  build into and run from DIR (default build/asan)
#   --skip-build    assume DIR is already built (a previous --only build run,
#                    e.g. downloaded from another CI job); never runs "make
#                    asan-link"
#   --only LIST     run only these comma-separated phases, in order:
#                    build,smoke,examples,unittests, then any of
#                    servercheck,webcheck,autoxcheck (or the "checks" alias
#                    for all three) -- these run side by side when more
#                    than one is named. autoxcheck=SECTION+SECTION... (the
#                    names tools/autoxcheck.py --list prints, '+'-joined)
#                    runs only those sections instead of its default full
#                    list. autoxcheck-shard=INDEX/COUNT partitions the owner's
#                    section list, including newly added checks automatically.
#                    Default: build,smoke,examples,unittests,checks
#                    (everything). Lets a slow platform (W41:
#                    windows-clang-sanitizers) split the work across
#                    parallel CI jobs, each with its own build (a build is
#                    only 60-90s here, so unlike the checks a shard rarely
#                    needs --skip-build); Linux also shards its long autoX
#                    checks; macOS CI runs it whole.
#   VAR=value       passed to make (the compilers, say)
#   $MAKE, $PYTHON  the make and python programs (default make, uv run --locked python)
cd "$(dirname "$0")/.." || exit 1
top=$PWD
. tools/jobs.sh
BASELINE=58fed7a175a635010b7698da91dc4e4c
# The examples phase (W948). One sanitized model runs at most EXAMPLE_LIMIT_S
# seconds (a Linux run takes a few; the limit leaves a slow runner room), and
# the whole phase at most PHASE_LIMIT_S (about ten times its normal length on
# CI's Windows runner, 3 minutes): a hang past either ends and is named.
EXAMPLE_LIMIT_S=120
PHASE_LIMIT_S=1800
leaks=1
bdir=build/asan
skip_build=0
only=build,smoke,examples,unittests,checks
while [ $# -gt 0 ]; do
  case $1 in
    --no-leaks) leaks=0 ;;
    --builddir) bdir=$2; shift ;;
    --skip-build) skip_build=1 ;;
    --only) only=$2; shift ;;
    *=*) break ;;
    *) echo "usage: tools/asancheck.sh [--no-leaks] [--builddir DIR] [--skip-build] [--only LIST] [VAR=value ...]"; exit 2 ;;
  esac
  shift
done
has_phase() {
  case ",$only," in *",$1,"*) return 0 ;; *) return 1 ;; esac
}
make=${MAKE:-make}
python=${PYTHON:-uv run --locked python}
# the logs: build/asan-*.log for build/asan
log=build/$(basename "$bdir")
mkdir -p build || exit 1
if [ $skip_build -eq 1 ] || ! has_phase build; then
  echo "asan build skipped (--skip-build or --only without build): using $bdir as-is"
else
  if ! "$make" -j"$JOBS" BUILDDIR="$bdir" ASAN=1 "$@" asan-link > "$log-build.log" 2>&1; then
    grep -E ' error:' "$log-build.log" | head -20
    echo "ASAN BUILD FAILED"
    exit 1
  fi
  echo "asan build ok"
fi
bin=$bdir/xppautX
[ -e "$bin.exe" ] && bin=$bin.exe
reports=$top/$bdir/reports
rm -rf "$reports" && mkdir -p "$reports" || exit 1
# the path as the program sees it (C:/... on Windows), quoted: its colon
# would end the option
rpath=$reports
command -v cygpath > /dev/null 2>&1 && rpath=$(cygpath -m "$reports")
export ASAN_OPTIONS="detect_leaks=$leaks:abort_on_error=1:log_path='$rpath/asan'"
export UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1:log_path='$rpath/ubsan'"
# gcc's UBSan, built beside ASan, ignores log_path and reports on stderr
# only: the python checks keep each server's stderr here
# (tools/xppclient.py drain_stderr), and a report found in one is copied
# into $reports below
stderrs=$top/$bdir/stderr
rm -rf "$stderrs" && mkdir -p "$stderrs" || exit 1
XPP_CHECK_STDERR=$stderrs
command -v cygpath > /dev/null 2>&1 && XPP_CHECK_STDERR=$(cygpath -m "$stderrs")
export XPP_CHECK_STDERR
if [ $leaks -eq 1 ]; then
  export LSAN_OPTIONS="suppressions=$top/tools/lsan.supp:print_suppressions=0"
fi
# coreutils' timeout (--version: never Windows' own timeout.exe, which only
# waits); TMO runs one model, PHASE_TMO the examples phase as a whole (W948)
TMO= PHASE_TMO=
for tcmd in timeout gtimeout; do
  if $tcmd --version >/dev/null 2>&1; then
    TMO="$tcmd -k $KILL_GRACE_S"
    PHASE_TMO="$tcmd -k $KILL_GRACE_S $PHASE_LIMIT_S"
    break
  fi
done
md5() {
  if command -v md5sum >/dev/null 2>&1; then md5sum | cut -d' ' -f1; else md5 -q; fi
}
fail=0

if has_phase smoke; then
  tmp=$(mktemp -d)
  ( cd "$tmp" && "$top/$bin" "$top/examples/ode/lecar.odex" --silent > run.log 2>&1 )
  st=$?
  # (CRs removed: Windows writes CRLF)
  sum=$( [ -e "$tmp/output.dat" ] && tr -d '\r' < "$tmp/output.dat" | md5 )
  if [ $st -eq 0 ] && [ "$sum" = "$BASELINE" ]; then
    echo "$bin --silent ok: checksum matches baseline"
  else
    head -20 "$tmp/run.log"
    echo "$bin --silent FAILED: exit $st, sum=$sum"
    fail=1
  fi
  rm -rf "$tmp"
fi

if has_phase examples; then
  # every example through xppautX --silent, sanitizers only (no output
  # comparison, just their verdict). Each model runs under $TMO (its limit,
  # then KILL after the grace), and the whole xargs under $PHASE_TMO, so a
  # hang ends here (W948: a Windows shard hung 37 minutes and named nothing).
  # A model that does not run by itself exits 1 without a report: that is
  # not a failure. A timeout, a crash or a sanitizer's abort is one, and each
  # failure is named with its log's last lines, as is any model the phase
  # never finished.
  ex=$(mktemp -d)
  : > "$ex/status"
  find examples -name '*.odex' | sort > "$ex/list"
  $PHASE_TMO xargs -P"$JOBS" -I{} sh -c '
    f=$1; run=$2/$(echo "$f" | tr / _); mkdir -p "$run"
    cp "$(dirname "$f")"/* "$run"/ 2>/dev/null
    if [ -n "$4" ]; then tmo="$4 $5"; else tmo=; fi
    cd "$run" && $tmo "$3" "$(basename "$f")" --silent > run.log 2>&1
    echo "$? $f" >> "$2/status"' sh {} "$ex" "$top/$bin" "$TMO" "$EXAMPLE_LIMIT_S" < "$ex/list"
  xst=$?
  echo "examples run: $(wc -l < "$ex/status"), exit codes: $(cut -d' ' -f1 "$ex/status" | sort -n | uniq -c | tr -s ' \n' ' ')"
  bad=0
  while read -r st f; do
    case $st in 0|1) continue ;; esac
    bad=$((bad + 1))
    case $st in
      124|137) why="timed out (limit $EXAMPLE_LIMIT_S s, then KILL after $KILL_GRACE_S s)" ;;
      *) why="exit $st" ;;
    esac
    echo "EXAMPLE FAILED: $f: $why; last lines of its run.log:"
    tail -20 "$ex/$(echo "$f" | tr / _)/run.log" 2>/dev/null | sed 's/^/  /'
  done < "$ex/status"
  cut -d' ' -f2- "$ex/status" | sort > "$ex/done"
  for f in $(grep -vxF -f "$ex/done" "$ex/list"); do
    bad=$((bad + 1))
    echo "EXAMPLE NOT FINISHED: $f; last lines of its run.log (none if it never started):"
    tail -20 "$ex/$(echo "$f" | tr / _)/run.log" 2>/dev/null | sed 's/^/  /'
  done
  case $xst in
    124|137) echo "examples phase: its $PHASE_LIMIT_S s limit ended the xargs; the models above did not finish" ;;
  esac
  [ $bad -eq 0 ] && [ $xst -eq 0 ] || fail=1
  rm -rf "$ex"
fi

if has_phase unittests; then
  if "$make" -j"$JOBS" BUILDDIR="$bdir" ASAN=1 "$@" test > "$log-unittest.log" 2>&1; then
    echo "unit tests ok"
  else
    grep -E 'FAIL|failed|ERROR' "$log-unittest.log" | head -20
    echo "UNIT TESTS FAILED"
    fail=1
  fi
fi

# servercheck, webcheck and autoxcheck can be selected individually (a
# platform whose combined "checks" is still too slow for one CI job
# splits them across shards, W41) or together as the "checks" alias
# (Linux and macOS CI's whole-script run); whichever of these are
# requested run side by side (tools/side_by_side.sh: a log each, "NAME
# finished after Ns" as each exits, the verdicts at the end), their waits
# doubled for a machine sharing sanitized servers.
# autoX owns the section list and its round-robin partitions (W180).
# Explicit section selections remain for local iteration.
want=""
autosections=
old_ifs=$IFS; IFS=,
for tok in $only; do
  case "$tok" in
    checks) want="$want servercheck webcheck autoxcheck" ;;
    servercheck|webcheck) want="$want $tok" ;;
    autoxcheck) want="$want autoxcheck" ;;
    autoxcheck=*) want="$want autoxcheck"; autosections=$(printf '%s' "${tok#autoxcheck=}" | tr '+' ' ') ;;
    autoxcheck-shard=*) want="$want autoxcheck"; autosections="--shard ${tok#autoxcheck-shard=}" ;;
  esac
done
IFS=$old_ifs
if [ -n "$want" ]; then
  set --
  sep=
  for name in $want; do
    case $name in
      servercheck) set -- "$@" $sep servercheck $python tools/servercheck.py --server "$bin" ;;
      webcheck) set -- "$@" $sep webcheck $python tools/webcheck.py --bin "$bin" ;;
      autoxcheck) set -- "$@" $sep autoxcheck $python tools/autoxcheck.py --server "$bin" $autosections ;;
    esac
    sep=--
  done
  XPP_CHECK_SLOW=${XPP_CHECK_SLOW:-2} tools/side_by_side.sh --prefix "$log-" "$@" || fail=1
fi

for f in "$stderrs"/*; do
  [ -e "$f" ] || continue
  grep -qE 'runtime error:|ERROR: (Address|Leak)Sanitizer' "$f" && cp "$f" "$reports/stderr-$(basename "$f")"
done
n=$(ls "$reports" | wc -l)
if [ "$n" -ne 0 ]; then
  for f in "$reports"/*; do
    echo "== $f"
    head -60 "$f"
  done
  echo "SANITIZER REPORTS: $n (in $reports)"
  fail=1
else
  if [ $leaks -eq 1 ]; then echo "sanitizers ok: no error or leak report"
  else echo "sanitizers ok: no error report (leaks not checked)"; fi
fi
if [ $fail -ne 0 ]; then
  echo "ASAN CHECK FAILED"
  exit 1
fi
echo "asan check ok"
