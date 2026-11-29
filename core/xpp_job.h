#pragma once

/* The cancel token of a running computation (xpp_job.cpp), in namespace
   xpp::job (W109f).

   The core computes on the main thread. A "job" is one command being carried
   out: the JSON front end runs every protocol command as a job. Abort (and Quit) can come from another
   thread at any moment: the protocol's reader threads call job::cancel()
   as soon as the line arrives, and the computation sees it at its next
   job::cancelled() or checkpoint, without the front end having to read
   input first.

   Cancellation is by sequence number, the one xpp_inbox.cpp gives every input
   line: job::cancel(n) cancels the job running now and every job whose
   command line came before line n, even one that has not begun yet. So an
   Abort sent right after Run still stops that run, however late the engine
   takes Run from its queue, while a command sent after the Abort runs
   normally.

   This file and xpp_job.cpp include no front-end header. */

#include <vector>

namespace xpp::job {

/* A job begins and ends; nested pairs are fine (a counter), the outermost
   one counts. seq is the sequence number of the command line that started
   the job; 0 when there is none (a command the program gives itself): the
   job then gets a number after every cancel so far. */
void begin(unsigned long seq);
void end();
/* the number of the job running, or of the last one when none runs (core thread): what job.computing, an ask and the
   done that ends the job carry, so a client tells the job's own end from a control command's done mid-run */
unsigned long number();

/* true while a job runs. Any thread; the protocol's classifier asks it. */
bool running();

/* A computation inside the job: an integration (a range of them
   included), Sing pts' and a boundary value problem's iterations, an autoX
   run -- what Escape and Abort stop. While one runs, the protocol takes
   only what the computation itself acts on and drops everything else
   (core/ui_json.cpp during_run(), docs/protocol.md "Commands during a
   command"). Nested pairs are fine (a counter); main thread. Code uses
   xpp::Computation (below), a scope. The outermost begin waits for an
   OutsideComputation another thread holds (below). */
void compute_begin();
void compute_end();

/* true while a computation runs. Any thread; the protocol's classifier
   asks it. */
bool computing();

/* what a client is told of a command or an upload refused because a
   computation runs (core/ui_json.cpp handle_line, xpp_files.h's uploads) */
constexpr const char *REFUSED_WHILE_COMPUTING = "Not while a computation runs";

/* A scope outside any computation, for a write into the model's folder
   that another thread makes (an upload's rename, xpp_files.h put_commit;
   W134): held, no computation begins until it ends (compute_begin waits
   for it); it cannot be held while one runs (false). So whether a
   computation runs is decided once, atomically with the write, on any
   thread, and a write never lands inside a computation however the two
   race. Any thread; held only for the rename, never for the transfer. */
class OutsideComputation {
public:
    OutsideComputation();
    ~OutsideComputation();
    OutsideComputation(const OutsideComputation &) = delete;
    OutsideComputation &operator=(const OutsideComputation &) = delete;
    explicit operator bool() const { return held_; }

private:
    bool held_;
};

/* true when the running job has begun a computation, running or done (a
   Flow's next trajectory, a range's next run): an option taken now waits
   for the job's end (docs/protocol.md "Commands during a command"). Main
   thread. */
bool computed();

/* hook() is called once per job, when its first computation begins (a job
   whose computations come one after another, a Flow's trajectories, calls
   it once): the front end tells its client that the job computes until
   it ends (docs/protocol.md "computing"). Main thread; nullptr for none. */
void set_compute_hook(void (*hook)());

/* true while the running job has been cancelled and is ending: what
   arrives now is for after it (docs/protocol.md "Commands during a
   command"). Any thread, like cancelled() for the main thread. */
bool stopping();

/* Cancel the running job and every job started by a line up to upto_seq.
   Any thread. */
void cancel(unsigned long upto_seq);

/* Cancel the running job, whatever its number (a front end saw Escape or
   its Abort button). Main thread; nothing when no job runs. */
void cancel_current();

/* true when the running job has been cancelled. One atomic load and a
   compare: fine in the tightest loop. false outside a job. */
bool cancelled();

/* The running job now dates from line seq: a cancel sent before seq no
   longer applies to it. For a prompt the user answered after an Abort:
   the answer, not the Abort, is their last word. Main thread. */
void resume(unsigned long seq);

/* true at most every 50 ms (then the clock starts again): whether the
   front end should be polled now. my_abort() and byeautox_() (xpp_ui.cpp)
   share it, so a tight loop calling them does not hammer the front end. */
bool poll_due();

/* ---- where a job got to, and replaying an interruption ----------------

   Computations report their progress as they store results: an integration
   every row it puts in storage (integrate.cpp), autoX every point it adds to
   the diagram (autox_evd.cpp addbif), the animation's Go every frame it shows
   (json_ani.cpp). When a job ends cancelled, the front end
   reads the last report to say where it stopped (docs/protocol.md,
   "stopped"). A script replaying the session arms the same point before
   the job runs, and the job cancels itself exactly there: the stored rows,
   or the diagram, come out as in the recorded session. A key the job read
   itself (/ ending a range, Escape stopping the animation's Go) is
   replayed the same way: the armed stop hands the job that key
   (take_key) instead of cancelling it.

   The progress is reset when a job begins. Main thread only. */

/* How one of an autoX run's branch jobs (follow_all_branches, autox_jobs.cpp) ended: it is named by its key in the
   queue (the roots' index, then the point it was found at and its direction, level by level), and ended finished (by
   its own end), stopped (at its point `point`, counting the end point the stop makes), or never started (the run
   was stopped while it queued). */
enum class JobState { finished, stopped, never_started };
struct BranchJob {
    std::vector<long> key;
    JobState state = JobState::finished;
    long point = 0; /* a stopped job's number of points */
};

/* what the last report was */
enum class Reported {
    nothing, /* no integration, no autoX, no animation */
    rows,    /* an integration's rows and t */
    point,   /* autoX's branch and point */
    frame,   /* the animation's frames */
    bytes    /* a download's bytes */
};

struct Progress {
    Reported what = Reported::nothing; /* the last report */
    long rows = 0;                     /* rows in storage */
    double t = 0;                      /* the time of the last row stored */
    int branch = 0, point = 0;         /* the last point autoX stored */
    int frame = 0;                     /* the animation's frames shown */
    unsigned long long bytes = 0, size = 0; /* a download's bytes received and the file's size */
    std::vector<BranchJob> jobs;       /* how each of an autoX run's branch jobs ended (report_jobs), in queue order */
};

/* An integration has `rows` rows in storage, the last one at time t: a
   row was just stored, or an integration starts with these. Cancels the
   job when a stop at `rows` is armed. */
void report_rows(long rows, double t);

/* autoX stored point `point` (> 0) of branch `branch` (> 0). A stop at point
   P is reached here when P-1 is stored: autoX's next solve sees the cancel
   and ends the branch on point P, an end point (EP) repeating P-1, which is
   how every cancelled autoX run ends (autox_lib1.cpp store_diagram_algebraic, store_diagram_boundary). */
void report_point(int branch, int point);

/* An autoX run of branch jobs ended with these: what a stopped run is replayed from (stop_jobs). Main thread. */
void report_jobs(std::vector<BranchJob> jobs);

/* The animation's Go has shown `frame` frames (from 1). A stop at frame F
   is reached when frame F has been shown. */
void report_frame(int frame);

/* A download has received `bytes` of the file's `size`. No stop is armed at a count of bytes: a recording's replay downloads nothing. */
void report_bytes(unsigned long long bytes, unsigned long long size);

/* the running (or, between jobs, the last) job's progress */
Progress progress();

/* Arm a stop for the running job, or the next one to begin when none
   runs: it cancels itself when the integration has stored `rows` rows,
   or when autoX has stored point `point` of branch `branch` (see above). A
   new arm replaces the old one; the outermost end() disarms. */
void stop_at_rows(long rows);
void stop_at_point(int branch, int point);
void stop_at_frame(int frame);
/* Arm the replay of a stopped run of branch jobs: each job ends as it did (the run that records it reported them):
   finished runs to its end, stopped is cancelled alone at its `point`, never started is not started. The queue takes
   it with armed_jobs and says jobs_reached when every job ended as recorded; until then the stop is armed. */
void stop_jobs(std::vector<BranchJob> jobs);
/* the armed jobs, or none */
const std::vector<BranchJob> *armed_jobs();
/* every armed job ended as recorded: nothing is armed any more */
void jobs_reached();
/* the stop just armed hands the job the key `key` (a key code) when it
   is reached, instead of cancelling it */
void stop_with_key(int key);
/* the key a reached stop hands the job, taken (0 when none): the
   checkpoints (my_abort, the animation's wait) take it before any input */
int take_key();

/* true while a stop is armed and not reached yet */
bool stop_armed();

} // namespace xpp::job

namespace xpp {

/* true when at least `seconds` have passed since `last` (then `last`
   becomes now; start it at 0), on a steady clock: the rate limit of polls
   and flushes in long loops. The checkpoints right after a stored row
   (job::report_rows) share one reading of the clock (xpp_job.cpp). XPP_NO_THROTTLE set in the environment makes it always
   true: every throttled flush then happens, so a check sees each state a
   long loop passes through whatever the machine's speed
   (tools/servercheck.py's autoxinfo checks) */
inline constexpr double INPUT_POLL_SECONDS = 0.05; /* Keep cancellation and question input responsive without busy polling. */
inline constexpr double PROGRESS_SECONDS = 0.1; /* Bound progress event traffic to ten updates per second. */
bool every(double &last, double seconds);
/* the steady clock in seconds (only differences mean anything): what every() reads, and the animation's mouse speeds */
double steady_seconds();

/* a computation's extent (job::compute_begin/end) as a scope */
struct Computation {
    Computation() { job::compute_begin(); }
    ~Computation() { job::compute_end(); }
    Computation(const Computation &) = delete;
    Computation &operator=(const Computation &) = delete;
};
/* a job the program gives itself (job::begin(0): no command line) as a
   scope, ended however the scope is left (an autoX run, an integration) */
struct Job {
    Job() { job::begin(0); }
    ~Job() { job::end(); }
    Job(const Job &) = delete;
    Job &operator=(const Job &) = delete;
};

} // namespace xpp
