#pragma once
/* The program's one kind of worker pool (W912): threads that wait between jobs and run a job on all of them at once.
   A Session keeps one (Session::workers) for its autoX collocation and for a sweep's runs, started when first used and
   kept from one run to the next, so a run does not start threads; a job of follow_all_branches that runs beside others
   holds one of its own, since two jobs cannot share one dispatch. Declared in the kernel: it knows no Session. */
#include <chrono>
#include <exception>
#include <functional>
#include <memory>

namespace xpp {

class WorkerPool {
public:
    /* How long a pool thread (a worker waiting for the next job, the caller for the workers) spins before it sleeps:
       a Newton step's dispatches follow within tens of microseconds, and a sleeping thread takes about as long to wake.
       W835 measured ode_ma23's cycles at 4 threads 0.107 s with none, 0.096 s at 20 to 300 us, and P1 fixed (long serial
       gaps) unchanged at 100 and 2% slower at 50; a longer spin only burns CPU after the last dispatch. */
    static constexpr std::chrono::microseconds spin_time{100};
    WorkerPool();
    ~WorkerPool();
    WorkerPool(const WorkerPool &) = delete;
    WorkerPool &operator=(const WorkerPool &) = delete;
    /* The pool has `count` worker threads afterwards: started when none were, started again when the count differs, kept
       when it is the same. No job may be running. std::system_error when a thread cannot be started (the pool is then empty). */
    void resize(unsigned count);
    unsigned workers() const;
    /* Starts job(w) on worker w, for every worker w from 0 to workers() - 1, and returns; job must outlive finish(). */
    void start(const std::function<void(unsigned)> &job);
    /* Waits for the jobs start() started; the exception of the first worker (by number) that threw, else none. */
    std::exception_ptr finish();
    /* The jobs of start() beside the caller's own: job(0) on the calling thread, job(w + 1) on worker w, all done when it
       returns; the exception of the first that threw (the caller's first), else none. */
    std::exception_ptr fork_join(const std::function<void(unsigned)> &job);
private:
    struct State;
    std::unique_ptr<State> state_;
};

} // namespace xpp
