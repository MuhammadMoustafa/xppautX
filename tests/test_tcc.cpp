#include "xpptest.h"
#include "xpp_tcc.h"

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

/* The TinyCC driver (W821) after a compile TinyCC refuses (W924): the error is returned with TinyCC's message, and the next
   compile runs. Before W924 the refused compile's Program was destroyed under the driver's lock, which its destructor takes
   too: the compile waited on itself, and this test hung. */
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
    TEST_REPORT("tcc");
}
