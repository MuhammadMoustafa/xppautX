#pragma once
/* The native builds' scheduling (model_native_build.cpp, W914): what the translation (model_native.cpp) calls when it makes a
   build. The translator makes the IR and the code's symbols; the scheduler decides when a build starts and is taken, and places
   compiled code into the Model. Included by model_native*.cpp only; C++ only. */
#include "expr_ir.h"
#include "expr_program.h"
#include "xpp_error.h"
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>

namespace xpp {
struct SessionParts; /* model_options.h */
struct Model;
namespace native {
class Code;
}

/* a processor beyond the core thread's: the builds compile on threads of their own, else the compile runs on the core thread */
bool spare_processor();
bool two_spare_processors();

/* TinyCC's compile of the programs or the exact Jacobian on a thread of its own (W895), due at once */
std::shared_ptr<NativeBuild> thread_build(const SessionParts &s, const IrModule &ir, Place place);

/* MIR's build of the code, due by the interpreter's count and, when tier_one, by the native work (W717, W821): repeat_nodes
   are those the copies of a Repeat would have had (Generator::repeat_nodes) */
std::shared_ptr<NativeBuild> pending_build(const SessionParts &s, IrModule ir, Place place, bool tier_one, std::uint64_t code_nodes, size_t repeat_nodes = 0);

/* the programs' code placed in the model (each address found before any is set), and the exact Jacobian's */
Result<> place_programs(Model &m, std::unique_ptr<native::Code> &code, const std::string &rhs_symbol, const std::string &derived_symbol, bool equations);
Result<> place_jacobian(ExactJacobian &j, std::unique_ptr<native::Code> &code);
}
