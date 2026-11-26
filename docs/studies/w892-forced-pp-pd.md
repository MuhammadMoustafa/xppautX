# W892: forced_pp_pd's steady rows after W865 (#974)

The steady row is the `steady` run of `tests/autox/forced_pp_pd.json` (an equilibrium continuation in `m`, 100 steps),
timed by the driver's own window (`autox.run` to its `done`, `RunClock`), one CPU (`sched_setaffinity`), one thread, each
binary with the harness (`tools/`, `tests/autox/`) of its own tree, medians of 20 fresh processes, alternating. Ubuntu machine.

## Where the time went

The earlier round blamed `resolve_path`'s link checks and the per-run scratch folders (its strace counts). That was
a part, not the cause: the user-space profile of the window (perf, `cycles:u`, enabled only between `autox.run` and
`done` through `--control`) and callgrind of the command (`--toggle-collect` on the handler) found:

| Where | Cost in the window | Cause |
|---|---|---|
| two `session.state` events, each with `changed` | about 0.09 ms each | W884's review (`f2799119`) made `changed` the fingerprint of the whole state text (`state_text`: the options, windows, marks and the 312-word generator, about 0.6 M instructions), written at every state event, also the one `json_flush` sends in the middle of a command |
| state text itself | 0.45 M instructions per call | the generator saved through `std::ostringstream` and quoted character by character |
| formatted appends | +2.2 M instructions per run | `format_append` used `std::vformat_to(std::back_inserter(string))`, which pushes each character with `push_back` (libstdc++ 15) |
| file operations | about 150 `stat`s more per run | a second `prepare_write_folder` for the temp file of every Sink (the writer had prepared the same folder a moment before), `walk_dirs` statting every level from `/` (the path here is deep), `is_scratch` canonicalising the temp folder to answer no for a model's folder |

The window's user instructions of the command itself are now equal to W617's (10.5 M against 10.4 M). What is left
on the first run of a process is about 0.27 ms of CPU in the window the profile cannot name: kernel time (about 70 more
system calls) and 55 more page faults of the first run's heap (the diagram points' vector and the strings of the
events), not instructions.

`W864` timed with W884 absent, which is why it found only W739's copies (fixed by W865); the series' binary
`94a67aeb` has W884, which is why its rows were 1.7-2.2 ms.

## What changed

- `changed` is measured at the end of a command only; a state event sent while a command runs repeats the last
  measured value (`json_state.cpp`). It is measured by comparing first the data's rows, where the run ended and the
  diagram's points (a run that stored any is a change at once, with no state text written) and only then the state
  text (`SessionFingerprint`, `xpp_session.cpp`). Same truth table as before, so "Save first?" is exact.
- `Random::save` writes the words with `std::to_chars` into one buffer; `Out::quote` copies runs.
- `vformat_append` appends `std::vformat`'s string.
- `create_new` (the Writer's temp file) no longer prepares the folder again; `walk_dirs` stats the last level above its
  anchor once (when it is a folder, so are the levels before it); `is_scratch` finds the scratch folder's name first.
  Every folder below the anchor is still link-checked as before, and an attacker's link planted below it is refused
  the same way (checked: `walk_dirs`'s below-anchor `link_on_way`, `resolve_path`, unit tests of files, servercheck's
  file and scratch sections).

## Numbers

Steady row, median of 20 (ms), pinned:

| Binary | Jacobian | before (master `be0b9936`) | now | W617 `5975912b` |
|---|---|---|---|---|
| steady | finite difference | 1.78 | 1.53-1.55 | 1.23 |
| steady | exact | 1.58 | 1.31-1.34 | 1.23 |

Repeated runs in one process (the diagram growing): 1.72 ms now against W617's 1.57.

## run.py's own measure (pass 1, `--study continuation --only forced_pp_pd`, one repeat per row)

xppautX's steady run against W617's reference, per row (ratio): exact 1 thread 1.21 and 1.22 (same), exact 2 threads
1.32 and 2.43 (a noisy row), 4 threads 1.43 and 1.42, auto 1.45 and 1.47; finite difference 1 thread 1.43 and 1.33,
2 threads 1.56 and 1.79, 4 threads 1.54 and 1.48, auto 1.42 and 1.52. The series before (`w718-20261125a`) had 1.5-1.8x on
all 16 rows. The one-thread rows with the exact Jacobian pass; the rest are still above +25% in run.py (its machine is
not pinned like the harness above, and the rows at two threads and more start the autoX worker pool, a cost this card
did not touch: W889 "autoX at four threads sometimes takes twice its CPU time for the same work" is that card's).

## Not done

- The first run of a process still costs about 0.27 ms of CPU more than W617's in the window: kernel time (about 70
  more system calls, among them the model folder's `.xppautx` made on a first run, W791) and 55 more page faults, not
  instructions (the command's own user instructions are equal). Not located further: perf here cannot sample the kernel.
- docs/protocol.md's text of `changed` still describes W209's values rule, not W884's session file's state text.

## W893 (#975): the first autoX run's extra syscalls and page faults

Same harness, fresh process per sample, medians of 20, finite difference; minor faults from `/proc/<pid>/stat` read
at `autox.run`'s send and at its `done`; the window's syscalls from `strace -f -ttt -T` cut between the read of the
`autox.run` line and the write of `done`.

| First run | window (ms) | minor faults | syscalls |
|---|---|---|---|
| W617 | 1.20 | 13 | 130 |
| master after W892 | 1.53 | 65 | 209 |
| the model compiled before the window (an `run.initial` first) | 1.34 | 25 | |
| the same, and `.xppautx` there before | 1.30 | 25 | |
| W893 | 1.49-1.50 | 67 | |

The extra, one by one:
- **The model's first compile, 0.2 ms and 40 faults** (W713: `ensure_compiled` at the first compute command, which
  W617 never had): `translate_model` 0.14 M instructions and TinyCC 0.73 M (`tcc_new` zeroes a 128 KB identifier
  table, two 256 KB allocation pools are made and freed, so the heap is trimmed and grown again, and TinyCC's own code
  pages are touched for the first time), then an `mprotect` of the code. With it done first the row is 1.34 ms, 1.10x W617.
  A trade-off for the maintainer, not a defect: W713 moved this cost from the load to the first computation, W821 made TinyCC's
  code the first tier; it pays for itself on a longer run. Without TinyCC (MIR alone, a pinned single CPU waits for its
  compile) the row is 1.93 ms. A run that stays interpreted until it is long enough (a lazy TinyCC, as W717 did MIR) would
  remove the 0.2 ms from short runs; a run on threads needs the native code at once (`native_ready`), so it would not help
  the thread rows.
- **`.xppautx` made on a first run, 0.05 ms** (W791): `mkdir` twice, the `.gitignore`, and the folder walks around them
  (about 30 syscalls). Only the first run of a model folder pays it; not removable without dropping the folder.
- **A file read in pieces opened once more to find its end**: `for_each_chunk` (copy_into, the solutions index) asked for
  a second piece after a short one. Fixed: a short piece is the last (4 syscalls and two buffers less per file read;
  0.03 ms of the row).
- Left as designed: two `std::filesystem::canonical` (22 `readlink`s, 0.01 ms), the stale sweeps of the scratch parent and
  the probe of the autoX folder (two `opendir`s), the Sink's temp file and rename for each run file (W739/W865), the
  link checks of every file (W731, security: unchanged).

Threads. The rows pinned to 4 cores (the series' `a.cores[:threads]`) take 1.48 ms at 4 threads and at 1 thread, cold,
and 1.28 warm: the worker pool (`AutoxParallel`, a `clone3` and the workers' malloc arenas' 67 `mprotect`s in the window of an
equilibrium run, which has no mesh) costs nothing measurable here, so it is left alone. The rows are not pinned to one
CPU in run.py but to the first N cores.

run.py pass 1 (one repeat per row): ratios 1.33-1.55 for 12 of the 16 rows, 1.85-2.48 for four noisy ones (the first
diagram row, the second-thread rows; the same rows were 1.2-1.5 in W892's pass and 1.5-1.8 before it). The one
steady row in the pinned harness is 1.24x W617; run.py's rows are higher by what its own driver adds around the
window, which I did not trace. Not at +25% in run.py: the cause measured is the first compile above.
