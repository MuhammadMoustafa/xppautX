#include "xpp_pool.h"

#include <atomic>
#include <condition_variable>
#include <mutex>
#include <thread>
#include <vector>

namespace xpp {

struct WorkerPool::State {
    std::mutex mutex;
    std::condition_variable wake, done;
    std::vector<std::thread> threads;
    std::vector<std::exception_ptr> failures;
    const std::function<void(unsigned)> *job = nullptr;
    std::atomic<unsigned> generation{0}, pending{0};
    bool stopping = false; // under mutex

    // Spins (up to spin_time) until ready(), true when it became so.
    template <class Ready> static bool spin(Ready &&ready) {
        const auto end = std::chrono::steady_clock::now() + spin_time;
        do { if (ready()) return true; } while (std::chrono::steady_clock::now() < end);
        return false;
    }
    void stop() noexcept {
        { std::lock_guard lock(mutex); stopping = true; }
        wake.notify_all();
        for (std::thread &thread : threads) if (thread.joinable()) thread.join();
    }
    explicit State(unsigned count) : failures(count) {
        try {
            for (unsigned w = 0; w < count; ++w) threads.emplace_back([this, w] { work(w); });
        } catch (...) { stop(); throw; }
    }
    ~State() { stop(); }

    void work(unsigned w) {
        unsigned seen = 0;
        for (;;) {
            if (!spin([&] { return generation.load(std::memory_order_acquire) != seen; })) {
                std::unique_lock lock(mutex);
                wake.wait(lock, [&] { return stopping || generation.load(std::memory_order_acquire) != seen; });
                if (stopping) return;
            }
            seen = generation.load(std::memory_order_acquire);
            try { (*job)(w); }
            catch (...) { failures[w] = std::current_exception(); } /* a worker's exception of any type is kept and rethrown by finish() */
            if (pending.fetch_sub(1, std::memory_order_acq_rel) == 1) {
                { std::lock_guard lock(mutex); } // the caller is either before its check or in wait
                done.notify_one();
            }
        }
    }
};

WorkerPool::WorkerPool() = default;
WorkerPool::~WorkerPool() = default;

void WorkerPool::resize(unsigned count) {
    if (workers() == count) return;
    state_.reset();
    if (count > 0) state_ = std::make_unique<State>(count);
}

unsigned WorkerPool::workers() const { return state_ ? static_cast<unsigned>(state_->threads.size()) : 0; }

void WorkerPool::start(const std::function<void(unsigned)> &job) {
    if (!state_) return;
    State &s = *state_;
    std::fill(s.failures.begin(), s.failures.end(), nullptr);
    s.job = &job;
    s.pending.store(workers(), std::memory_order_relaxed);
    s.generation.fetch_add(1, std::memory_order_release);
    { std::lock_guard lock(s.mutex); } // a sleeper is either before its check or in wait
    s.wake.notify_all();
}

std::exception_ptr WorkerPool::finish() {
    if (!state_) return nullptr;
    State &s = *state_;
    if (!State::spin([&] { return s.pending.load(std::memory_order_acquire) == 0; })) {
        std::unique_lock lock(s.mutex);
        s.done.wait(lock, [&] { return s.pending.load(std::memory_order_acquire) == 0; });
    }
    s.job = nullptr;
    for (const std::exception_ptr &failure : s.failures) if (failure) return failure;
    return nullptr;
}

std::exception_ptr WorkerPool::fork_join(const std::function<void(unsigned)> &job) {
    const std::function<void(unsigned)> shifted = [&](unsigned w) { job(w + 1); };
    start(shifted);
    std::exception_ptr own;
    try { job(0); }
    catch (...) { own = std::current_exception(); }
    const std::exception_ptr theirs = finish();
    return own ? own : theirs;
}

} // namespace xpp
