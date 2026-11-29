#include "autox_parallel.h"
#include "autox_state.h"
#include "expr.h"
#include "autox_c.h"
#include "my_rhs.h"
#include "model_native.h"
#include "solver.h"
#include "xpp_cpu.h"
#include "xpp_globals.h"
#include "xpp_job.h"
#include "xpp_error.h"
#include "xpp_mem.h"
#include "xpp_text.h"
#include <algorithm>
#include <exception>
#include <system_error>
#include <utility>

namespace xpp {
unsigned AutoxParallel::automatic_threads() { return std::min(program.physical_threads(), max_threads); }
AutoxParallel::AutoxParallel(WorkerPool &pool, unsigned threads) : pool_(pool), threads_(std::max(threads, 1u)) {}
AutoxParallel::~AutoxParallel() = default;

bool autox_parallel_ready(const AutoxParts &s) {
    return pure_rhs_ready(s.analysis)
        && (!solver_info(s.numerics->method).traits.discrete || s.numerics->store_every == 1);
}

void AutoxParallel::select_run(AutoxRun &source, std::ptrdiff_t ndim, std::ptrdiff_t ntst, std::ptrdiff_t ncol) {
    const AutoxParts &s = *source.parts;
    if (!native_ready(source.parts->session_parts) || !autox_parallel_ready(s)) {
        source.collocation.reset();
        return;
    }
    // Matrix work grows quadratically with dimension. Floating multiplication
    // avoids overflow at accepted input sizes; this only selects workers.
    const double work = static_cast<double>(ndim) * static_cast<double>(ndim)
        * static_cast<double>(ntst) * static_cast<double>(ncol);
    const unsigned threads = work < min_collocation_work ? 1
        : source.collocation_threads ? source.collocation_threads : threads_for(s.threads);
    // a job beside others dispatches on a pool of its own (two jobs cannot share one dispatch); a run on the main thread on the Session's
    WorkerPool &pool = source.on_thread ? source.job_pool : s.analysis.workers;
    if (!source.collocation || source.collocation->threads() != threads)
        source.collocation = std::make_unique<AutoxParallel>(pool, threads);
}

void AutoxParallel::attach() {
    if (threads_ > 1) try { pool_.resize(threads_ - 1); }
    catch (const std::system_error &e) { autox_fail(xpp::format("cannot start collocation threads: {}", e.what())); }
}

void AutoxParallel::prepare(AutoxRun &source, std::ptrdiff_t ndim, std::ptrdiff_t nbc) try {
    attach();
    const AutoxParts &s = *source.parts;
    if (runs_.empty()) for (unsigned k = 0; k < threads_; ++k) {
        runs_.push_back(std::make_unique<AutoxRun>());
        AutoxRun &run = *runs_.back();
        run.parts.emplace(*source.parts);
        run.evaluation = source.evaluation;
        run.owner = &source;
        run.parameter_count = source.parameter_count;
        run.pure_rhs = true;
    }
    for (auto &run : runs_) {
        iap_type local{};
        local.ndim = ndim;
        local.nbc = nbc;
        local.run = run.get();
        if (run->scratch.uu1.size() != static_cast<size_t>(ndim)) size_run_scratch(local);
        run->homcont = source.homcont; // RHS wrappers read these; boundary updates stay serial.
        run->rotations = source.rotations; // RHS wrappers only read the rotation counts (a copy of the vector, not a borrow of the source's).
        run->rhs_constants = source.pure_rhs ? source.rhs_constants : s.parser.constants;
        run->rhs_variables = source.pure_rhs ? source.rhs_variables : s.parser.variables;
    }
} catch (const std::bad_alloc &) { xpp::out_of_memory("collocation workers"); }
  catch (const std::exception &e) { autox_fail(xpp::format("collocation workers: {}",e.what())); }

void AutoxParallel::publish_rhs(AutoxRun &source) {
    // The serial loop leaves the final interval's last finite-difference
    // evaluation in the Session (including SUM's index). Later serial boundary
    // evaluation and the user's Session must see exactly that same state.
    const AutoxRun &last = *runs_[last_];
    if (source.pure_rhs) {
        source.rhs_constants = last.rhs_constants;
        source.rhs_variables = last.rhs_variables;
        return;
    }
    AutoxParts &s=*source.parts;
    s.parser.constants = last.rhs_constants;
    s.parser.variables = last.rhs_variables;
}

void AutoxParallel::intervals(std::ptrdiff_t n, const std::function<void(std::ptrdiff_t, std::ptrdiff_t, AutoxRun &)> &work) try {
    const unsigned count = n < static_cast<std::ptrdiff_t>(threads_) ? 1 : threads_;
    last_ = count - 1;
    // floor(n*k/count), without multiplying a potentially maximal mesh count.
    const std::ptrdiff_t pieces = static_cast<std::ptrdiff_t>(count);
    const auto at = [&](unsigned k) {
        const std::ptrdiff_t part = static_cast<std::ptrdiff_t>(k);
        return (n / pieces) * part + (n % pieces) * part / pieces;
    };
    const auto piece = [&](unsigned k) { work(at(k), at(k + 1), *runs_[k]); };
    std::exception_ptr failure;
    if (count == 1) {
        try { piece(0); }
        catch (...) { failure = std::current_exception(); }
    } else {
        attach();
        failure = pool_.fork_join(piece);
    }
    // An exact Jacobian a worker found not finite (autox_pp.cpp): its failure is
    // its run's, and the job's cancel, which the main thread alone reads,
    // ends the run as a Stop does.
    // What the workers evaluated joins the caller's count (the tiers' ski rental), in worker order.
    for (auto &run : runs_) {
        run->owner->native_work_count() += run->native_work;
        run->native_work = 0;
    }
    for (auto &run : runs_) if (run->jacobian_failure) {
        AutoxRun &main = *run->owner;
        if (!main.jacobian_failure) main.jacobian_failure = std::move(run->jacobian_failure);
        run->jacobian_failure.reset();
        job::cancel_current();
    }
    if (failure) {
        try { std::rethrow_exception(failure); }
        catch (const AutoxFailed &) { throw; }
        catch (const std::bad_alloc &) { xpp::out_of_memory("collocation worker"); }
        catch (const std::exception &e) { autox_fail(xpp::format("collocation worker: {}",e.what())); }
        /* a failure of no type the above names (a worker's own throw): an autoX error, never silent */
        catch (...) { autox_fail("collocation worker: unknown failure"); }
    }
} catch (const AutoxFailed &) { throw; }
  catch (const std::bad_alloc &) { xpp::out_of_memory("collocation dispatch"); }
  catch (const std::exception &e) { autox_fail(xpp::format("collocation dispatch: {}",e.what())); }
} // namespace xpp
