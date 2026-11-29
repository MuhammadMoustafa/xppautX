/* xpp_mem.h's implementation: the one thing the raw allocator (retired at
   W48) left behind, the loud, final exit a failed allocation always took.
   Nothing here throws. */
#include "xpp_mem.h"
#include "xpp_log.h"

#include <cstdio>
#include <cstdlib>
#include <new>

void xpp::out_of_memory(std::string_view what) noexcept
{
    xpp::log(XPP_LOG_ERROR, "out of memory {}\n", what);
    std::exit(1);
}

namespace {
/* the ERROR, then std::_Exit(1): no exit handler runs and no static another thread may use is destroyed */
[[noreturn]] void end_now(std::string_view failure, std::string_view what) noexcept
{
    xpp::log(XPP_LOG_ERROR, "{} {}\n", failure, what);
    std::fflush(nullptr);
    std::_Exit(1);
}
} // namespace

void xpp::out_of_memory_now(std::string_view what) noexcept { end_now("out of memory", what); }

void xpp::unexpected_failure_now(std::string_view what) noexcept { end_now("unexpected failure", what); }

xpp::ZeroedBytes::ZeroedBytes(std::size_t n)
{
    p_ = std::calloc(n ? n : 1, 1);
    if (!p_)
        throw std::bad_alloc();
}

xpp::ZeroedBytes::~ZeroedBytes()
{
    std::free(p_);
}
