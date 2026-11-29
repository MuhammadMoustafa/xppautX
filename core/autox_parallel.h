#pragma once
// autoX's collocation across threads: the run's AutoxParallel holds the workers' scratch (an AutoxRun each) and sends the
// intervals to the threads of a WorkerPool (xpp_pool.h), which the Session keeps from one run to the next (W912).
struct AutoxRun;
#include "autox_parts.h"
#include "xpp_pool.h"
#include <functional>
#include <cstddef>
#include <memory>
#include <vector>

namespace xpp {
class AutoxParallel {
public:
    // W251 measured no gain past four workers on PY_S1Bf.
    static constexpr unsigned max_threads = 4;
    // Where threads pay (ndim^2*NTST*NCOL): W325 and W598 found 512 losing with threads started per run; with W912's pool kept
    // across runs no size measured loses (128 up) and the gain is clear from 256 (docs/studies/w598-thread-jobs.md, 2026-11-29).
    static constexpr std::ptrdiff_t min_collocation_work = 256;
    static unsigned automatic_threads();
    // Choose once after autoX has established the run's dimension and mesh.
    static void select_run(AutoxRun &source, std::ptrdiff_t ndim, std::ptrdiff_t ntst, std::ptrdiff_t ncol);
    // The count a setting gives: 0 is automatic, else the number itself.
    static unsigned threads_for(unsigned preferred) { return preferred ? preferred : automatic_threads(); }
    // threads is at least 1; the callers' sources keep it within the logical processors (xpp_settings.h). The caller is one of
    // them, so `pool` gets threads - 1 workers (resized when a call finds it another count: another run's, in turn).
    AutoxParallel(WorkerPool &pool, unsigned threads);
    ~AutoxParallel();
    AutoxParallel(const AutoxParallel &) = delete;
    AutoxParallel &operator=(const AutoxParallel &) = delete;
    unsigned threads() const { return threads_; }
    void prepare(AutoxRun &source, std::ptrdiff_t ndim, std::ptrdiff_t nbc);
    void publish_rhs(AutoxRun &source);
    void intervals(std::ptrdiff_t n, const std::function<void(std::ptrdiff_t, std::ptrdiff_t, AutoxRun &)> &work);
private:
    void attach(); // the pool has the workers this run's threads need
    WorkerPool &pool_;
    unsigned threads_;
    unsigned last_ = 0; // the worker that ran the last interval of the last dispatch (publish_rhs)
    std::vector<std::unique_ptr<AutoxRun>> runs_; // one per thread: the caller's share and each worker's
};
bool autox_parallel_ready(const AutoxParts &s);
} // namespace xpp
