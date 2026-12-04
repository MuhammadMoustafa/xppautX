# xppautX — rules for every agent

Shared by every agent that works in this repository (Claude Code and Codex).

**Where rules live.** A rule that more than one agent must follow (Claude
or Codex, coordinator or card agent) goes in this file, `AGENTS.md`, never
only in `CLAUDE.md`: Codex does not read CLAUDE.md. `CLAUDE.md` is one line,
`@AGENTS.md`, plus notes that are only for Claude Code. Long procedures
the coordinator uses sometimes stay in skills; this file holds the rules
every agent keeps and the lines that say when to use each skill.

Fork of XPPAUT 8.x being modernized. See README.md for the plan and layout.

## Workflow (the coordinator follows these without being asked)

- New request, including one that comes up while a task runs: a new card and
  GitHub issue at once (Cards: names and issues). A running card never
  grows. (skill: task-board)
- Before starting a batch, and before each card added to a running one: read
  both pools' limits fresh (Claude: the app's usage; Codex: the task-board skill's
  `codex_limits.py --probe`, since a reading from an old session log is stale),
  propose the batch with each card's pool, model and the readings, and wait for
  a yes. Codex is a full pool, not a fallback: a card goes to the pool with room,
  and a proposal that names no Codex card says why (maintainer, 2026-10-31: a
  batch of eight Claude cards was started with Codex at 20% of its week).
  Cards the coordinator opens from its own findings start at once, the limits
  read and a note of what started where in place of the proposal (maintainer,
  2026-11-10: "the cards you open start them").
  (skills: task-board, task-ladder)
- Pack cards when it saves time (maintainer, 2026-10-14): ready cards that
  suit one agent (small, the same files or area, the same gates) go to one
  agent in one worktree, one card after another: one build, one gate run,
  one review. Each card keeps its own issue, its own commit (named with its
  title) and its own roadmap row; a packed card that falls short does not
  hold back the others. The batch proposal names the packs.
- A card agent reports done: review it, simplify the diff, then merge. Never
  merge an unreviewed branch. (skill: task-review)
- A push is asked for, or a batch of cards is finished: run the push tier,
  push, close the issues with their commits. (skill: wave-push)
- After every push: read that push's CI run (`gh run list --branch master`, the failed
  job's log) before the next report, say its state in the report, and fix a red job at
  once; local gates are not CI (maintainer, 2026-11-10: master was red on macOS and
  not noticed, "multiple times").
- A design question is open: list the questions with the count, then settle
  them one at a time with the count remaining. (skill: settle-design)
  The outcome goes to a GitHub Discussion. (skill: design-discussions)
- Work handed to Codex: skill delegate.
- A UI decision is made by looking at it, never from a description: the coordinator shows
  the maintainer mockups or screenshots of the real page (each width of docs/ui-v2.md's
  responsive rules, light and dark) before a UI design is settled, and a card that changes
  what the page looks like is reviewed the same way, judged for UI and UX, not only by its
  checks (maintainer, 2026-11-07: "No blind acceptance without seeing the UI itself").
- Mockups and what is kept of them (maintainer, 2026-11-23): a design that changes the page is shown on the real
  page (CSS and a script injected through the DevTools protocol, real data and fonts, as
  docs/studies/ui-review-2026-11-07 did); one the page has nothing of yet is drawn on a claude.ai design canvas (an
  Artifact), where the maintainer looks and comments from any device. The repo keeps the record, in
  docs/studies/ui-review-<date>/: JPEG pictures of the chosen design at each width, light and dark (one picture of
  today against the chosen one may stay), and a README naming each decision and its card. A picture of a rejected
  option is deleted once the decision is made, the sources (scripts, CSS, `.dc.html`) once the decision's cards
  merge, and the canvas once its pictures are in the repo; the decision's Discussion links the folder.
- A tiny edit (a few lines, a flag, a constant, a docs line, a driver tweak) is the
  coordinator's own: done and committed directly, gated by what it touches, with no
  card, issue or agent (maintainer, 2026-10-21). Cards are for real work.
- Well-defined work goes to cheaper models (Haiku, Sonnet, Luna) by the ladder; after
  a comparison run, a Haiku agent writes its report with plots, showing which program
  did best (maintainer, 2026-10-20).
- Models that check or compare xppautX (tests/autox/, the comparison) are real
  published models, the paper, equations and parameter values cited, or a named
  AUTO-07p or XPPAUT demo (a model published as code counts); never one invented to reach a case. The made-up models
  already in tests/autox/ stay beside the published ones: the redundancy checks accuracy. A brief that needs a
  model says "stop and report if no published one is found" (maintainer, 2026-10-29; W537, #602).
- The comparison (W354): XPPAUT's and AUTO-07p's sources are never edited; a problem
  there is recorded (docs/xppaut-findings.md, docs/auto07p-findings.md). An xppautX
  bug or improvement it finds is fixed on its own card, reviewed and merged, then the
  comparison binary is rebuilt (tools/comparison-setup.sh --build) and every xppautX
  run repeated; a program whose code, options and inputs did not change is not rerun
  (W452), and the unit of a rerun is one workload (W699: a driver fix reruns only the
  workloads whose keys it changes, in the same results folder, never a new one). No heavy job of any kind runs while a timed series runs. Every issue and
  fix found goes into the final report's "Issues found and fixes made" (make_report.py's
  SERIES_CARDS) (maintainer, 2026-10-20/21).
- A timed run waits for green CI (maintainer, 2026-11-29: "Don't start pass before confirming that ci is green"): a comparison pass or
  any timed series starts only after the CI run of the commit its binary is built from has completed green on every job; a local
  verify.sh is not CI. A comparison series is five complete passes (W902), and between pass 1 and pass 2 the code is audited
  (architecture, duplication, quality, performance), its findings carded and done, then a pass is run and compared (maintainer,
  2026-11-28/29).
- A release ships with every problem its runs found closed (maintainer, 2026-11-17: "any problems
  detected by the release should be closed before the release"): a failure or a FLAKY in the release
  run or in CI on its commit holds the release; each gets its card, is fixed and merged, and the tag
  is set again on the fixed commit. Before tagging, release.yml runs as a dry run (workflow_dispatch
  on master: every platform's build and checks, nothing published).
- Every issue a run finds is resolved (maintainer, 2026-11-11): a comparison, timed or check run that
  turns up a problem of ours (a wrong number, a slowdown against the frozen run or another program,
  a memory growth, a driver bug) gets its card at once and is worked to a fix, never left as a finding;
  the affected workloads are then rerun. Only a measured cause outside xppautX (XPPAUT's or AUTO-07p's
  own, the machine) closes a card without a fix, and it says so with the evidence.
- Nothing waits on a merge (maintainer, 2026-11-17: "don't hold everything ever again to wait
  for merging"): while a card waits for the maintainer's yes (screenshots, a question), ready cards
  start, and a card blocked only by it starts on a branch cut from its reviewed tip, rebased once it
  merges.
- Before any merge, push or report to the maintainer: the background-task
  register holds no finished work.
- Before each release, and after a card that changes a flow (tools/walkthrough.mjs names them): run `node tools/walkthrough.mjs` from the repo root after `make -j4 xppautx`; the maintainer reviews its pages (build/walkthrough/index.html, one per flow), and its findings become cards (W861).


## Code quality

The rules every change keeps (maintainer's decisions), each with what
enforces it; "review" means no check can, so the reviewer reads for it.
The sections below give the details.

| Rule | Enforced by |
|---|---|
| One codebase: every rule here and every cleaning, unification, limit lift or refactor covers all of core/, autoX's files included (autox_*, xAutox, setubv*, gogoautox, diagram); vendored means third_party/ only, and autoX's translated Fortran is ours: a numerical routine's shape may stay only where changing it would change the numbers, and everything around it (sizes, memory, files, logging, errors, state, helpers) follows every rule; a card that leaves a part of core/ out says so in its row, with the reason and its follow-up card (maintainer, 2026-10-11: W243 lifted every limit but autoX's; W301, #359) | review (the reviewer greps autoX's files for every operation the card touched); autoX's numeric baseline (W299) |
| One behaviour, three front ends: a decision is made once in the core, and the window, `--server` and `--silent` (and `--convert`, `--check`) differ only in how it is shown (a dialog, an `ask`, the terminal); a bug found in some modes only is fixed where the logic split, never per mode, and its check runs in every mode; only presentation itself (the OS file picker, the window's menu, terminal input) is a front end's own (maintainer, 2026-10-11; W304, #363; W305, #364) | review; servercheck in each mode |
| Single source: one module owns each kind of operation (memory, logging, text, files, dialogs, numerics); a new helper goes into its owner, two copies are merged (Conventions); no logic is written before the common files and the code are searched for it, and the report says what was searched and reused (maintainer, 2026-10-01; Task agents) | dupcheck (textual copies); review (the same algorithm in other words, and the report's search) |
| One name per thing: no namespace alias, type alias, using-declaration or renaming #define of our own names (W113) | aliascheck |
| xppautX's own continuation is called autoX (lowercase a, capital X, like xppautX; lowercase even at a sentence start): in what a user sees, in the protocol and our files (`autox.*` commands and events, the session's `autox/` members) and in the code (`autox_*`, `Autox*`, `AUTOX_*`); "AUTO-07p" (Doedel's) and XPPAUT's AUTO (AUTO2000) keep their names wherever they mean those programs, as do XPPAUT's own option spellings (`AUTOXMIN`, `AUTOVAR`) and C++'s `auto` keyword; no old name is kept as an alias (maintainer, 2026-11-02; W599, #666) | review; grep for `\bAUTO\b` and `auto_` in a diff |
| Onion rings: core's modules sit in rings, kernel (pure helpers: errors, memory, text formatting, math), domain model (expressions, the Model, the parsers given text), domain services (integrators, autoX's numerics, analysis), application (the Session, commands, plot data, session files, export), outside (front ends, HTTP, window, WebView, Win32, the file system, log sinks); a file includes only its own module and inner rings, never another module of its ring nor an outer ring; what an inner ring needs from outside (asking, progress, cancel, files, logs) is an interface it owns and the outer ring implements: a table like XppUi where the front ends differ, else data the outer ring passes in and takes back out (W741: the loader's "Allow always" answers, `PathApprovals`) (maintainer, 2026-11-13: "no file include any file from the same or above level ... Something like the onion arch"; Discussion #808; W728, #806) | depgraph's `--check` (W728; the allowlist names each remaining include's card) |
| A unified pattern, the onion kept clean: a new feature is built on the mechanism a feature of its kind already has, never a second one beside it (W775's workflows run through W774's batch runner, so the step indicator, the one replace answer and the stop at the first failure serve both); what composes the core's operations (a batch, a workflow, an export of several files) belongs to the outer ring that composes them: the core's commands stay atomic and the inner rings never learn of the composition, so --server, recordings and Python reach the same result with the same commands; before designing a feature, the design names the pattern it reuses or why none fits (maintainer, 2026-11-16: "aim for a unified pattern, we want to keep our onion architecture clean"; W775, #855) | review; depgraph's `--check` |
| No global state: what a load makes is the Model's, what a run changes the Session's, passed as `Model&`/`Session&`; the session list is the only global (W47) | globalcheck (external and internal-linkage state, each baseline line with its reason, W120), sessioncheck |
| No fallbacks: our own files and commands load and accept only what they hold, a missing or bad piece is a shown error, no code for older files of ours; importing a foreign format is fine | review (W116) |
| Our files load all or nothing: one read pipeline parses the whole file, checks every line and value, then applies in one step (W125); a bad value in any file stops the load with the file, its line and the value, and nothing is applied: .ode, .odex, .set, .par, .ic, .snapx, .recx alike (maintainer, 2026-10-01; .autox and .autoset went at W155: autoX's files are the session's autox/ members) | review (W125) |
| No unexplained literal or default: a limit, id, interval or default is a named constant in its owner, with a one-line reason; what the page needs too comes in `hello` | review (W118, W121) |
| A choice is named: an option, dialog or protocol field or file key that picks one of several things takes a named value, a yes/no is a boolean, and no number or sign stands for a choice (XPPAUT's negative Total for "forever", `@ range=1`); XPPAUT's spellings are read on import only. XPPAUT's set of options is not a limit: an option that is missing or makes no sense is proposed to the maintainer (maintainer, 2026-10-15; W381, #443). A choice's label is its name, underscores shown as spaces and a capital first letter, derived and never written apart, so the menu, the files, the protocol and the manual share one vocabulary (maintainer, 2026-10-24; W381's decisions in docs/studies/w381-choices.md); a file format's label is its name as written, lowercase without the dot (csv, npz, pdf), the one exception (maintainer, 2026-11-08; W653, #726); a program written in a language is named by the language, never its extension (python, julia, matlab: `jl` and `m` say nothing, and `m` is two languages'), so each value names the format of the file written (`--convert --to odex` or `--to python`) (maintainer, 2026-11-15; W764, #843) | review |
| Data formats agree: every format of stored data (.dat, CSV, CSV.gz, NPZ, the page's numbers) writes each value as the shortest text that reads back as exactly the stored value at the store's precision, so two formats of one run never differ in digits (maintainer, 2026-11-06; W613, #681) | review |
| Every option has a key and a place: each option row has its key in its `.odex` `options {}` group and a place in the UI; the UI shows the options grouped as the syntax groups them, each panel or menu named after its group (its label derived from the group name, like a choice's), the groups and the options in each in the option table's order (`option_groups`, core/model_options.h); a new option lands in both at once (maintainer, 2026-11-06) | review |
| Security is designed in wherever input crosses a trust boundary (maintainer, 2026-10-01): the HTTP server and its token (xpp_http.cpp: 127.0.0.1 only, every route checks the token in constant time), `/files` and the `file` command (xpp_files.cpp: base names only, no links, temp-then-rename), the page's bound calls (`__xppFileDialog`, `__xppCloseWindow`), anything that starts a process (`XPPEDITOR`), temp folders, and every reader of a file a user may have been sent (.ode, .odex, recordings, our session files): no path outside its folder, no unbounded allocation or recursion from a value in the input, no shell built from input. A card that touches one says in its report what it checked and what an attacker could still do | review; asancheck and valgrindcheck for memory errors |
| Errors are values: a computation returns an `xpp::Error`, the command that ran it shows it once (W63) | review |
| Every error names its file and line (and the source line): read from a file, the file and its line; caused by a model line at run time, that line; from a command, the command (in a recording, its step's line); one error value, one renderer, one event (maintainer, 2026-10-01; W140) | errorcheck (W140: none without a place, outside its allowlist), review |
| User text is quoted, a choice never: in every file of ours and in `--server`'s text form, anything the user names or writes (window, curve and key names, labels, titles, paths, set names) is a double-quoted string even without spaces, shown and referenced exactly as written; choices and keywords are bare one-word tokens; a color is always a quoted string, a name and `foreground` too ("red", "foreground", "#ff0000"; maintainer, 2026-10-25, W494) (maintainer, 2026-10-24; W381 decisions) | review |
| Commands, not letters: the program is driven through registry commands; a key binds one command and is one key (a single key or a modifier combination), never a letter sequence or chord, and there is no XPPAUT key preset; a command is atomic (all its values checked, then applied, or nothing changes), and asks nothing whose answer can be an option (maintainer, 2026-10-29; W534, #599; W535, #600; W536, #601) | review; servercheck |
| A window is named, never numbered: every graph and autoX view has a name (defaults `main` for the first graph, `graph_1`, ..., `diagram_1`, ...), unique while open, the user's text with spaces allowed; the protocol, files and recordings reference windows only by name, and an unknown name is an error (maintainer, 2026-10-14, W308 question 6, #367; defaults 2026-10-24; W353) | review |
| Every stop says why: a computation that ends before what was asked (an integration, a sweep, an autoX branch, a search, a shoot, a fit) reports why, once: what stopped (the variable and t, or the autoX point and branch), the option that caused it with its value, and the model line where there is one; no silent `break`, nothing only at DEBUG (maintainer, 2026-10-24: debuggability is a core value; XPPAUT stops without saying what went wrong; W480, #543) | review; servercheck triggers each kind of stop and checks its message (W480) |
| The simplest clean way: before the report (the agent) and before the merge (the reviewer), ask "is this the simplest, cleanest way to do the job?"; no over-engineering: no layer, class, registry or option where a function or a value does, and the report names a simpler way it rejected and why (maintainer, 2026-10-15) | review |
| YAGNI: nothing is written for a use that does not exist yet (a parameter nothing varies, an option nothing sets, a hook nothing calls, generality one caller needs); a shared abstraction is made when a second card needs the same thing, and that card does the refactor (maintainer, 2026-10-15) | review; deadcode.sh, deadcheck.py (what nothing calls) |
| No dead code | deadcode.sh, deadcheck.py |
| Safe C++: RAII, std containers, `xpp::format`/`xpp::log`, the I/O readers and writers, `static_cast` | unsafecheck, alloccheck, formatcheck, literalcheck, filecheck, stdoutcheck |
| An array's size has one source: a size the input can exceed (a formula's length, a model's variables, states, reactions or parameters, the curves or windows a user adds) is a `std::vector` sized once from the input, outside the hot loop, never per step; a size the method fixes (256 colors, 4 interpolation points, 3 axes) is a `std::array` of a named constant; a function that writes into a fixed array checks its own bound, never trusting its caller's count (maintainer, 2026-10-15; W371 found a .ode whose 120-term table formula overflowed `command[200]`, W372, #434) | review; asancheck |
| C++ API: `extern "C"` only where C really calls in (W109) | externcheck |
| A memory or thread error is fixed, never suppressed | asancheck (with UBSan), tsancheck |
| Builds with 0 warnings on WSL gcc 15, UCRT gcc 16 and clang | `WERROR` is on by default: every build passes `-Werror`, so any warning of any compiler fails it (W401; `WERROR=0` is for a compiler we do not test and for `tools/warnings.sh`'s count; a vendored object that warns is silenced per object in the Makefile, with its reason); the merged tip is built with UCRT and clang64 too (gcc 16 alone flags a discarded `std::expected`, clang alone a namespace self-alias) |
| Numerics change only on purpose, and are the same on every CPU, system and compiler: `xpp::math`'s correctly rounded functions, never the C library's, and no FMA contraction (W159) | examples md5s (one baseline, every platform), goldencheck, odexcheck, mathcheck |
| What is ours and what is XPPAUT's is recorded as it changes, so it never needs a review from the beginning (maintainer, 2026-10-01): a card that changes what a user meets adds its line under Unreleased in CHANGELOG.md (W149), one that changes what an XPPAUT user meets (new, changed, removed, a limit lifted) updates its row in docs/xppautx-vs-xppaut.md (W148), one that fixes a bug of XPPAUT's own adds its entry to docs/xppaut-findings.md (below); each with its card | review (at merge) |
| Tests check data, never pixels, and never pass or fail on machine speed (W58); a check waits for a condition, never for a time (maintainer, 2026-10-02: a sleep is not a synchronisation): a sleep in a check is only the poll interval inside a wait for a condition, or a lower bound proving something does not happen, its reason beside it | review; sleepcheck (W166) |
| Every XPPAUT `.ode` model must load, convert (once, to `.odex`) and give the same results as XPPAUT (maintainer, 2026-10-07): a card that touches the parser, the converter, the solvers or a numerics option keeps `odexcheck` and `examples_check` green; a deliberate difference is recorded in docs/odex-quirks.md and docs/xppautx-vs-xppaut.md, never left as a silent change | odexcheck, examples md5s, goldencheck; review |
| Agents stop only their own processes, by PID, never by name | review |
| Every Python script runs through the repo's uv environment, `uv run --locked python ...` (pyproject.toml, uv.lock), never a bare `python3` or `python`: in the scripts, the checks, CI and the docs alike, so one interpreter and one set of packages (numpy included) serve every script (maintainer, 2026-10-20; W443, #506, moves the existing calls) | review |
| A bug, wrong result or arbitrary limit found in XPPAUT itself is recorded in docs/xppaut-findings.md (for the paper), with its evidence and the lines in XPPAUT's own source, never our refactored code, as relative links into the local, git-ignored copies `reference/xppaut-8.0` (the 8.0 source xppautX was forked from, `git archive c021b51`) and `reference/xppaut-master` (XPPAUT's GitHub master), e.g. `[load_eqn.c:1544](../reference/xppaut-8.0/load_eqn.c#L1544)` (maintainer, 2026-10-01); the index number links to its entry, and every card and commit links to its GitHub issue or commit (maintainer, 2026-10-01); a bug in AUTO-07p itself goes to docs/auto07p-findings.md, citing reference/auto-07p's source (a local, git-ignored copy), while XPPAUT's AUTO (AUTO2000) stays in docs/xppaut-findings.md and a deliberate difference in docs/auto-references.md (maintainer, 2026-10-14; W367, #429); accuracy comes first: where AUTO-07p or XPPAUT gives a wrong result (a label that is not there, say), xppautX does not follow it but fixes it, changes the baselines on purpose and records the difference (maintainer, 2026-10-25; W458, #521); a point that is in dispute (a label one program has and another lacks, or a label a change adds or removes) is called real or spurious only by a check independent of both programs, from the model's own equations (numpy/scipy: an equilibrium's Jacobian eigenvalues, a cycle's Floquet multipliers from its monodromy matrix), never by agreement with AUTO-07p or a finer run of the same code alone (maintainer, 2026-10-30; W547, #612) | review |

## Build (Linux builds and checks run under WSL; the Windows builds are native)

Nothing builds or checks in WSL over /mnt/c (maintainer, 2026-09-28):
WSL reads the Windows disk through 9P, several times slower, and runs
side by side there stalled. Commit, then run the build and every check
from WSL's own copy with `tools/wslrun.sh`, from Git Bash in the
checkout (the main one or a worktree):

    tools/wslrun.sh make -j4 xppautx test
    tools/wslrun.sh tools/odexcheck.sh
    tools/wslrun.sh uv run --locked python tools/servercheck.py

Windows-side tools (the MSYS2 builds, web2, web2check against
xppautX.exe) run from Git Bash on the checkout itself, as below.

The reviewer's full check (build xppautX, smoke-test checksum, print
the metrics), once on a wave's merged tip; agents never run it (their
tier is below):

    tools/wslrun.sh tools/verify.sh

and amend the commit if it fails. `tools/wslrun.sh` (W84) runs a check
script in WSL against the checkout's HEAD from a git clone on WSL's own
filesystem (~/.cache/xppautx-verify/<checkout folder>, build/ kept
between runs): verify.sh read over /mnt/c took 22-25 minutes, from
there 6.5-9.5 (once 22, just after WSL had started up; the cause is
not pinned down). It refuses a checkout with uncommitted changes, since
only HEAD would be checked. A check run in place over /mnt/c
(`wsl -e bash -lc "cd /mnt/c/..."`) still works but is not used.

Gates come in two tiers. Every task (the agent, in its worktree): a
clean build with 0 warnings (`make`: -Werror is the default), the unit tests, web2's
typecheck, and only the checks the task touches, run directly (the
examples md5s, goldencheck, servercheck, autoxcheck, odexcheck, `node
tools/web2check.mjs --only <the task's sections>` when web2 changed).
Agents never run verify.sh (maintainer, 2026-09-28): five agents each
waiting their turn at it, one at a time, left the last one idle for 40
minutes. The reviewer merges a wave's finished branches one after
another (rebuilding web2/dist on a conflict there, with web2's checks
and the task's web2check sections) and runs verify.sh once on the
merged tip (`--no-source-checks` when only `web2/` changed: the source
checks rebuild and relink the whole core and cannot see web2, and CI's
`source` job runs them on every push), and on the same tip the full
`node tools/web2check.mjs` from Git Bash against the UCRT build, through
tools/heavy.sh: verify.sh runs no web2check, and a core change can break
a section no card's review ran (W397, #459: W347's error place broke
four sections, found two cards later); a failure is traced to its
branch by verifying the branches alone. One verify.sh at a time (W84):
the script takes a lock (`flock`, $TMPDIR/xppautx-verify.lock) and a
second run waits for it.

At most three heavy runs at a time on this machine, across every agent
(W289, #347; two since 2026-10-11, three since 2026-10-14, the maintainer's call). The machine is a laptop: it hard-reset (Kernel-Power 41, an
unclean power-off, most likely heat) on 2026-09-29 under parallel
builds and checks, and twice more on 2026-10-10, about 40 minutes after
three agents (one Codex, two Claude) each built and checked at once,
each keeping "one heavy run at a time" for itself only. So every heavy
run, by any agent, Claude or Codex, the reviewer included, takes one of
the machine's three slots. This applies to the Windows laptop (WSL and
Git Bash). On the Ubuntu machine (W448, #511) builds and checks run
directly, without heavy.sh, since its locks are Windows folders and it
hangs there. There, every command that may use much memory (a build, a check, a
study script, any python a card runs) goes under a cap, one at a time, never several side by side:
`systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 COMMAND`. An uncapped job that runs
out of memory makes the kernel kill the desktop and the Claude app and log the maintainer out
(maintainer's machine, 2026-11-24 and 2026-12-04: four shooting studies side by side, one at 11 GB).
A timed comparison series is guarded instead by
`tools/comparison-setup.sh --ready` (W439: the performance governor and no
other process on the CPU), which the comparison's run.py runs before each
timed study:

    tools/heavy.sh [--alone] COMMAND [ARGS...]

- Heavy means a build (`make`, `mingw32-make`, web2's `npm run
  build`), a check script (servercheck, autoxcheck, webcheck,
  examples_check, odexcheck, goldencheck, sourcecheck, web2check,
  asancheck, verify.sh) and any timing or profiling run. Reading,
  grepping, editing and git are not.
- `tools/wslrun.sh` takes the lock itself before it goes into WSL, so a
  WSL check needs no `heavy.sh` of its own; a Windows-side build or
  check is wrapped: `tools/heavy.sh env "PATH=/c/msys64/ucrt64/bin:$PATH"
  mingw32-make -j4 xppautx BUILDDIR=build/ucrt`, `tools/heavy.sh
  node tools/web2check.mjs --only files`.
- Several commands in one turn: `tools/heavy.sh bash -c '...'`. A timing
  series runs `--alone` (it takes every slot, waiting until all are
  free) for all its runs, so no other agent's build skews the numbers.
- Waiters are served first come, first served (a ticket each in
  `xppautx-heavy.queue`), so a run that asks again the moment it lets go
  does not overtake runs already waiting.
- Never keep yourself busy with background `sleep` or `until` polls while
  waiting: a wait is the heavy command's own; check its output once it
  ends (2026-10-11: one agent left about 60 `sleep 1795` tasks behind).
- A slot is the folder `%LOCALAPPDATA%\Temp\xppautx-heavy.lock` (or `.lock.2`, `.lock.3`)
  (mkdir is atomic; Codex's sandbox writes there too), holding the
  holder's Windows PID, its command and folder; a waiting run prints
  "heavy: waiting for <command> (<folder>)" once and polls every 5 s. A
  holder that died (a reset, a killed agent) is noticed by its PID and
  its lock taken over, and so is a slot left with no PID for a minute
  (its holder killed between taking it and writing the PID); a PID that
  cannot be checked (a sandbox's tasklist failing) counts as alive. A lock taken inside WSL directly
  cannot be checked from Windows: take it from Git Bash, as wslrun.sh
  does. Inside the lock `XPP_HEAVY_HELD=1` is set, so a heavy command
  that runs another does not wait on itself.
- While waiting, an agent keeps coding; it never works around the lock
  (no build outside it, no deleting another run's lock folder).
- Builds still use -j4: the check scripts take their parallelism (builds,
  models at once) from `JOBS`, default 4, set once in `tools/jobs.sh`;
  `JOBS=N tools/x.sh` overrides it, never `nproc` (W418). The number of
  agents is not capped (maintainer, 2026-10-14): they code side by side, and
  only their heavy runs queue.
- One compiler cache (W411, #473): the Makefile puts `ccache` in front of
  CC and CXX when `command -v ccache` finds it, so a worktree's or WSL
  clone's first build compiles only what no earlier build of any
  worktree already did. There is one cache per side, the user's own
  (WSL's `~/.cache/ccache`, and Windows', shared by UCRT and clang64);
  its cap (15 GB) travels with the Makefile
  (`CCACHE_MAXSIZE`, which an environment value overrides: CI's), so
  nobody writes a ccache.conf.
  Paths do not matter (sources are relative, `CCACHE_BASEDIR`,
  `CCACHE_NOHASHDIR`), at the price that -g's recorded build folder is the
  first builder's. CI keeps one too (W692, #768): build.yml's builds
  install ccache (apt, brew, MSYS2's `ccache:p`), restore the latest
  `ccache-<job>-` cache into `build/ccache` (`.github/actions/ccache-restore`)
  and, only on master (`CCACHE_SAVE`, one env line in build.yml), save a fresh
  one under a run key at the job's end, even after a failed check, then delete
  the job's older caches of its prefix on that ref (`.github/actions/ccache-save`,
  `actions: write`; W716: every run used to add a cache, three pushes passed the
  10 GB limit and GitHub evicted master's), printing `ccache -s` (the run's own
  hit rate: the stats are zeroed after the restore). A ci/** branch restores
  master's caches and saves none. Each cap fits one job's whole build, so ccache
  never cleans up mid-run (1000 MB linux-core and linux-ui; 300 source-lto; 200 source-deadcode; 900 linux
  sanitizers; 800 windows-core; 700 macos sanitizers; 500 macos-core, macos-ui,
  windows-ui, windows-clang sanitizers; 400 windows-clang): the saved ones sum to
  6.0 GB (the old `source` job's 1000 MB, which held three builds, is the two caps of 300 and 200 MB, run 43534556462's caches being 130 and 50 MB), with the toolchain and apt caches under 8 GB. A `-ui` job restores its
  `-core` job's and a sanitizer matrix saves from its first shard only. release.yml sets
  `CCACHE=` (empty) and builds clean, as does `make CCACHE=`;
  `tools/heavy.sh --alone` sets
  `CCACHE_DISABLE=1` (wslrun.sh forwards it), so a timing or profiling
  series never meets a hit. `ccache -s` shows the hit rate, `ccache -C`
  clears the cache (the maintainer's call: it is every agent's).

The Windows build (UCRT gcc 16)
also runs on each merged tip: its libstdc++ marks `std::expected`
`[[nodiscard]]`, which WSL's gcc 15 does not. Pushes go in batches
(maintainer, 2026-09-30): several merged cards, one push, never one per
wave or card; the push's CI run (every platform: asancheck, the full
web2check, the Windows and macOS builds and tests) is the full tier, so it
is not run locally before a push as well, except when Actions minutes are
short or for what CI cannot see; a CI failure is fixed and goes with the
next batch. A push that changes only Markdown starts no run (build.yml's
`paths`, maintainer 2026-10-03), except docs/manual/ and docs/protocol.md,
which checks read; never `[skip ci]` a push with code in it. A new request that comes up while a task is
running gets its own task card rather than growing the running one.
Pushing closes issues: every GitHub issue whose card or task the pushed
commits finish is closed right after the push, with a comment naming its
commits (hash and subject); a card only partly done stays open, with a
comment on what landed.

Headless smoke test by hand (writes output.dat in cwd, expect 601 rows and
md5 58fed7a175a635010b7698da91dc4e4c for lecar.odex; lecar.ode gives the same
rows, but its .odex beside it is hand-edited, so opening it asks to replace it):

    tools/wslrun.sh sh -c 'make -j4 xppautx && ./xppautX examples/ode/lecar.odex --silent && md5sum output.dat'

Run it (opens its desktop window; `--browser` for the browser front end):

    wsl -e bash -lc "cd /mnt/c/gitRepos/xppautX && ./xppautX examples/ode/lecar.ode"

verify.sh also runs every example model through `xppautX --silent` and
compares each output.dat's md5 (CRs removed) with tests/examples.md5
(`tools/examples_check.sh`, ~30 s); a model that crashes or times out
fails it too. A difference means the numerics changed: rewrite the
baseline with `tools/examples_check.sh --update` only when the change is
intended, and say which models changed in the commit. The numbers are
the same on every CPU, system and compiler (W159, maintainer
2026-10-01): the transcendental functions are xpp_math's correctly
rounded ones (`xpp::math::exp`, `sin`, `pow`, ..., CORE-MATH vendored in
third_party/core-math, each built twice on x86, once with FMA, the copy
picked at run time; `tools/mathcheck.sh`, in sourcecheck, fails a direct
call of the C library's), and the build passes `-ffp-contract=off`, so
no target fuses `a*b+c`. One baseline, tests/examples.md5, for every
platform, macOS included, compared strictly (W235, #291: CI run 37720366396's
macOS job and the v0.1.0-beta.1 release run 37724372829's macos and
macos-x64 jobs each match all 183 outputs). A run with a differing model uploads its md5s and
the differing outputs as the artifact `examples-md5-<platform>`; the
programs are the artifacts `xppautX-<platform>` (kept 14 days, like the
sanitizer reports; the md5 artifacts 30: W44). A platform that differs
is a bug to trace (W159's way: the CPU flags and the compiler's target),
not a baseline of its own. Bessel `besselj`/`bessely` use the vendored musl implementation over
`xpp::math` (W163, #215), so they also give the same bits on every platform. From Git Bash:
`tools/examples_check.sh --bin xppautX.exe`.

`tools/autoxcompare.py` (W299, #357; it runs under the repo's uv environment, `uv run --locked python tools/autoxcompare.py`, numpy from uv.lock) runs `tests/autox/`'s descriptions of
all tstauto models and examples/ode models with autoX options through
`--server`, at 1 and automatic threads. It compares the diagram the session file
keeps (every point's parameters, states and eigenvalues, exact) byte for
byte (CRs removed) with the shared `.diagram.csv` baseline, naming the first differing point
and both lines; skipped models have explicit reasons. `--only MODEL,...`
selects descriptions. Use `--update` only for an intended numerical change;
it prints the models changed. verify.sh runs it in its second round, with examples_check and odexcheck;
every platform's core CI job uploads differences as `auto-diagrams-<platform>`.
The coordinator's checks after a wave of autoX cards (not verify.sh's):
`tools/autox-profile/diagram_diff.py` with a `LINALG=lapack` build (every description against the
baselines and AUTO-07p), and `tools/wslrun.sh tools/autox-profile/modeldb_check.sh build/OUT`
(W429, #491; W549, #614: ModelDB 267710's 20-point periodic run, `examples/ode/motoneuron6c.odex`, makes no
fold search and no step back in the default, LIBM=system and LAPACK builds: its parameter rises
monotonically from the Hopf point).

`tools/exportcheck.py` (W764, #843; run by verify.sh) exports each of a set of models on Runge-Kutta as a Python
script (`xppautX --convert MODEL --to python`), runs it with the repo's interpreter and compares its CSV with the
`output.dat` of `xppautX MODEL --silent` keeping doubles: exactly for a model of arithmetic alone (the same RK4 order, no
fused multiply-add), else to 1e-9 relative (xppautX's correctly rounded functions against the C library's, an ulp each); it also checks the header of a model on another method, the renames,
the refusals (a table, a delay, a shift, events, a map: what, the model line, no file) and `--to`'s words. Since W766 (#846) every
model runs in all three targets (`--to python`, `python_numpy`, `python_numba`; numpy and numba are in uv.lock for this) and the array models of
examples/ode the export accepts (lecdiff200, wave, lamprey, lecsimp2, itoy, toy_ok) run in each, python_numpy's header naming the slices it wrote; numba compiles
lecdiff200's 400 states in about 17 seconds, most of the check's time.

`tools/goldencheck.py` (W31c, run by verify.sh) drives `xppautX --server`
through lecar.ode and vanderpol.ode to write PDF (with a nullcline
and a direction field), SVG, kinescope GIFs and an array-print PDF,
and compares each byte for byte (CRs removed) with tests/golden/
(`--update` rewrites them); a difference names the file and its first
differing line. They guard the conversion of the output code's fprintf
calls (W32b, W33).

verify.sh's checks about the source rather than the build (UTF-8, the
scripts' executable bit, stdoutcheck, formatcheck, literalcheck, sessioncheck, mathcheck, the LTO
type check, the dead-code checks, the global state check, the duplication check, optioncheck: an option named outside the option table, W293) are `tools/sourcecheck.sh`; CI runs them once, in three jobs
of `sourcecheck.sh --only` (W722, so the two builds run beside the rest: `source`
is the rules and web2's dist/types/unit tests, `source-lto` the LTO link and the
option schema, `source-deadcode` the dead-code link and the global state check;
no `--only` runs all three, as verify.sh does), and its linux-core job runs `verify.sh --no-source-checks`. Every
platform runs the same behaviour checks against its own build (`<platform>-core`)
and web2check against it (`<platform>-ui`), for linux, windows and macos;
`windows-clang` runs windows-core's checks against a clang build (its
servercheck/webcheck/autoxcheck/examples run side by side, W41), and
`windows-clang-sanitizers` (a 6-shard matrix, each building its own ASan
binary: below) asancheck with clang, beside it; a check step runs even
after another one failed (only a failed build stops them).

The front end (`web2/`, the page at `/`; a `/v1/` or `/v2/` bookmark
redirects to `/`; design and plan in docs/ui-v2.md). The classic page
(`web/`) and its check `tools/webtest.mjs` were removed at T18. Building
xppautX never needs Node: `web2/dist` is built from `web2/src` and
committed. After editing `web2/src`, from Git Bash:

    cd web2 && npm ci && npm run build && npm run check && npm test && npm run typecheck
    PATH=/c/msys64/ucrt64/bin:$PATH mingw32-make -j4 xppautx BUILDDIR=build/ucrt
    node tools/web2check.mjs      # state-level browser checks against ./xppautX.exe
                                  # (--only desktop,files,live,million runs a part)

and commit `web2/dist` with the source. Tests read `window.__xpp`
(`state()`, `actions()`, `sent()`, `plot()`, `diagram()`,
`diagramEvents()`), never pixels. `tools/cdp.mjs` is web2check.mjs's
headless-browser driver; web2check.mjs runs from Git Bash, where Node and
Chrome are (not WSL), and builds nothing: it drives `./xppautX[.exe]`
(`--bin` to point elsewhere). Its browser downloads into
build/web2check-downloads/<pid> (W142: set once when cdp.mjs starts the
browser, removed when it closes, a dead run's folder removed by the next),
never the user's Downloads.
W13c (#126): `node tools/web2check.mjs --webview2 --only desktop,files`
starts the Windows xppautX window with an isolated DevTools port in
`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`, attaches to its actual page, and
stops its own process by PID. `help`, `updates` and `native` are also supported.
`files` runs the native-file binding checks with stubbed picker replies;
the OS picker itself remains a manual check. `desktop` omits table/values exports
and uploads, whose checks require browser picker/download setup. Other sections are refused in
this mode: their browser download or browser process lifecycle setup is
not provided by the window driver. `--only updates` uses a fetch stub
installed before load: newer, same, older, unavailable, missing, malformed
and hostile API replies need no GitHub network. WebView2 startup can be
blocked by an outer sandbox; an attachment failure is an error, never a pass.

A section a check fails in is rerun once (macos-ui, the slowest runner,
failed a different check nearly every time, always passing on a rerun,
W40): still failing is a FAIL, passing on the rerun is FLAKY (counted at
the end, not silently a pass). `XPP_CHECK_SLOW` scales safety timeouts for
a slow runner; it never scales a pass/fail budget (W58: performance is for
CI, not the program -- a check whose outcome depends on wall-clock speed is
a design problem, not a speed problem, and the program carries no code that
exists only to measure or slow it). Frame draw times, long tasks and Stop
latency print as `perf: <name> <value>` lines instead, measured but never
failed, from outside through CDP: `tools/cdp.mjs`'s `installPerfObserver`
injects a PerformanceObserver (long tasks) and a requestAnimationFrame
sampler into the page before it loads (`Page.addScriptToEvaluateOnNewDocument`,
so it needs no cooperation from web2/src), into `window.__xppPerf`, read
back through `Runtime.evaluate`; a frame's own draw time is not observable
from outside without the app's cooperation, so the gap before the next
animation frame stands in for it. A check whose *correctness* (not its
speed) needs a run still in progress uses a heavier model (W42's heavy.ode)
so that holds without racing the clock, and a check that can know its
stopping point ahead of time arms it exactly (`xpp::job::stop_at_rows`/`_point`,
the recording player's mechanism: docs/protocol.md "Playing a recording without an interface"),
in a one-shot `.recx --silent` subprocess.

`tools/deadcode.sh` (W24; sourcecheck runs it with `--check`, about a
minute) builds every object at -O0 with -ffunction-sections
-fdata-sections -fno-common into build/deadcode (`make deadcode`), links
xppautX from the objects, the Linux window library and the unit-test program
with --gc-sections, and lists by file the functions and file-scope data
no link keeps (reached through a pointer table counts as reached). A
function only a unit test reaches is listed too. `--check` fails on
anything not in the allowlist inside the script, each entry with its
reason: delete dead code rather than add an entry. Linux only (MinGW's
linker keeps every function, macOS's cannot print what it drops); a
function Windows alone calls is caught by the Windows build's link.

`tools/deadcheck.py` (W46a; sourcecheck runs it with `--check`, a few
seconds) reads the source for the dead code a linker cannot see, across
core/ (uses counted in core/ and tests/, comments and literals
stripped): a macro nothing expands, a type nothing names, a struct field
nothing reads (only ever assigned counts as unread), a declaration with
no definition, a declaration repeated in a second header or again in a
.cpp (it lives only in the header of the file that defines it), `#if 0`
or `#ifdef` of a macro nothing defines (or one the file always defines
just above), commented-out code (a comment most of whose lines read as
statements; a comment that explains stays), a header nothing includes or
with nothing in it. `--check` fails on anything not in the
allowlist inside the script, each entry with its reason ("owner API" for
xpp_mem/xpp_io/xpp_files/xpp_log/xpp_math): delete dead code rather than
add an entry. Heuristic and line-based like dupcheck (a name that is also
a common word elsewhere reads as used). A .cpp's own unused macro and a
parameter set but never read are the compiler's (`-Wunused-macros`,
`-Wunused-but-set-parameter` in WARN, errors by default (-Werror), like
`-Wunused-but-set-variable`).

`tools/dupcheck.sh` (W30; sourcecheck runs it with `--check`, a few
seconds; `tools/dupcheck.py` does the work, `uv run --locked python tools/dupcheck.py`
with no wrapper also runs) is a duplication audit of core/: normalising
whitespace, comments and (for functions) identifiers, it lists duplicated
functions, runs of >= 16 duplicated lines and a struct/typedef defined
more than once (a declaration repeated in two headers is deadcheck's,
above). `--check`
fails on anything not in the allowlist inside the script, each entry
naming which W32 card (docs/roadmap.md) absorbs the copy, or "vendored/
numerical, keep" for a translated-Fortran/CVODE routine whose repeated
shape is the original source's own; merge into the owner rather than add
an entry. Heuristic and line-based (not a real C++ parser), so it cannot
see two implementations of the same algorithm written differently
(lu_factor/lu_solve vs. gauss_eliminate() vs. band_factor/band_solve, the three LU solves; gear.cpp's
eigen() vs. autox_lib1.cpp's autox_eigenvalues()): those were found by hand for the W30
audit note, not by this script.

`tools/aliascheck.sh` (W113; sourcecheck runs it with `--check`, a
second; `tools/aliascheck.py` does the work) enforces one name per thing
(maintainer, 2026-10-01): it fails, in core/ and tests/, a second name for
one of our own names -- `using X = <our type>;`, `namespace a = b;`, a
`typedef` of our type, `using xpp::name;` inside namespace xpp, a
`#define` that only renames an identifier -- unless it is in the
allowlist inside the script, each entry with its reason; since W138 it
also fails, in web2/src, a renamed import (`import {a as b}`) and two
exported functions or consts of one name. Aliases of std::
types, new function-pointer types, typedefs of builtins and
`typedef struct {...} name;` definitions need no entry; the platform
shims and vendored CVODE/autoX names are entries. Use the real name.

`tools/depgraph.py` (W725, #803; sourcecheck runs its unit test and `--check`)
writes `docs/deps.html`, the include graph of core/ (and tests/): each header's
reach (how many core/*.cpp include it, directly or not), include cycles among
headers (`#pragma once` hides them) and among modules, the modules' arcs
weighted by include lines, a file search and the findings at the page's top.
Its MODULES table places every core file in one module with a reason; a file
it does not place fails the script with its name. The page is byte-stable,
so `--check` fails when it is stale: a card that changes includes regenerates
it, `uv run --locked python tools/depgraph.py`, and commits it.
Its LEVELS (W728, #806; Discussion #808) order the 18 modules innermost first, each its own level, the five rings
named groups of them: an include goes to its own module or a lower level, never the same or a higher one, and
INDEPENDENT pairs (protocol front end and platform) never include each other. ALLOWLIST names each remaining
include against that, its count and the card that removes it (W731 files, W732 session, W733 plot, W734 protocol
front end, W735 application, W736 expressions/model/integrators/analysis/autoX, W737 the rest); `--check` fails on
any other include against the levels, and when a count moved, so a card that fixes lines lowers its allowlist line in the same commit.
`tools/linkcheck.py` (W746, #825; sourcecheck's deadcode part, after the global state check) is the same levels checked at the link: each core object's undefined symbols (`nm` on deadcode.sh's objects) against the symbols the core objects define, a reference into a higher level or an independent partner counted per module pair against its own exact ALLOWLIST (each line its card; `--check --verbose` names every symbol and the file that refers to it), because a function a lower header declares and a higher file defines passes the include check.

`tools/iwyucheck.sh` (W729, #807; advice only, in no check yet, 3 to 6 minutes)
runs include-what-you-use over core/ and tests/: a compile database made from
`make -Bn`'s own compile lines (the Makefile stays the one source of flags),
`tools/iwyu.imp` (the gcc 15 libstdc++ fixes and our owners' private pieces),
and per-source advice plus `summary.txt` (per module what it would remove, add
and forward-declare, and each header's reach after it, by depgraph.py's graph)
in the git-ignored build/iwyu/. docs/studies/w729-iwyu.md has the numbers and
what is wrong for us (a platform's `#ifdef`, include order: apply with
`fix_include --noreorder`).

`tools/csscheck.sh` (W638; sourcecheck runs it with `--check`, a second;
`tools/csscheck.py` does the work) is the same rule for web2's CSS (maintainer,
2026-11-07: "the rule is unifications and no duplications"): it fails, in
`web2/src/css/`, a declaration block (two or more declarations) that two rules
of one media condition both write, a selector that two rules of one media
condition both start, a width breakpoint off docs/ui-v2.md's list (48rem
and 80rem, `max-width` as 47.99rem and 79.99rem) and a `z-index` that is not a
`var(--z-...)` layer of tokens.css. There is no allowlist: merge
into one rule with a selector list, in the owner's file (tokens, layout,
controls, values, panels, plot, player, dialogs, autox).

`make ltocheck` (run by tools/sourcecheck.sh, which verify.sh runs) links xppautX with LTO into build/lto
and fails on `-Wlto-type-mismatch`: an extern whose type or array bound
differs from its definition, which a normal build cannot see.

`make asan` builds xppautX with AddressSanitizer, LeakSanitizer and
UBSan into build/asan; `tools/asancheck.sh` (CI's `linux-sanitizers` job, not
verify.sh: it takes a few minutes) builds it and runs the smoke run,
every example, the unit tests, servercheck, webcheck and autoxcheck under
it (servercheck, webcheck and autoxcheck side by side, their waits doubled
by `XPP_CHECK_SLOW=2`), and fails on any report (written to build/asan/reports):

    tools/wslrun.sh tools/asancheck.sh

On Windows it runs with clang (below; `--no-leaks`: no LeakSanitizer
there), about 9 minutes:

    PATH=/c/msys64/clang64/bin:$PATH MAKE=mingw32-make tools/asancheck.sh --no-leaks --builddir build/clang-asan CC=clang CXX=clang++

`--only LIST` (W41) runs only some of the script's phases:
build,smoke,examples,unittests, then any of servercheck,webcheck,autoxcheck
(or the `checks` alias for all three; whichever of these are named run
side by side through `tools/side_by_side.sh` (W694: a log each, "NAME finished after Ns" as each
finishes, then the verdicts; windows-core, macos-core and windows-clang run their checks the same way)) -- `autoxcheck=SECTION+SECTION...` (the names
`tools/autoxcheck.py --list` prints) narrows autoxcheck to just those
sections. `autoxcheck-shard=INDEX/COUNT` partitions autoX's own section list
round-robin (one-based), so new sections are included automatically;
`autoxcheck.py --list --shard INDEX/COUNT` shows the partition without
running it. `--skip-build` skips the build phase even when `--only`
includes it, for a shard given an already-built tree. Default: every
phase, in order (the whole script; macOS still runs it this way).
Linux's `linux-sanitizers` has five shards (W180): smoke+examples+unit
tests, servercheck+webcheck, and three autoX partitions. All keep leak
detection. The baseline CI 37175547727 took 17 minutes: about four to
build, then examples and unit tests, then 568 seconds in autoX. Each
shard builds independently; measure the elapsed time and runner minutes
before adding further shards or a shared-build artifact.
`windows-clang-sanitizers` is a 6-shard matrix, each with its own build:
smoke+examples, unit tests, protocol+web together, and three autoX
partitions from the same owner as Linux's (W181). Combining the short
protocol/web jobs removes a repeated build to offset the extra autoX
partition. In CI 37177097317 the previous second autoX shard took 694s,
Windows core 590s and macOS UI 579s; splitting jobs below the critical
path cannot shorten the matrix by itself. Job labels describe platform,
compiler and scope; workflow_dispatch keeps the stable job ids above.
Shared artifacts must come from the same compiler and flags, and their
upload/download and dependency cost must be measured against the build
they save (W41's shared Windows sanitizer build was slower at the time).

`tools/asancheck.sh --no-leaks` (CI's `macos-sanitizers` job, Apple clang
on macos-latest) runs the same checks with LeakSanitizer's detect_leaks
off, since Apple Silicon runners do not support it; ASan and UBSan still
run there. The script is portable to macOS (nproc/sysctl, timeout/gtimeout,
md5sum/`md5 -q`), same as tools/examples_check.sh.

`make tsan` (W47e) builds xppautX with ThreadSanitizer into build/tsan; `tools/tsancheck.sh` builds it and runs servercheck and webcheck under it side by side (waits doubled by `XPP_CHECK_SLOW`), reports written to build/tsan/reports, and fails on any. It checks that the reader threads (xpp_http.cpp, the --server stdin reader) touch only the inbox and xpp_job's atomics. Linux only, a few minutes, not in verify.sh or CI yet; tools/tsan.supp only for code we do not own, a reason per line:

    tools/wslrun.sh tools/tsancheck.sh

The sanitizers do not see a read of memory never written; valgrind's
memcheck does. `make vg` builds xppautX at -O1 without sanitizers into
build/vg; `tools/valgrindcheck.sh` (W21; Linux, ~25 min on 32 threads, not
in CI or verify.sh) runs the smoke run, every example, the unit tests
(`TEST_RUNNER`), then servercheck and autoxcheck's sections side by side
under memcheck (`--origins`: also where a bad value came from, about
twice as slow, for fixing a report) and fails on
any report (build/vg/reports; tools/valgrind.supp only for code we do not
own). It sets `XPP_CHECK_SLOW=30`, which multiplies every wait of the
python checks (tools/xppclient.py).
`XPP_NO_THROTTLE=1` (core/xpp_job.h, W49) turns off `xpp::every`'s
throttling of progress events, so a check sees every intermediate event
on any machine instead of only on a slow one (servercheck's autoxinfo
checks run under it).

Metrics: verify.sh's `C++: N / M sources` (core/*.cpp over all core
sources). The tree builds with 0 warnings (WSL gcc 15, MSYS2 UCRT64 gcc 16
and MSYS2 clang 22):
verify.sh builds with plain `make`, whose default `-Werror` makes every warning
an error; `tools/warnings.sh` (WERROR=0) counts the warnings of a build by
flag and file, by hand or `verify.sh --clean-warnings`: CI does
not run it (W722), since it builds `-g -O2` with the same flags as linux-core's
-Werror build, so what it would count that build already refuses.

`sudo` inside WSL needs the user's password; apt installs must be run by the user.
Windows 10 1903 or later and Windows 11 are the only Windows versions supported (maintainer, 2026-10-24): the manifest's activeCodePage UTF-8 is relied on, conversions name `CP_UTF8`, and no code serves an older version.
The Windows-side gcc is MSYS2's UCRT64 (C:\msys64\ucrt64\bin, gcc 16: the
toolchain the release and CI's windows-core are built with; its binary
needs no MSYS2 DLL). Use it for the native
build, from Git Bash, into build/ucrt (objects of another toolchain must
not be mixed in):

    PATH=/c/msys64/ucrt64/bin:$PATH mingw32-make -j4 xppautx BUILDDIR=build/ucrt
    uv run --locked python tools/servercheck.py --server ./xppautX.exe
    uv run --locked python tools/webcheck.py --bin ./xppautX.exe

MSYS2's CLANG64 toolchain (C:\msys64\clang64\bin: clang, libc++, lld,
compiler-rt; W23) is a second Windows compiler, never the default: CI's
`windows-clang` job. CI installs it, and windows-core's and windows-ui's
UCRT64 gcc (W382), through `.github/actions/msys2-toolchain` (W41), a
composite action given the environment: it caches the installed tree
keyed on the month and the environment's packages file
(`.github/msys2-clang64-packages.txt`, `.github/msys2-ucrt64-packages.txt`),
as a single 7z archive (`%RUNNER_TEMP%\msys2-<ENV>.7z`) restored and extracted
with 7-Zip rather than through actions/cache's own directory caching --
that always tars a path before the runner's tar.exe extracts it file by
file, and on this tree (tens of thousands of small files) that alone took
over two minutes even on a cache hit; a single 7z file plus 7-Zip's own
(non-tar) extraction is seconds. The month in the key refreshes the
toolchain monthly, so CI's gcc follows the release's (release.yml installs
the newest each time); bump the packages file's version line to force a
fresh install sooner (a package bump, say).
The Makefile knows clang (`CLANG`: gcc-only
`-Werror=` names dropped, webview in C++17 for libc++). Build it into its
own directory, the binary at build/clang/xppautX.exe (dynamically linked:
run it with clang64/bin on PATH):

    PATH=/c/msys64/clang64/bin:$PATH mingw32-make -j4 build/clang/xppautX.exe BUILDDIR=build/clang CC=clang CXX=clang++

One file per platform (maintainer, 2026-11-14; W730, #809): what differs by
platform is never an `#if` inside a file. A module's header is its public
interface and its common `.cpp` the shared logic, written once; what differs
goes behind a small internal header of the module's platform primitives
(`xpp_files_internal.h`, `xpp_http_internal.h`, `xpp_window_internal.h`, ...),
implemented once per platform in `<module>_win.cpp` (Windows),
`<module>_posix.cpp` (Linux and macOS together) and, only where those two
really differ, `<module>_linux.cpp` and `<module>_mac.cpp`: Chromium's
suffixes, no others. The Makefile builds the files of its platform only
(`PLATFORM_SUFFIXES`), so every file compiles whole where it is built; a
difference of a line or two (a constant, a separator) may stay an `#if` in the
primitives header. windows.h is included only in `*_win.cpp` files (those
include no core header but their module's small ones: its macros clash with
core names like `max`, `MessageBox`, `VARTYPE`) and never in a header;
`core/xpp_win.cpp` holds only what two or more of them share (the UTF-8
conversion); every other Windows call is in the `_win.cpp` of the module that
uses it, under that module's own names, with no forwarding layer. A new platform file gets its module in tools/depgraph.py.

XPPAUT itself (the reference program, for comparisons and benchmarks;
maintainer, 2026-10-11: W248's agent took Windows XPPAUT for unrunnable
and skipped it):

- `-silent` (integration only) needs no X server, on either system;
  neither do any of xppautX's modes. XPPAUT's AUTO has no batch mode, so
  any autoX run in XPPAUT needs its window and an X server.
- WSL: built from reference/xppaut-8.0
  (paper/benchmarks/five-model-screen/build.py), its window on a private
  Xvfb, driven with xdotool (paper/benchmarks/auto/hopf_xppaut.py).
- Windows: the distributed XPPAUT 8.0, `C:\xppall\xppaut.exe` (32-bit
  cygwin, its X11 DLLs beside it), shows its window through Xming
  (`C:\Program Files (x86)\Xming`: start `Xming.exe :0 -multiwindow`, or
  XLaunch, then `DISPLAY=localhost:0`). W244's native UCRT build has its
  X11 stubbed: it runs `-silent` only, never autoX. Driving XPPAUT's keys
  needs an X client that reaches Xming's display, such as WSL's xdotool
  with `DISPLAY` set to the Windows host's `:0`, after Xming allows it
  (`X0.hosts`, or `-ac`). That route is untested: a card that needs it
  tries it, and reports what it found instead of skipping Windows.

## Cards: names and issues

Every unit of work is a card named `W<number>`, numbered in sequence in
docs/roadmap.md (the next free number follows the highest there), with a
GitHub issue created when the card is made and its `#NNN` in the roadmap row
(maintainer, 2026-10-06). One naming scheme only: no other prefix or letter
(`K1`, `NAV-A`, ...) names a card, in docs, commits, branches or reports.
A worktree and its branch are named from the card, `task/W<number>-<slug>`.
A fix that review sends back belongs to its card; follow-up work found by a
review is a new card with the next number, not a suffix. A card kept only
locally (no issue) is a defect: the review creates its issue.
A commit on a `task/W<n>-*` branch names its card by title and issue, `W<n>
<title> (#<issue>)` (or `Review: <what>` for the reviewer's): tools/git-hooks/commit-msg
refuses any other subject. The coordinator enables it once per checkout with
`git config core.hooksPath tools/git-hooks` (W394, #456).

## Task agents

Work is run as a task board (docs/roadmap.md, docs/ui-v2.md). An agent
(.claude/agents/task: the model and effort the task-ladder skill picks for
each card, passed with each start; default haiku at medium) implements one card in the worktree its brief names:

- Work only there, with every path in this file adapted to it; commit on
  its branch and stop. Never merge, push, touch master, or write to GitHub.
- Read "Code quality" at the top first: every rule there holds for your
  change, and the rows enforced by "review" are what the reviewer reads
  your diff for, since no check will catch them (no fallbacks, all or
  nothing loads, named constants, errors with their file and line,
  security). Every source is C++ already: a new core/*.c or tests/*.c
  fails sourcecheck.
- Security (maintainer, 2026-10-01): a card that touches a trust
  boundary ("Code quality"'s security row: the HTTP server, its token,
  `/files`, the `file` command, the page's bound calls, starting a
  process, temp files, reading a file a user may have been sent) is
  thought through as an attack, not only as a feature: what a hostile
  page, file or name could make it do. Say in the report what you
  checked; a weakness you found but did not fix is reported, never left
  silent.
- Docs move with the change: docs/protocol.md for the protocol,
  docs/manual/ for the UI (then web2's `npm run build`), CHANGELOG.md,
  docs/xppautx-vs-xppaut.md and docs/xppaut-findings.md as "Code
  quality" says, docs/odex-quirks.md for a new .ode quirk (and name it in
  the report: the reviewer posts it to the VS Code extension's issue).
- No duplicated logic, strictly (maintainer, 2026-10-01; "Single source"
  under Conventions): search before you write any logic, not only a
  helper (a parse, a check of a value, a conversion, a loop over the
  model's names, a file read or write, a format, an error built). First
  the common modules that own kinds of operation (xpp_mem, xpp_log,
  xpp_io, xpp_files, xpp_ui, xpp_math, xpp_error, xpp_util, the Model's
  and the Session's own files; web2's src/ for the page), then the whole
  of core/ (or web2/src) by what the logic does: grep the operation's
  words and the names it touches, not only a function name you guess.
  Found: call it, or extend it in its module. Not found: write it once,
  in its owner. Never a second copy, nor the same algorithm in other
  words. If the owner is outside your card's files, say so in the report
  instead of copying it. The report names what you searched for and what
  you reused or extended; a duplicate the review finds sends the card
  back.
- A card's change reaches all of core/, autoX's files included ("One
  codebase", Code quality): when it lifts a limit, unifies an operation
  or cleans an idiom, grep autoX's files (autox_*, xAutox,
  setubv*, gogoautox, diagram) for the same and change them too; a part
  you leave out is named in the report with the reason, never left
  silent.
- Gates: the per-task tier above. Iterate with `web2check --only <your
  sections>`; never run verify.sh, the full web2check or
  tools/asancheck.sh. Commit before `tools/wslrun.sh` (it checks HEAD
  and refuses uncommitted changes). The machine is a laptop that
  overheats (maintainer, 2026-09-29): build with -j4, and never run two
  heavy things side by side yourself (a build, servercheck, autoxcheck,
  web2check). Across agents, on the Windows laptop (on the Ubuntu machine
  builds and checks run directly, W448): every build, check or timing run goes
  through `tools/heavy.sh [--alone] COMMAND...` (Build: "At most three
  heavy runs at a time on this machine", W289), which waits for one of
  the machine's three slots (`tools/wslrun.sh` takes it itself); code while
  you wait, never around it.
- Keep token use low: read the parts of files you need (grep, `sed -n`
  ranges), pipe check output through tail/grep, never paste full logs.
- Leave no `until`/`while` sleep loops or background runs behind. Never wait
  on `pgrep -f PATTERN`: the waiting shell's own command line holds the
  pattern, so the loop matches itself and never ends (W591 and W602, 2026-11-02,
  each left one running); run the command in the foreground, or wait on its PID.
- Stop only your own processes, by their PID (`taskkill /PID`, `kill`),
  never by name (`taskkill /IM xppautX.exe`, `pkill xppautX`): that also
  ends the maintainer's own xppautX and other agents' runs.
- Background tasks are registered (maintainer, 2026-09-27): every
  background run (a command run in the background, a background agent, a
  server or program left running) gets a line in
  `C:\gitRepos\xppautX\.claude\background-tasks.md` (the main
  checkout's, whatever worktree you are in; local, not committed) the
  moment it starts: its id, what it runs, where, who started it and who
  closes it. Whoever closes it stops it or confirms it ended, then
  deletes its line. An agent closes its own before its final report and
  says the file holds none of its lines; the reviewer checks the file is
  empty of finished work before a merge, a push, and each report to the
  maintainer.
- Before the final report, squash work-in-progress and debug commits
  ("wip", "w", "dbg") into commits whose messages say what and why
  (Conventions' commit messages): the branch is merged as it stands.
- Final report: at most 15 lines: what changed, gate results as counts,
  anything unfinished or doubtful.

The reviewer (the main session) reviews, refactors, merges, runs the
verify.sh tier on a wave's merged tip, pushes when the maintainer says so,
and then closes the finished cards' issues (Build, above). A new roadmap
card gets its GitHub issue at once. Every card's review, before its merge,
does three things (maintainer, 2026-10-01): checks the card is met and
every "review" row of Code quality holds; checks the agent followed this
section (it stayed in its card's scope, searched before writing logic and
duplicated none: each new function or block in the diff is grepped for an
existing one, ran the gates its report claims, squashed its wip commits,
closed its register lines, moved the docs, reported what it checked at a
trust boundary), naming a broken rule in the card's note so the next brief
says it louder; and simplifies and refactors the diff even when it passes:
what the change does not need is removed (a dead branch, a flag nothing
varies, a check of what cannot happen, a comment that restates the code), a
new helper moves into its owner, code the diff copied is merged, a function
it made long is split, names say what things are. The behaviour stays: the
card's gates are rerun after it, and it is committed apart from the agent's
work as "Review: ...".

Models are named by family, never by version (maintainer, 2026-10-01), so
a newer one is used the day it ships: a Claude agent's `model:` is the bare
alias (haiku, sonnet, opus). Fable is never used, for a card, a review or
any other agent, unless the maintainer names it for that work (maintainer,
2026-11-13: W715 and W717 went to Fable off the ladder). Codex agents are a second pool (luna, sol;
never astra, which is token hungry, maintainer, 2026-10-01); Codex has no
aliases, so the newest listed model of a family is found with the
task-board skill's `codex_model.py <family>`. Which model and effort runs a
card, where it starts and when it climbs is the task-ladder skill's
(maintainer's rule: start each card on the cheapest model and effort that
may do it, and climb on the review's evidence). Haiku is a real step, not
a docs-only one: a small code card whose decisions the brief settles
starts on Haiku at medium effort, and a batch proposal says why a card is
not on Haiku when it is not (maintainer, 2026-10-17; Haiku 5.5 did W347,
W351 and W430 with no review fix). The reviewer reads both
pools' limits before a batch (the app's usage for Claude, the task-board
skill's `codex_limits.py` for Codex) and gives each card to the pool with
room, saying which in the batch proposal.

A Codex agent is a full card agent (maintainer, 2026-10-16). It follows
every rule of this section as written: it commits on its branch with the
`Co-Authored-By: OpenAI Codex <noreply@openai.com>` trailer, runs every
gate of its card itself (WSL ones through `tools/wslrun.sh`, the others
through `tools/heavy.sh`) and starts no background runs. The reviewer
starts it outside Codex's sandbox (`-s danger-full-access`), since the
sandbox reaches neither WSL nor git's metadata, with the task-board
skill's `codex_card.sh` and registers it; the `delegate` skill lists every
command between Claude and Codex. Two guards keep it to its card, and
neither is a sandbox, so the brief still states every rule:
- `.codex/rules/agents.rules`, Codex's command rules, refuses what only
  the coordinator or the maintainer does: git push, merge, rebase, reset,
  checkout, branch and the like; GitHub writes; stopping a process by
  name; recursive deletes; links; package installs; sudo. It cannot see
  a command wrapped in `bash -lc "..."` or `git -C <dir>`;
- `codex_card.sh`'s environment, which every command inherits, wrapped or
  not: a push to GitHub goes to a host that does not exist, git gets no
  credentials, and `gh` gets a token GitHub refuses. Codex cannot read
  GitHub either, so whatever it needs from there (an issue, a CI log) is
  saved into the worktree's `build/` first.

## Checks that can be trusted

Beyond the "Tests check data" and sleep rows of Code quality:
- A test never reads a clock to decide pass or fail (no `Date.now()` deadline, no elapsed-time assertion):
  it waits for the event (a command's `done`, a socket reply, a signal, a count
  reached). A timeout is only a safety limit that fails a hang; it never
  decides a result and never serves as a synchronisation (maintainer, 2026-10-07).
- Wait for a command's own completion signal, never for "not busy"; stop a
  run at a count, not by racing it.
- A check that was rerun and passed is reported as flaky (Build: FLAKY),
  never silently passed.
- The program carries no code that exists only to measure or slow it.

## Hygiene

- Paths used often (the frozen comparison run, the latest report, the references, the board's scripts) are in docs/paths.md: look there before searching, and add a path you had to search for (maintainer, 2026-11-06).
- A change to `#include` lines (or a new or renamed core file) regenerates docs/deps.html with `uv run --locked python tools/depgraph.py` and commits it; a new core file also gets its module in tools/depgraph.py (W725).
- Never a bare `git stash` (shared by every worktree); use a WIP commit.
- Never kill the maintainer's own running programs; never stop a process by
  name.
- Anything run with root or a password (package installs) is the
  maintainer's to run.
- Save lasting workflow rules the maintainer gives as memories, and add the
  ones other agents need to this file.
- Clean up after yourself: delete what you created for a check or a run
  (temp folders, test repos, logs, probe files, build output not meant to be
  kept) before your final report, and say "none left" in it. Put scratch
  work in the system temp folder or the session scratchpad, never in the
  repo or beside it. Files meant to be kept are named in the report. Never
  delete what you did not create.
- Name a card with its title, never its ID alone: write "T12 Rename the
  loader" (ID and title) in every message, report, commit body and issue
  comment, so the maintainer can follow without looking the ID up.

## Architecture of the split (phase 2)

- `core/xpp_ui.h` is the seam: an `XppUi` table of callbacks. Core code
  calls the historical names (`err_msg`, `new_float`, `redraw_params`,
  `TwoChoice`, `ALINE`, `set_color`, ...); those are dispatchers in
  `core/xpp_ui.cpp` with headless defaults. `core/ui_json.cpp` installs its
  own table before it serves a session. Adding a UI call from core: add a
  field, a headless default, a dispatcher, and a `j_` function in the
  `core/json_*.cpp` file of its responsibility (declared in
  `core/ui_json_internal.h`) with its entry in ui_json.cpp's `make_json_ui`.
  A call that acts on a Session's windows or data takes the caller's
  `xpp::Session &` as its first parameter, field and dispatcher alike
  (W47d6: `redraw_the_graph(s)`, `new_float(s, ...)`); the front end's own
  operations core code reaches with no Session (an ask, a checkpoint)
  take its client's, `xpp::json::client()`.
- State is grouped into structs, each defined by the module that owns it
  (W7c). What a run changes is a member of `xpp::Session`
  (core/session.h, W47c): `data_store` (storage.h, W32d: the stored
  columns, their rows and the current point; histogram and Fourier
  results borrow columns through `lend_columns`), `plot_windows`
  (many_pops.h: the graphs, the active one, the Simulplot list,
  draw_win), `frozen_curves` and `plot_export` (graf_par.h), the
  integrator's state, autoX's (`autox_state`: its options, and the
  `diagram`, read through `diagram_count`/`diagram_point`/
  `diagram_first`/`_next`/`_prev`; one run's own state is an `AutoxRun`
  (autox_state.h) that do_autox makes and the numerics reach the Session through,
  W595), the browser, the kinescope, the
  numerics and plot options, the parser's working state, `sliders` and
  `options_set` (which @ options a load gave, W119), the tables, the boundary conditions in use, and the
  drawing, label, array plot and animator state; a function takes the
  `xpp::Session &s` (or the part it uses) from its caller, never a
  current one ("No global state" below). What stays process-wide is a global of its
  owner: `program` (xpp_globals.h: interactive, version, tutorial),
  `batch_options` (xpp_globals.h), `xpp::log_settings` (xpp_log.h),
  `color_table` (colormap.h), `text_metrics` (xpp_ui.h), the command-line
  flags (comline.h). Include the owner's header, never redeclare
  anything `extern` in a .cpp.
  `core/xpp_util.cpp`, `core/browse_data.cpp`, `core/colormap.cpp`,
  `core/menus.cpp` hold pure code moved out of those files.
- Core structs that hold a window store an `XppWinId` (unsigned long); see
  `core/xpp_types.h`.
- `core/commands.cpp` holds `run_the_commands` (the `M_*` ids a model's
  `@ userbut` names, run through the registry's functions); the commands
  themselves are the registry's rows (core/commands_*.cpp, W529: no key, menu
  or letter table is left). A question's list of choices is `XppMenu` data in
  `core/menus.cpp`, shown as a `choice` ask by `xpp::ui.menu_choose`. Command
  logic is all core; `XppUi` only holds interaction primitives, window
  management and a few whole dialogs.
- `core/xpp_batch.cpp` holds `xpp::load_model()`, the start every mode
  shares, and `xpp::batch_start()`, the set-up with no interface (--silent,
  a unit test); what --silent runs is `core/json_silent.cpp`'s built-in
  script, played through the JSON front end (W56).
- `core/ui_json.cpp` + `core/xppautx_main.cpp` (`SERVER_SOURCES`) are the JSON
  protocol front end (docs/protocol.md). ui_json.cpp holds the `XppUi`
  table, the command dispatch (`handle_line`), the input classifier,
  script replay, install and hello; the rest is split by responsibility
  into `core/json_io.cpp` (output lines, input lines, the JSON reader),
  `json_prompts.cpp` (asks, messages, long loops), `json_state.cpp` (the
  state event, the data browser, value edits, the data subscription),
  `json_windows.cpp` (plot windows, pixels, kinescope, array plot),
  `json_autox.cpp` (the autoX window, its diagram data and options) and
  `json_ani.cpp` (the animation window), which share
  `core/ui_json_internal.h` (C++ only, namespace `xpp::json`; shared
  mutable state in one struct, `xpp::json::session`; file-local state in
  anonymous namespaces). When adding an `XppUi` field, give
  it a `j_` implementation too, and extend `tools/servercheck.py` for new
  protocol behaviour; `tools/verify.sh` runs it. Every command ends with
  `session.state` then `done`; a client waits for `done`. An event has a dotted
  `resource.event` name, declared in core/event_registry.cpp with its fields
  (`help events`); `hello`, `done`, `ask` and `exit` stay bare.
- `xppautX` (`make xppautx`) is one program: `core/xppautx_main.cpp` picks
  the desktop window (the default), browser mode (`--browser`, with
  `--no-open` to print the address only), `--server` (the protocol on stdin/stdout) or `--silent`
  (no interface at all: json_ui_silent plays json_silent.cpp's built-in
  script of protocol commands, W56). The window (W13a) is
  `core/xpp_window.cpp` (xpp_window.h, namespace `xpp::window`) over the vendored
  `third_party/webview` (built as its own object, `webview.o`, from
  `core/xpp_webview.cpp`, which includes it and adds `xpp::webview_create`:
  webview_create with the error it failed with, W35e; WebView2 through the SDK headers in
  `third_party/webview2` and webview's built-in loader on Windows,
  WebKitGTK on Linux only when `pkg-config` finds webkit2gtk-4.1, else a
  browser-only build; `WINDOW=0` forces that). On Linux (W13e) the window
  is a shared library, `libxppwindow.so` (xpp_window.cpp built with
  `XPP_WINDOW_PLUGIN`, webview.o and the icon, -fPIC, the only thing
  linked against GTK/WebKitGTK), embedded in xppautX by
  `tools/embed_bytes.cpp` and loaded from memory by
  `core/xpp_window_loader.cpp` only in window mode (`memfd_create`, then
  `dlopen` of `/proc/self/fd/N`; a temp file when the kernel will not
  map an executable memfd); it reaches the core only through the
  `XppWindowHost` table of `core/xpp_window_plugin.h` (linked `-z defs`,
  one export), so xppautX's NEEDED has no GTK and the one binary starts
  on any Linux. A failed load logs a WARN with the install command for
  the system (`core/xpp_window_hint.cpp`, from /etc/os-release; test:
  tests/test_window_hint.cpp) and falls back to the browser;
  `XPP_WINDOW_FAIL_LOAD=1` makes the load fail as if WebKitGTK were
  missing (modecheck). Windows and macOS link the window statically, the
  table filled at compile time. It opens maximized (W230; title bar,
  menu bar and taskbar kept), its restored size centred on the monitor's
  work area and shrunk to fit it (W13f, `place_window`). It shows the page the HTTP
  server below serves, navigated to the tokened URL itself (browser mode
  prints it; the window shows it nowhere). Threads: the core keeps the
  main thread; autoX collocation may use up to four threads including the
  caller. Workers touch only their own evaluation/scratch arrays, immutable
  model/table data and their assigned mesh blocks; shared condensation updates
  are replayed on the caller. The integrators stay serial. The web view runs its own UI
  loop on a thread of its own (WebView2 wants an STA thread with a message
  loop, GTK one thread that initialises and runs it), except on macOS,
  where Cocoa needs the main thread and the session moves to a second
  thread (untested); there a file Finder opens in xppautX.app comes as an
  open-documents Apple Event, which xpp_window.cpp handles (W91: the
  launch's is the model, `xpp::window::launch_document`, a later one opens
  as File > Open model; CI's macos-core checks it with `open -a`). Closing the window (its x; on macOS also
  Cmd+Q, the app menu's and the Dock's Quit, through `windowShouldClose:` and
  `applicationShouldTerminate:` added to webview's delegate classes; W59d,
  W110) never stops a computation: the window calls the page's
  `__xppQuit` (web2/src/desktop.ts, through webview_eval, as Help does),
  and the window stays. While the core is idle the page sends
  `{"cmd":"session.quit"}` and the core asks "Save this session
  first?" (the one leave question, model_switch.cpp's
  `xpp_session_may_leave`, as F Q does); while a command runs the page
  asks the same question itself (its wording, answers and keys from
  hello's `quit`, model_switch.h's `xpp::quit_question` and `LEAVE_*`: one
  source), the run going on: Cancel leaves it alone, Save session sends
  `{"cmd":"session.quit","save":true}` (the run stops, the session and a recording
  in progress are saved, then bye), Don't save calls the window's bound
  `__xppCloseWindow`, which closes it as below. A `{"cmd":"session.quit","save":false}`
  (scripts, --server clients) quits at once. When the window closes
  (Don't save, a page without the hook, or the core already exiting) it
  pushes the plain quit and calls `xpp::http::release()`, and ends the
  process after EXIT_GRACE even if a computation never reaches a
  checkpoint; the core's
  exit closes the window after a bye, and after an error leaves it open
  on the log until it is closed (xpp_http's at_exit waits for that, or
  Ctrl+C). If the web view cannot start (no WebView2 runtime, no
  display) xppautX logs it and falls back to browser mode. It has no menu bar of its
  own (W647: every menu is the page's; the page shows its Quit only in a browser, where `__xppCloseWindow` is not bound;
  macOS keeps only its app menu's Quit xppautX, Cmd+Q, and About): File > Open
  model and Reload (W61: loaded in this process, core/model_switch.cpp,
  once the command has returned; a failed load keeps the model before;
  Open model picks the file in the OS dialog below); a `file` ask
  opens the OS's own open or save dialog (W88: web2 calls the page's
  `__xppFileDialog`, bound with webview_bind and run on the UI thread by
  `pick_file` in xpp_window.cpp, and answers the ask with the true path;
  its filter is web2's `wildExtensions`; browser mode keeps the browser's
  picker, W90); Help > Manual and Keyboard shortcuts (web2's
  `window.__xppOpenHelp`, web2/src/desktop.ts, through webview_eval),
  and About xppautX (`about.open`, a page command: hello's `about` lines, its links opened through the bound `__xppOpenAboutLink`). The icon is `assets/icon.svg`, made into
  `assets/icon.ico` by `tools/make_icons.py`, compiled into the Windows
  exe by `assets/xppautx.rc`. `tools/modecheck.sh` (verify.sh) checks
  `--help`, `--browser` and `--no-open`, and on Linux with the window
  xppautX's NEEDED, the failed load and a load with no display. It carries
  `core/xpp_http.cpp` (HTTP + Server-Sent Events on
  127.0.0.1, threads, sockets; it includes no core header but the small
  APIs of xpp_mem.h, xpp_text.h, xpp_inbox.h and xpp_files.h, and the events it names, event_registry.h, and json_files.h) and
  `build/.../web_assets.cpp`, generated by `tools/embed.cpp` from `web2/dist`
  (W173, #225): the asset table, icon and Linux window library are C++
  spans in namespace xpp, declared once in xpp_assets.h. Both generators
  share embed_data.h and emit bytes: #embed warns with clang64 22's
  native WERROR flags (and with GCC 16 under C++23 -pedantic), so one
  mechanism is used everywhere without warning suppressions. The page
  is served at `/`; `/v1/` and `/v2/` redirect to `/`.
  `/files` (list, GET, streamed PUT of the model's folder) and the
  protocol's `file` command both go through `core/xpp_files.cpp`, which
  owns the name rules (base names only, no links) and the temp-then-rename
  write; docs/protocol.md "Files" is the contract. The
  protocol lines go through `out_line()` in json_io.cpp, which switches to
  xpp_http.cpp in web mode. Input never touches the core thread: reader
  threads (xpp_http.cpp, or the --server stdin reader, json_io.cpp's `start_stdin`) push lines into
  `core/xpp_inbox.cpp` (control and normal queues) and `read_line()` takes
  them from there; `--silent` starts no reader. Abort and Quit cancel the
  running job from the reader thread (`core/xpp_job.{h,cpp}`, by sequence
  number); computations ask `xpp::job::cancelled()` or go through the
  throttled checkpoints `my_abort()`/`byeautox_()`. ui_json.cpp's `classify()`
  says which lines are control lines; docs/protocol.md "Commands during a
  command" is the contract. Computations report how far they got to
  xpp_job (`xpp::job::report_rows` per stored row in integrate.cpp's `row_stored()`,
  which also feeds `XppUi.rows_stored` (web2's live `series` appends),
  `xpp::job::report_point` per autoX point in autox_evd.cpp addbif): a cancelled
  command sends `stopped` with that, and the .recx player replays the step's
  recorded `abort` by arming `xpp::job::stop_at_rows/point` before its
  computation (json_player.cpp `arm_step`, ui_json.cpp `arm_recorded_stop`). Rebuild xppautX
  after rebuilding `web2/dist`: the page is compiled in.
- `core/xpp_log.{h,cpp}` is the one logging module, quiet by default:
  `xpp::log(level, fmt, args...)` with ERROR/WARN/INFO/DEBUG, threshold
  WARN, raised by `--verbose`/`--debug`. The caller writes the newline;
  output goes to
  the settings' log_file if set, else stderr, which browser mode shows in the
  page's log. With a page, the terminal gets WARN and ERROR too, and every
  message at `--verbose`/`--debug` (`xpp::log_set_terminal`, W501): what the
  page cannot show, a closed page included. The other modes write once, to the
  sink. There is no `plintf()` any more (retired at W25, ~620
  call sites): there is one logging call, `xpp::log`, checked with
  std::format like xpp::format in xpp_io.h. Dynamic widths and precisions
  use nested replacement fields (`{:{}}`, `{:.{}}`); autoX uses the same
  checked formatting through `xpp::log_autox` (W172, #224).
  `err_msg()`'s headless default is ERROR. An INFO message additionally
  honours the model's own `@ quiet=1` (`xpp::log_settings.verbose`), what
  plintf() used to gate itself on. Picking a level for a new message:
  ERROR stops the action (a model that does not parse, a file that
  cannot be opened — usually via err_msg); WARN is a real problem that
  is not fatal (a duplicate name, a CLI usage mistake, a numerical
  warning); INFO is progress or a result a user reading `--verbose`
  output or the browser page's log panel wants (the startup banner,
  parser stats, a confirmation); DEBUG (`xpp::log(XPP_LOG_DEBUG, ...)`)
  is developer tracing, dumps and
  internal chatter nobody reads by default — when a message carries
  nothing at all (a bare "here", an unused value dump), remove it rather
  than downgrading it. `tools/stdoutcheck.sh` also fails a new `plintf(`
  call so it cannot creep back in.
  An error is an `xpp::Error` (core/xpp_error.h, W140a): what failed, a
  `where` for the log and an `xpp::Place` (file, line, col, the line as
  written; 0 when unknown, and a file with no line is one that could not
  be read, which the page offers to add). `Error::text()` is the one
  rendering, `file:line:col: what`, for the console, the log and --silent;
  every error event the page gets (`error`, and a `message` error) carries
  the same fields (docs/protocol.md "Errors"). `err_msg`, `show_error`,
  `fail`/`fail_reading`, `err_reading` and `model_failed` take it. While a
  model loads, its ERROR/WARN lines are held and printed with their place,
  and a failed load is printed once, by `load_model`.
  `tools/errorcheck.py` (sourcecheck) fails an error made or reported with
  no place (err_msg, an ERROR log line, `fail` without a Place or with an
  empty one) unless its `ALLOWED` list names it with its reason (a result
  shown through err_msg until W133, out of memory, CVODE's argument
  checks); tests/errors.baseline is empty since W140b. A command's error is
  `command_error(cmd, what)` at `command_place()` (xpp_ui.h: in a .recx Play, the step's file and line), a model line's
  `model_place(m, name)` (model_files.h).
  autoX's table goes through `xpp::log_autox()`: INFO on the console, always
  written in browser mode, where the autoX window's Output panel shows it.
  The core never prints to stdout or stderr directly; `tools/stdoutcheck.sh`
  (run by verify.sh) enforces it, with a short allowlist inside the script
  for the handful of lines that are legitimately direct (the `--version`
  and `--version` text, the `XPP:` address lines).
- The X11 front end was removed (issue #20, task W8); new UI work goes
  into the JSON front end (ui_json.cpp, json_*.cpp) and `web2/` (the
  data-level front end: the core sends numbers, e.g. the `plot.series` and
  `plot.shown` events
  after `{"cmd":"events.subscribe","events":["plot.series","plot.shown"]}`, built in
  `core/plot_data.cpp`, and the page draws them; `nullcline.curves` and `direction_field.field`
  come from `core/phase_data.cpp`, which records per window what
  nullcline.c and the integrator (Flow) draw and forgets it when json_windows.cpp
  blanks the window; `plot.marks` likewise from `core/marks_data.cpp`: Sing pts'
  equilibrium symbols (equilibria.cpp mark_equilibrium), Text,etc's labels and objects
  (grobs.cpp draw_label) and frozen curves (graf_par.c) by their slot; the animation's frames, `animation.frame`, come from
  `core/ani_data.cpp`, to which aniparse.cpp gives every primitive in the
  `.ani`'s unit coordinates;
  `autox.info`, autoX's info strip and stability circle,
  from `core/autox_data.cpp`, which autox_nox.cpp tells what it draws there
  (the circle always a stored diagram point's values, running or grabbed;
  those come from `core/autox_stability.cpp` (W15), the one source of a
  point's eigenvalues/multipliers: autox_lib1.cpp's stability checks hand it
  what they computed and autox_evd.cpp addbif stores what it says belongs to
  the point, zeros meaning "not computed", a run's first point included
  unless the run restarts from a label of the same kind);
  the autoX diagram's points, `autox.diagram`, from json_autox.cpp's `j_autox_diagram`).
  Protocol 2 (T18) has no pixel drawing: the classic page's `draw` ops,
  `palette` and `size` went with it. The `XppUi` pixel primitives
  (`draw_*`, `set_color`, `autox_line` ..., `ani_line` ...) stay as seams
  with headless no-op defaults and no front-end implementation; the code
  that calls them feeds the data modules, which are what the page sees.
  The `pixels` ask stays: web2 renders the picture from its data.
  docs/ui-v2.md has the protocol v2 events and the task list;
  docs/front-end-gaps.md tracks parity. A task that changes the UI
  updates its section in docs/manual/ (the manual, W12), as it does
  docs/protocol.md. web2 serves the manual as `web2/dist/manual.json`, built from
  docs/manual/*.md (W12b), so an edit there also needs `npm run build` in
  web2 and the new dist committed (`npm run check`, in CI, fails otherwise).

## Memory

- Every core allocation is C++: `std::vector`, `std::string`,
  `std::unique_ptr` (RAII) instead of a hand-paired malloc/free. The raw
  allocator this section used to describe (`xpp_malloc`/`xpp_calloc`/
  `xpp_realloc`/`xpp_strdup`/`xpp_free`, `XPP_MEM_FAIL_AT`,
  `XPP_MEM_INIT`) was retired at W48, once tabular.cpp -- its last
  caller -- moved to a `std::vector`. What is left is `xpp::out_of_memory`
  (core/xpp_mem.h): code whose `std::string`/`std::vector` could not
  allocate (it caught `std::bad_alloc` where no exception may pass: a
  `noexcept` function, a callback a C library or the system calls)
  calls it instead of letting the exception escape, for the same loud,
  final exit (an ERROR naming what was being built, then exit 1) the
  allocator itself always took; `--debug` no longer prints allocation
  counts. `XPP_WINDOW_FAIL_LOAD=1` (xpp_window_loader.cpp) is the Linux
  window's own like hook, and `XPP_STORAGE_FAIL_GROW` (storage.cpp) makes
  the data store's growth fail, for servercheck's out-of-memory check
  (W347: the run stops with an error, its rows kept); `XPP_DIAGRAM_POINTS_LIMIT=N`
  (autox_evd.cpp) lowers the most points a diagram holds, for servercheck's check that
  a run reaching it stops with an error, its points kept (W432). `XPP_AUTOX_FAIL_CHILD_AT=N`
  (autox_jobs.cpp) makes every job that starts at what another found fail when it holds N points, for servercheck's check that a
  failing job ends alone (W606). `XPP_AUTOX_CANCEL_AT_SOLVE=N` (autox_jobs.cpp) makes every job ask Stop as its Nth solve begins, for servercheck's check that where Stop lands never changes a stopped job's end (W750). The exceptions (memory a library allocates or
  frees) are listed in xpp_mem.h's comment; add any new one there and in
  `tools/alloccheck.sh` (sourcecheck.sh), which fails any other direct
  call to the C library's malloc/calloc/realloc/strdup/free.
- A leak or memory error LeakSanitizer/ASan/UBSan reports in our code is
  fixed, never suppressed; tools/lsan.supp is only for code we do not own,
  with a reason per line. Memory kept for the program's life (a global set
  once) needs no free at exit: LSan sees it as reachable.

## Strings and I/O

- The core formats text with `xpp::format`/`xpp::number` (`core/xpp_io.h`,
  `std::format`/`std::to_chars`, type-checked at compile time), never
  `sprintf`/`strcpy`/`vsprintf` into a fixed buffer: `tools/formatcheck.sh`
  (run by verify.sh) fails a new one. The C text API this section used to
  describe (`xpp_snprintf`/`xpp_strlcpy`/`xpp_strlcat`,
  `XPP_SPRINTF`/`XPP_STRCPY`/`XPP_STRCAT`, `XPP_FORMAT_TO_BUF`) was
  retired at W48, once every core file was C++ and nothing called it any
  more; the build is `-std=c++23`/`gnu++23` for `xpp::format`'s
  `std::format` (present and warning-clean on WSL gcc 15 and MSYS2
  UCRT64 gcc 16; avoid library parts newer than the oldest of these,
  gcc 15, or than clang's libc++ ships).
- New code that reads or writes a file (`core/xpp_io.h`, W11 step 3) uses
  its move-only handles over `fopen`/`fgets`/`fscanf`/`feof`:
  `xpp::LineReader` for a whole line of any length (`next()`; no
  fixed-buffer cut, no `while(!feof)` reading the last line twice; CR/LF
  tolerant), `xpp::TokenReader` where the file is whitespace-separated
  numbers read like `fscanf` (its `read()` overloads pick the conversion
  from the target's type and are false where fscanf would not return 1),
  and `xpp::Writer`, which opens a temp file next to `path` ("w" text
  mode) for the writing to go through (`print()`, or `file()` with
  ordinary `fprintf`); `commit()` closes it and renames it into place
  (`xpp::files::replace_file`, the same cross-platform rename
  `core/xpp_files.cpp`'s own uploads use, not duplicated here), logging
  an ERROR and leaving the original file untouched on failure; `abort()`,
  or a Writer that goes without either, discards the temp file without
  touching `path` at all. A reader opened from a path owns its file;
  `attach(fp)` reads a `FILE *` the caller already owns (never closes it)
  for a helper that takes a plain `FILE *` from elsewhere, such as
  `lunch-new.cpp`'s `io_int`/`io_double` or `diagram.cpp`'s
  `load_diagram`. Integer columns printed flush against each other
  (autoX's `%5ld` label lines in fort.8/.s) are read with `read(long&)`
  (fscanf `%ld`'s own grammar, not a whole token), and `skip_line()`
  skips the rest of a line; `xpp::Writer::binary(path)` writes a file
  byte for byte, and `xpp::print(FILE *, ...)` is the one overload for a
  stream. (The C API under the handles, `xpp_line_reader_*`,
  `xpp_token_reader_*` and `xpp_writer_*`, was retired at W109a, and
  with it the append mode nothing used.) Reading a
  whole file's bytes is `xpp::open_read`/`open_read_binary` (an
  `xpp::UniqueFile`). Asking before overwriting a user's file is
  `open_writer_asking` (browse.h), a Writer that commits in place.
- The inner rings never open a file (W731, Discussion #808: text in, sink out): they are handed a
  `xpp::FileSystem` (core/xpp_fs.h, owned by the kernel, implemented by `LocalFileSystem` in
  xpp_fs_local.cpp over xpp_io/xpp_files, and in memory by tests/test_fs.cpp), read a file's text through
  `read`/`read_within` and write through a `Sink` (temp file, replaced at `commit()`). The program's start
  makes the local one and passes it to `load_model`; a Model keeps it (`Model::fs`) for the commands that
  read or write later; there is no global one. The text of a file name (`files::has_extension`,
  `split_path`, `output_name`, ...: core/xpp_path.h), a file of ours read as lines from given text
  (core/xpp_lines.h: `Lines`, `read_lines`), zip/gzip and SHA-256 (bytes in, bytes out) are the kernel's,
  so an inner file includes those, never xpp_io.h or xpp_files.h for them. The writers and autoX's scratch
  files still open files themselves (W739, W740 take them to the Sink).
- Every other file operation is `core/xpp_files.h` (W32b), namespace
  `xpp::files`: a stream kept open across calls (`open_stream`: autoX's
  fort.3/7/8/9 during a run, the array plot's GIF movie, an input
  script), an exclusive create (`create_new`, every temp file), `exists`,
  `dir_writable`, `remove`, `copy`, `prepend` (autoX's "append": new bytes
  ahead of the file's own), `move`, and autoX's scratch folders
  (`make_temp_dir`, `remove_temp_dir`, `cleanup_stale_temp_dirs`; the
  Windows API parts in xpp_files_win.cpp); a path they only read is a
  `std::string_view`.
  The folder half (listing and its wildcard match, the file selector's
  current folder, is_dir, dir_writable, autoX's scratch folders) is
  `core/xpp_files_dir.cpp` behind the same header (W46b, which folded
  read_dir in); the two share the platform primitives of
  `core/xpp_files_internal.h`.
  `tools/filecheck.sh` (sourcecheck) counts each core file's direct
  fopen/freopen/remove/rename/unlink/mkdir/rmdir/opendir/tmpfile calls
  outside xpp_files, xpp_io and the _win files against `tests/files.baseline`
  and fails on growth; the W33 sweeps take the rest to 0
  (`--update` after a drop).

## C and C++

Every core source is C++ since W27 (2026-09-25; decided 2026-09-23,
converted file by file, then the remaining 71 at once), and so are the
unit tests (tests/test_job.c, the last C one, at W109f): tools/sourcecheck.sh
fails a new core/*.c or tests/*.c. verify.sh's `C++: N / M sources` is
N = M. The API between the files is C++ too (W109, maintainer 2026-09-30,
done in six stages by W109f, 2026-10-01: below); what follows the goals
is how the files were converted, kept for a file brought in from outside.

The extension was only the first step. The goal (maintainer, 2026-09-25)
is safe C++ in place of the unsafe C idioms, file by file (the W29 cards):
- memory: `std::vector`, `std::string`, `std::unique_ptr` (RAII) instead of
  hand-paired allocation (xpp_mem's raw allocator was retired at W48);
- text: `std::string` for text that is kept, `std::string_view` for a
  parameter that only reads it, instead of fixed `char` buffers and
  C string copies (the C text API was retired at W48); `const char *` only where a
  C function needs a NUL-terminated string, for a string literal a function
  returns, or across the few `extern "C"` boundaries left (below);
- formatting: `xpp::format`/`xpp::log` (type-checked) instead of printf
  formats;
- files: `xpp::LineReader`/`TokenReader`/`Writer` instead of
  `fopen`/`fscanf`/`fgets`;
- arrays: `std::array`, `std::vector`, `std::span` instead of raw arrays
  and pointer-plus-length pairs; `static_cast` instead of C casts.
Numerics do not change (the md5s). A task that touches a file moves what it
touches to these. `tools/unsafecheck.sh` (comments stripped first, like
tools/formatcheck.sh) counts every core/*.cpp and core/*.h's unsafe C
idioms per file, in five categories (memory: malloc/free-style raw
allocation and new[]/delete[]; buffers: fixed `char name[N]`
declarations; text: the raw strcpy/sprintf/fprintf family; files: fopen/fscanf/fgets and
the rest of stdio; casts: a heuristic match on a C-style cast). `--check`
(verify.sh runs this) compares against the committed `tests/unsafe.baseline`
and fails naming any file/category whose count grew past it (a count that
dropped is fine); `--update` rewrites the baseline after an intended
change. Plain `tools/unsafecheck.sh` prints the per-file table.

`tools/globalcheck.sh` (W47a; sourcecheck runs it with `--check` on the
objects deadcode.sh has just built in build/deadcode, a few seconds)
lists each core object's external mutable data symbols -- nm's B
(.bss), D (.data) and C (common), but not the D symbols in
.data.rel.ro, const data the loader relocates (a const table of
pointers) -- and compares their count per file with the committed
`tests/globals.baseline`, failing on growth and naming the file's
symbols; since W120 it counts internal-linkage state too (nm's b and d: a
file-scope static, an anonymous-namespace variable, a static local),
against `tests/globals_internal.baseline`. Each baseline line is `FILE
COUNT REASON`, the reason saying why the file keeps it or which card
takes it, and a line without one fails. A const global does not count.
`--update` rewrites the baselines after a drop; plain
`tools/globalcheck.sh` builds build/obj and prints every symbol by file
(`--builddir DIR` reads objects already built there). Linux only, like
deadcode.sh (GNU nm's section column). At W47a: 300 (from 461); at W47b: 266; at W47c: 21; at W120: 16
external, 615 internal at -O0 (461 of them vendored EISPACK).

- The rule: a task that changes a core C file converts that file to .cpp
  as part of the task, whatever the change, sweeps included (logging
  calls, renames, warning fixes, dead code removal; maintainer's decision
  2026-09-25, replacing the sweep exemption).
- Converting is `git mv core/x.c core/x.cpp` and nothing in the Makefile:
  source lists name files without an extension, core/*.cpp builds with
  $(CXX) (-std=c++23, gnu++23 on Windows) and programs with any C++ object
  link with $(CXX). Then fix what C++ rejects: K&R definitions and `f()`
  declarations (in C++ `()` means no arguments) become prototypes, casts
  from `void *` (malloc) become explicit, identifiers that are C++ keywords
  (`new`, `delete`, `class`, `this`, `template`, `or`, `and`, `not`, ...)
  are renamed, designated initializers must follow member order
  (C++20's rule), string literals are `const char *`, and `int` is not an enum.
- Text a function only reads is `std::string_view` (W109; the dialog
  API, xpp_ui.h, since W109e), and `const char *` only where the text goes
  on to a C function or a library that needs it NUL-terminated (the
  drawing's text primitives, the protocol's JSON reader, the Windows API)
  or across the C boundary below; `char *` says the function writes into it. A string literal is never cast to
  `char *`: `tools/literalcheck.sh` (sourcecheck.sh) fails one.
- The API is C++ (W109, maintainer 2026-09-30, replacing W27's "the API
  stays C"): a core header declares C++ functions, in namespace `xpp`
  (an owner module's own namespace inside it where it has one:
  `xpp::files`), with C++ types at the boundary: `std::string_view` for
  text a function only reads, `std::span` instead of a pointer and a
  length, references for an out-parameter, `bool` for a yes/no, a class
  with RAII for a handle. No `extern "C"` and no `#ifdef __cplusplus`
  guard: a header is C++ only. `extern "C"` stays only where C really
  calls across: the Linux window library's one export (dlsym finds
  `xpp_window_plugin_init` by its C name; the tables of
  xpp_window_plugin.h it trades are C++, both sides built together, W172), and a C library's own
  function a header hides (rand_s). `tools/externcheck.sh` (sourcecheck)
  fails an `extern "C"` in core/ or tests/ that its allowlist does not
  name, each entry with its reason. W109 is done (its six stages,
  W109a-f, docs/roadmap.md "W109: the core's API in C++, in stages"):
  what the allowlist names is that permanent boundary. The retained
  CVODE API is C++ too, in `xpp::cvode_solver` (W511, #575). Code brought
  in from outside follows what each stage
  did: drop the guard, put the declarations in the namespace, give the
  boundary C++ types, rename the callers (a function's module prefix
  becomes its namespace: `xpp_files_exists` is `xpp::files::exists`,
  `xpp_job_cancelled` `xpp::job::cancelled`, `xpp_log` is
  `xpp::log`). Each stage was timed before and after (examples_check's
  wall time, kuramot100.ode --silent, an autoX run, and callgrind's
  instruction counts for the last two, which do not depend on code
  layout): a stage slower beyond the noise was not merged, and if C++
  had cost speed the card would have stopped (maintainer, 2026-09-30); none
  did.
- No exception may cross code compiled as C (a C library, an OS or
  webview callback): C++ called from there catches what it can throw
  (std::bad_alloc included) or uses only non-throwing code, and C
  callbacks called from C++ are assumed not to throw. The core itself is
  all C++, so an exception may pass through its functions:
  `xpp::LoadFailed` does, from the parser to xpp::load_model (W47c).
- Use C++ where it clarifies: RAII (std::vector, std::string,
  std::unique_ptr) for allocations the task touches, std::atomic,
  std::chrono, anonymous namespaces for file-local state. No behaviour
  change: verify.sh's checksums still guard the numerics.
- CVODE is C++ (W27a, W511): its headers and API use C++ types and
  linkage; llnltyps.h owns its double-precision scalar and int index types.
- `core/xpp_job.cpp` was the first file converted (std::atomic,
  std::chrono).

## Conventions

- Single source (maintainer, 2026-09-26): every kind of operation lives
  in one module, so a bug in it is fixed in one place. Memory is
  xpp_mem, logging xpp_log, text formatting and reading/writing text
  xpp_io, files and folders xpp_files, dialogs xpp_ui, numerics (the
  Fourier transform, random numbers, linear solves, special functions)
  xpp_math (core/xpp_math.h says which copies stay elsewhere and why). A new helper
  goes into the module that owns its kind of operation, never a local
  copy in the file that needs it (no per-file `put`/`print`/`str`
  wrappers, no second typedef of a struct, no platform code outside its
  platform file). Where two copies exist, merging them into the owner is
  part of any task that touches one. The source checks enforce what they
  can (alloccheck, stdoutcheck, formatcheck, literalcheck).
  Unify the operation, not only its calls (maintainer, 2026-10-01): W11,
  W32b and the W33 sweeps put every file open, line/token read and safe
  write into xpp_io/xpp_files, and filecheck counts the raw calls; but
  "load one of our files" was never one operation: .set (lunch-new's
  io_int, one function for reading and writing by a flag), .snapx,
  .autox, .autoset and .recx each read and applied values in their own
  loop, so a bad line left the lines before it applied, five copies of
  the same bug that no check could see. A card that unifies something
  names the operation at the level a user meets it ("load a file of
  ours: all or nothing"), lists every place that performs it, and says
  what proves they all go through the one owner; a check that counts
  calls proves the calls only.
  Unify always (maintainer, 2026-11-06: "Unifications is always should
  be followed"): two things of one kind that follow different rules (two
  path rules for the files a run writes, two names for one option
  group, two orders of one list) are one defect; whoever meets them, a
  card or a design, makes them one without asking whether to, and says
  which rule won and why.

- No global state (maintainer, 2026-09-27): global variables are avoided.
  A new piece of state goes into its owner's struct, never a new global;
  what a load produces belongs to `xpp::Model` (core/model.h, from W46c),
  what a run changes to `xpp::Session`, passed as `Model&`/`Session&`
  (W47a-d in docs/roadmap.md took the ~500 globals there in stages; 21
  process-wide ones are left). There is no current Model or Session to
  read (W47d6 retired `xpp::model()` and `xpp::session()`): a function
  takes `Session&` (or `const Model&`, or the part it uses) from its
  caller, and a Session knows its Model (`s.model()`). The one global
  that holds Sessions is the session list (`xpp::client_session()`,
  core/session.h: one Session per client, and the process serves one),
  read only where a Session is chosen and passed down from there: a
  protocol command (ui_json.cpp's handle_line, `run(Session&, line)`,
  `commander`, `run_the_commands`), the program's start and exit
  (xppautx_main.cpp), and the JSON front end's own asks and checkpoints,
  which core code reaches through the XppUi seam with no Session
  (`xpp::json::client()`, ui_json_internal.h). A load gives the Session
  it made (`xpp::load_model` returns it, `xpp::Loaded`); the program's
  start, --silent, --convert and File > Open model take it from there.
  `tools/sessioncheck.sh` (sourcecheck) fails a read of the list or of
  client() outside those owners, and any `xpp::session()`/`xpp::model()`.
  A hot loop gets the Session once where the run starts (the solvers
  through their Solver or IntegratorState, autoX's routines through
  `iap->lib`). A load (`xpp::Load` in xpp::load_model, core/session.h) builds a
  fresh Model and Session and keeps them only when it finishes: a parse
  error's `xpp::model_failed` throws `xpp::LoadFailed`, and the Model and
  Session before are the client's again, untouched (W47c). A value nothing writes after initialization is
  `const`/`constexpr`, and one file's own state has internal linkage.
  `tools/globalcheck.sh` (sourcecheck) fails a file whose mutable data,
  external or internal-linkage, grows past its baseline
  (`tests/globals.baseline`, `tests/globals_internal.baseline`).

- Upstream mergeability is no longer a goal (2026-09-23): refactor for
  single responsibility and clean code, numerics included. Numerical
  results must not change: tools/verify.sh's checksums and saved autoX
  diagram are the guard.
- Tests check data (output files, protocol events, UI state), never
  pixels: do not add screenshot comparisons.
- A model's names (variables, parameters, aux, functions, arguments,
  tables) have no length limit (W76, which retired `XPP_NAME_MAX`,
  `MAX_LEN_SBOX` and `name_too_long`): they are `std::string` everywhere,
  and no dialog, form or protocol field cuts one (the `string` and `form`
  asks carry no `max`). A display or file column of fixed width (autoX's
  printed headings and info strip) shortens with `short_name()`
  (xpp_util.cpp, ends in `~`); the JSON front end always sends names
  whole. tools/models/longnames.ode (200-character names), autoxcheck's
  `names` section and tests/test_names.cpp are the test.
- Files on disk may be CRLF (Windows checkout); scripts that edit them must
  preserve line endings. Python written with `newline=''` does.
- Commit messages: imperative subject, body explains why, include the metric
  deltas.
