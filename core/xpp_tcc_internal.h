/* The TinyCC driver's platform primitive (W924): the runtime routines TinyCC's code calls on this platform, which a compile with
   -nostdlib does not link, as text TinyCC compiles before the module's own. Implemented once per platform, the build picking the
   file: xpp_tcc_win.cpp (Windows), xpp_tcc_posix.cpp (Linux and macOS). Internal to xpp_tcc*.cpp. */
#pragma once

namespace xpp::tcc {

/* the routines' text for tcc_compile_string, or nullptr where TinyCC's code calls none */
const char *runtime_text();

} // namespace xpp::tcc
