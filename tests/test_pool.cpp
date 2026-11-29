#include "xpptest.h"
#include "xpp_pool.h"

#include <atomic>
#include <exception>
#include <functional>
#include <string>
#include <set>
#include <stdexcept>
#include <thread>
#include <vector>

/* the worker pool (W912): a job runs once on each worker, the workers are the same threads from one job to the next and
   until the pool is resized, a failing job is returned after every worker has finished, and the pool serves the next job */
TEST_CASE("test_pool")
{
    xpp::WorkerPool pool;
    CHECK(pool.workers() == 0);
    CHECK(!pool.fork_join([](unsigned) {})); /* no workers: the caller's share alone */
    pool.start([](unsigned) {});
    CHECK(!pool.finish());

    pool.resize(3);
    CHECK(pool.workers() == 3);
    std::vector<std::thread::id> first(4), again(4);
    std::atomic<unsigned> ran{0};
    CHECK(!pool.fork_join([&](unsigned k) { first[k] = std::this_thread::get_id(); ++ran; }));
    CHECK(ran == 4 && first[0] == std::this_thread::get_id());
    CHECK(std::set<std::thread::id>(first.begin(), first.end()).size() == 4);
    pool.resize(3); /* the same count: the same threads */
    CHECK(!pool.fork_join([&](unsigned k) { again[k] = std::this_thread::get_id(); }));
    CHECK(again == first);

    /* a job's failure is returned once all have finished; the caller's comes first, else the lowest worker's */
    ran = 0;
    std::exception_ptr failure = pool.fork_join([&](unsigned k) { ++ran; if (k == 2 || k == 3) throw std::runtime_error(k == 2 ? "two" : "three"); });
    CHECK(ran == 4 && failure);
    try { std::rethrow_exception(failure); } catch (const std::runtime_error &e) { CHECK(std::string(e.what()) == "two"); }
    failure = pool.fork_join([&](unsigned k) { if (k == 0) throw std::runtime_error("caller"); });
    try { std::rethrow_exception(failure); } catch (const std::runtime_error &e) { CHECK(std::string(e.what()) == "caller"); }
    ran = 0;
    CHECK(!pool.fork_join([&](unsigned) { ++ran; })); /* usable after a failure */
    CHECK(ran == 4);

    /* the caller does its own work between start and finish */
    std::atomic<unsigned> workers_ran{0};
    const std::function<void(unsigned)> job = [&](unsigned) { ++workers_ran; };
    pool.start(job);
    CHECK(!pool.finish() && workers_ran == 3);

    pool.resize(1); /* another count: started again */
    CHECK(pool.workers() == 1);
    ran = 0;
    CHECK(!pool.fork_join([&](unsigned) { ++ran; }));
    CHECK(ran == 2);
    pool.resize(0);
    CHECK(pool.workers() == 0);
    TEST_REPORT("worker pool");
}
