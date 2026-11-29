#include "xpptest.h"
#include "xpp_tcc.h"
#include "expr_program.h"

#include <string>

namespace {

/* one Equation function returning node 0 */
xpp::IrModule returning(xpp::IrNode node, int temporaries)
{
    xpp::IrModule module;
    module.nodes.push_back(node);
    xpp::IrFunction f;
    f.name = "f";
    f.result = 0;
    f.temporaries = temporaries;
    module.functions.push_back(f);
    return module;
}

} // namespace

/* The TinyCC driver (W821, W924): a compile TinyCC refuses returns its error with TinyCC's message, and the next compile runs
   (before W924 the refused compile's Program was destroyed under the driver's lock, which its destructor takes too: the compile
   waited on itself, and this test hung); a function whose frame is a page or more compiles and runs (on Windows its prologue calls
   __chkstk, TinyCC's runtime routine, which a compile with -nostdlib did not have: mu26 and motoneuron6c were refused there). */
TEST_CASE("test_tcc")
{
    xpp::IrNode temporary;
    temporary.op = xpp::IrOp::Temporary;
    temporary.index = 5; /* a temporary the function does not declare: the C text names an undeclared t5 */
    const auto refused = xpp::tcc::Program::compile(returning(temporary, 0), xpp::Place{});
    CHECK(!refused && refused.error().what.find("t5") != std::string::npos);

    xpp::IrNode number;
    number.number = 2.5;
    const auto compiled = xpp::tcc::Program::compile(returning(number, 0), xpp::Place{});
    CHECK(compiled.has_value() && (*compiled)->function("f").has_value());

    const auto large = xpp::tcc::Program::compile(returning(number, 600), xpp::Place{}); /* 600 doubles: a frame of 4800 bytes */
    CHECK(large.has_value());
    if (large) {
        const auto f = (*large)->function("f");
        CHECK(f.has_value());
        if (f) CHECK(reinterpret_cast<decltype(xpp::Program::native)>(*f)(nullptr, nullptr, nullptr, nullptr) == 2.5);
    }
    TEST_REPORT("tcc");
}
