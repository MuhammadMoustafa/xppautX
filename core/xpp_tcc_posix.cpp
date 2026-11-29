/* The TinyCC driver's platform primitive (xpp_tcc_internal.h) for Linux and macOS: TinyCC's code calls no runtime routine there. */
#include "xpp_tcc_internal.h"

namespace xpp::tcc {

const char *runtime_text() { return nullptr; }

} // namespace xpp::tcc
