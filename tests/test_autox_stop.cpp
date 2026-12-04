/* autox_stop: why autoX ended a branch, from what store_diagram_algebraic/store_diagram_boundary saw at its
   last point (docs/ui-v2.md T23). tools/servercheck.py runs autoX into each
   limit through the protocol; this checks the order the reasons are tried
   in and their words. */
#include "xpptest.h"
#include "session.h"
#include "autox_state.h"
#include "model.h"
#include "autox_stop.h"
#include "autox_unknowns.h"
#include "autox_codes.h"
#include "autox_global.h"

#include <cmath>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

namespace {

/* a point inside every limit: nothing ends the branch but what a test sets */
xpp::AutoxStopAt inside()
{
    xpp::AutoxStopAt at{};
    at.br = 1;
    at.pt = 7;
    at.ipar = xpp::client_session().autox_state->parameter_layout.solver_index(0);
    at.par = 0.5;
    at.norm = 1;
    at.rl0 = 0, at.rl1 = 2, at.a0 = 0, at.a1 = 10;
    at.nmx = 100;
    return at;
}

} // namespace

TEST_CASE("test_autox_stop")
{
    xpp::client_session().model().size_parameters(1);
    xpp::client_session().model().upar_names[0] = "iapp";
    xpp::client_session().model().nupar = 1;
    xpp::client_session().autox_state->parameter_layout.model_parameters=1;
    AutoxRun run;
    run.parts.emplace(xpp::autox_parts(xpp::client_session()));
    xpp::AutoxStop &stop = run.stop;

    xpp::AutoxStopAt at = inside();
    at.par = 2.5;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_PAR_MAX);
    at.par = -1;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_PAR_MIN);
    at = inside();
    at.norm = 11;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_NORM_MAX);
    at.norm = -1; /* autoX's measure may be a variable's value */
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_NORM_MIN);
    at = inside();
    at.pt = 100;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_NPTS);
    at.par = 3; /* a limit is named before the point count */
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_PAR_MAX);
    at.mark = 1;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_MARK);
    at.noconv = 1;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_NOCONV); /* no NOTE said how */
    at.user = 1; /* the user's Stop first */
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_USER);

    /* the words, and the record the autoxinfo event sends */
    xpp::AutoxStopInfo st;
    xpp::autox_stop_clear(stop);
    xpp::autox_stop_last(stop, &st);
    CHECK(st.why == xpp::AUTOX_STOP_NONE && std::strcmp(st.text, "") == 0);
    at = inside();
    at.par = 2.25;
    xpp::autox_stop_branch_end(run, &at);
    xpp::autox_stop_last(stop, &st);
    CHECK(st.why == xpp::AUTOX_STOP_PAR_MAX && st.br == 1 && st.pt == 7 && st.value == 2.25 && st.limit == 2);
    CHECK_STR(st.key, "limits.parameter_max");
    CHECK_STR(st.text, "parameter iapp reached limits.parameter_max (2)");
    at.ipar = xpp::autox_unknown::period;
    at.par = -0.5;
    xpp::autox_stop_branch_end(run, &at);
    xpp::autox_stop_last(stop, &st);
    CHECK_STR(st.text, "the period T reached limits.parameter_min (0)");

    /* a NOTE says how the solver failed; it counts for the next end only */
    at = inside();
    at.noconv = 1;
    at.br = -2; /* autoX's sign is stability, not part of the number */
    xpp::autox_stop_noconv(stop, {xpp::AUTOX_STOP_NOCONV_MIN, -1e-5, 0.0001, 5, 1e-7, 1e-6, 1e-31});
    xpp::autox_stop_branch_end(run, &at);
    xpp::autox_stop_last(stop, &st);
    CHECK(st.why == xpp::AUTOX_STOP_NOCONV_MIN && st.br == 2 && st.value == 1e-5 && st.limit == 0.0001);
    CHECK_STR(st.key, "noconv-min");
    CHECK_STR(st.text, "no convergence even at the smallest step (step.min 0.0001; newton.max_iterations 5, newton.parameter_tolerance 1e-07, newton.state_tolerance 1e-06): "
                       "the linear system is singular (smallest pivot 1e-31 < 1e-30)");
    xpp::autox_stop_branch_end(run, &at);
    xpp::autox_stop_last(stop, &st);
    CHECK(st.why == xpp::AUTOX_STOP_NOCONV && std::isnan(st.value));
    CHECK_STR(st.text, "no convergence");
    /* an orbit's branch, solved on a mesh, names the mesh as what to raise (W877) */
    at.boundary = true;
    xpp::autox_stop_noconv(stop, {xpp::AUTOX_STOP_NOCONV_MIN, -1e-5, 0.0001, 5, 1e-7, 1e-6, 1});
    xpp::autox_stop_branch_end(run, &at);
    xpp::autox_stop_last(stop, &st);
    CHECK_STR(st.text, "no convergence even at the smallest step (step.min 0.0001; newton.max_iterations 5, newton.parameter_tolerance 1e-07, newton.state_tolerance 1e-06); "
                       "the orbit may need a larger mesh.intervals (now 15)");
    at = inside();
    at.nmx = 7;
    xpp::autox_stop_branch_end(run, &at);
    xpp::autox_stop_last(stop, &st);
    CHECK_STR(st.text, "the branch reached limits.steps (7)");

    at = inside();
    at.noconv = 1;
    xpp::autox_stop_noconv(stop, {xpp::AUTOX_STOP_NOCONV_SWITCH_FIXED, 0.0, 0.0});
    xpp::autox_stop_branch_end(run, &at);
    xpp::autox_stop_last(stop, &st);
    CHECK_STR(st.key, "noconv-switch-fixed");

    /* W963: a branch switch's first step converging at no size down to the smallest says there is no second branch */
    at = inside();
    at.noconv = 1;
    xpp::autox_stop_noconv(stop, {xpp::AUTOX_STOP_NO_SECOND_BRANCH, -1e-5, 0.0001, 5, 1e-7, 1e-6, 1});
    xpp::autox_stop_branch_end(run, &at);
    xpp::autox_stop_last(stop, &st);
    CHECK_STR(st.key, "no_second_branch");
    CHECK(st.why == xpp::AUTOX_STOP_NO_SECOND_BRANCH && st.value == 1e-5 && st.limit == 0.0001);
    CHECK_STR(st.text, "no second branch to follow from the branch point: the first step along its second tangent does not converge, even at the smallest step "
                       "(step.min 0.0001; newton.max_iterations 5, newton.parameter_tolerance 1e-07, newton.state_tolerance 1e-06)");
    xpp::autox_stop_clear(stop);
    xpp::autox_stop_last(stop, &st);
    CHECK(st.why == xpp::AUTOX_STOP_NONE);

    /* W518: a cycle branch's period growing without bound ends the branch by the end its equilibria name, before any limit */
    at = inside();
    at.global = 1;
    at.par = 3; /* past parameter_max: the global end is still the reason, and the user's Stop is first */
    stop.global.kind = xpp::AutoxPointKind::Snic;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_SNIC);
    stop.global.kind = xpp::AutoxPointKind::Homoclinic;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_HOMOCLINIC);
    stop.global.kind = xpp::AutoxPointKind::Heteroclinic;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_HETEROCLINIC);
    stop.global.kind = xpp::AutoxPointKind::End; /* no end fits */
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_PERIOD);
    at.user = 1;
    CHECK(xpp::autox_stop_why(stop, &at) == xpp::AUTOX_STOP_USER);

    TEST_REPORT("autox_stop");
}
