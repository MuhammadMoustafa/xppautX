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
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <exception>
#include <mutex>
#include <thread>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace xpp {
struct AutoxParallel::State {
    std::mutex mutex;
    std::condition_variable wake, done;
    std::vector<std::thread> workers;
    std::vector<std::unique_ptr<AutoxRun>> runs;
    std::vector<std::exception_ptr> failures;
    std::function<void(unsigned)> job;
    std::atomic<unsigned> generation{0}, pending{0};
    bool stopping = false; // under mutex
    unsigned last = 0;
    // Spins (up to spin_time) until ready(), true when it became so: the next dispatch of a Newton step comes
    // within microseconds, and a sleeping thread wakes in tens of them.
    template <class Ready> static bool spin(Ready &&ready) {
        const auto end = std::chrono::steady_clock::now() + spin_time;
        do { if (ready()) return true; } while (std::chrono::steady_clock::now() < end);
        return false;
    }

    void execute(unsigned k) noexcept {
        try { job(k); }
        /* a worker thread's exception of any type is kept and rethrown by the caller (the failures loop below) */
        catch (...) { failures[k] = std::current_exception(); }
    }
    void stop() noexcept {
        { std::lock_guard lock(mutex); stopping = true; }
        wake.notify_all();
        for (auto &thread : workers) if (thread.joinable()) thread.join();
    }
    explicit State(unsigned count) : failures(count) {
        for (unsigned k = 0; k < count; ++k) runs.push_back(std::make_unique<AutoxRun>());
        try {
            for (unsigned k = 1; k < count; ++k) workers.emplace_back([this, k] {
                unsigned seen = 0;
                for (;;) {
                    if (!spin([&] { return generation.load(std::memory_order_acquire) != seen; })) {
                        std::unique_lock lock(mutex);
                        wake.wait(lock, [&] { return stopping || generation.load(std::memory_order_acquire) != seen; });
                        if (stopping) return;
                    }
                    seen = generation.load(std::memory_order_acquire);
                    execute(k);
                    if (pending.fetch_sub(1, std::memory_order_acq_rel) == 1) {
                        { std::lock_guard lock(mutex); } // the caller is either before its check or in wait
                        done.notify_one();
                    }
                }
            });
        } catch (...) { stop(); throw; }
    }
    ~State() { stop(); }
};

unsigned AutoxParallel::automatic_threads() { return std::min(program.physical_threads(), max_threads); }
AutoxParallel::AutoxParallel(unsigned threads) : threads_(std::max(threads, 1u)) {}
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
    if (!source.collocation || source.collocation->threads() != threads)
        source.collocation = std::make_unique<AutoxParallel>(threads);
}

void AutoxParallel::prepare(AutoxRun &source, std::ptrdiff_t ndim, std::ptrdiff_t nbc) try {
    if (!state_) state_ = std::make_unique<State>(threads_);
    const AutoxParts &s = *source.parts;
    for (auto &run : state_->runs) {
        run->parts.emplace(*source.parts);
        run->evaluation = source.evaluation;
        run->owner = &source;
        run->parameter_count = source.parameter_count;
        iap_type local{};
        local.ndim = ndim;
        local.nbc = nbc;
        local.run = run.get();
        if (run->scratch.uu1.size() != static_cast<size_t>(ndim)) size_run_scratch(local);
        run->homcont = source.homcont; // RHS wrappers read these; boundary updates stay serial.
        run->rotations = source.rotations; // RHS wrappers only read the rotation counts (a copy of the vector, not a borrow of the source's).
        run->pure_rhs = true;
        run->rhs_constants = source.pure_rhs ? source.rhs_constants : s.parser.constants;
        run->rhs_variables = source.pure_rhs ? source.rhs_variables : s.parser.variables;
    }
} catch (const std::bad_alloc &) { xpp::out_of_memory("collocation workers"); }
  catch (const std::exception &e) { autox_fail(xpp::format("collocation workers: {}",e.what())); }

void AutoxParallel::publish_rhs(AutoxRun &source) {
    // The serial loop leaves the final interval's last finite-difference
    // evaluation in the Session (including SUM's index). Later serial boundary
    // evaluation and the user's Session must see exactly that same state.
    const AutoxRun &last = *state_->runs[state_->last];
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
    // All publication and completion uses the same mutex. No calling-thread
    // write to job, runs or failures overlaps a worker's access.
    std::fill(state_->failures.begin(), state_->failures.end(), nullptr);
    const unsigned count = n < static_cast<std::ptrdiff_t>(threads_) ? 1 : threads_;
    state_->last = count - 1;
    // floor(n*k/count), without multiplying a potentially maximal mesh count.
    const std::ptrdiff_t pieces = static_cast<std::ptrdiff_t>(count);
    const auto at = [&](unsigned k) {
        const std::ptrdiff_t part = static_cast<std::ptrdiff_t>(k);
        return (n / pieces) * part + (n % pieces) * part / pieces;
    };
    state_->job = [&](unsigned k) {
        work(at(k), at(k + 1), *state_->runs[k]);
    };
    if (count == 1) state_->execute(0);
    else {
        state_->pending.store(threads_ - 1, std::memory_order_relaxed);
        state_->generation.fetch_add(1, std::memory_order_release);
        { std::lock_guard lock(state_->mutex); } // a sleeper is either before its check or in wait
        state_->wake.notify_all();
        state_->execute(0);
        if (!State::spin([&] { return state_->pending.load(std::memory_order_acquire) == 0; })) {
            std::unique_lock lock(state_->mutex);
            state_->done.wait(lock, [&] { return state_->pending.load(std::memory_order_acquire) == 0; });
        }
    }
    state_->job = {};
    // An exact Jacobian a worker found not finite (autox_pp.cpp): its failure is
    // its run's, and the job's cancel, which the main thread alone reads,
    // ends the run as a Stop does.
    // What the workers evaluated joins the caller's count (the tiers' ski rental), in worker order.
    for (auto &run : state_->runs) {
        run->owner->native_work_count() += run->native_work;
        run->native_work = 0;
    }
    for (auto &run : state_->runs) if (run->jacobian_failure) {
        AutoxRun &main = *run->owner;
        if (!main.jacobian_failure) main.jacobian_failure = std::move(run->jacobian_failure);
        run->jacobian_failure.reset();
        job::cancel_current();
    }
    for (const auto &failure : state_->failures) if (failure) {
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
