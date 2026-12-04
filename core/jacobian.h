#pragma once

#include <array>
#include <optional>
#include <vector>
#include <functional>
#include <string_view>
#include <cstddef>
#include <cstdint>
#include <string>
#include "xpp_error.h"

namespace xpp {

struct RunParts; /* run_parts.h */

/* The difference Jacobian's columns in groups (W488, W476 finding 6): no
   equation reads two states of one group, so one right-hand side with all
   of a group's states perturbed gives each equation's difference for the
   one it reads. rows[i] are the equations that read state i (through the
   fixed variables they read), i itself included; groups the states
   perturbed together. Empty when the model's reads are not known (an
   interpreted program, a network, a DAE, ...: Model::rhs_impurity). */
struct DifferenceGroups {
  std::vector<std::vector<int>> rows, groups;
};

// Compiled derivative evaluation storage; autoX workers each own one.
struct JacobianScratch {
  std::vector<double> point, values;
  std::vector<double> graph; /* the exact Jacobian's graph's values while it is interpreted (evaluate_derivatives) */
  /* the model's difference groups, made on the first difference Jacobian */
  std::optional<DifferenceGroups> groups;
};

struct Model; /* model.h */

/* The difference groups of m's n states, made on first need and kept in
   scratch, or null when grouping gains nothing: the reads are not known,
   or fewer than two groups fewer than states. */
const DifferenceGroups *difference_groups(const Model &m, JacobianScratch &scratch, int n);

/* How the Jacobian is stored: d f_row / d x_col is out[row*n+col]
   (RowMajor) or out[row+n*col] (ColumnMajor); Banded, with `lower` and
   `upper` diagonals and mt = lower+upper+1, is out[row*mt+(col-row)+lower]
   (the layout band_factor wants), the rest of the band zero. */
enum class JacobianLayout { RowMajor, ColumnMajor, Banded };

struct JacobianForm {
  JacobianLayout layout = JacobianLayout::RowMajor;
  int lower = 0, upper = 0;      /* Banded only */
  bool discrete_map = false;     /* the Jacobian of f(x)-x, for a map's fixed point */
  bool central = false;          /* by central differences at CENTRAL_DIFFERENCE_STEP (eps unused), an error of h^2 not h; the exact Jacobian ignores it */
};

/* The central difference's step, cbrt of the double epsilon (the rule that balances its h^2 truncation against its
   epsilon/h rounding), times max(1, |x|): the Jacobian an equilibrium's eigenvalues are read from (W967, #1051), accurate to
   about 1e-10 where the forward step of the Newton iteration (equilibria.jacobian_step, .001) is only to that step. */
inline constexpr double CENTRAL_DIFFERENCE_STEP = 6.0554544523933395e-6;

/* The form the implicit solvers (Backward Euler, Rosenbrock) store the
   model's Jacobian in: banded when the numerics ask for a band, with the
   widths clamped to n-1 (a band at least as wide as the system is the
   full matrix), so differencing, factorisation and the work size agree
   (W261). */
JacobianForm model_jacobian_form(const RunParts &s, int n);

/* How many doubles a Jacobian of n equations in `form` holds. */
int jacobian_entries(int n, const JacobianForm &form);

/* The one step rule of every forward difference of ours (W263):
   eps * max(eps, |x|), so a variable near zero still gets a step. */
double difference_step(double eps, double x);

/* What a Jacobian differences: evaluate(i, xi, f) puts into f the function
   with component i of the point replaced by xi (the rest as at x). The
   default is the model's rhs at (t, x); del_stab's delay Jacobians perturb
   the delay's copy of x instead. */
using JacobianEvaluate = std::function<void(int i, double xi, double *f)>;

/* The Jacobian of `evaluate` at x by forward differences, f0 = f(x). */
void jacobian(const JacobianEvaluate &evaluate, const double *x, const double *f0, int n, double eps, const JacobianForm &form, double *out);

/* The model's Jacobian at (t, x) of a model whose right-hand side `rhs` evaluates (at the state it is given, t fixed
   in it) on the constants c, with the scratch of its caller (the Session's, or an autoX run's own): exact when the
   numerics say so, else by forward differences, in groups where the model allows, the same bits as one state at a
   time. f0 is f(t, x) (for a map's form, already f(x)-x). */
void model_jacobian(const RunParts &s, JacobianScratch &scratch, const double *c, double t,
                    const std::function<void(double *x, double *f)> &rhs, const double *x, const double *f0, int n, double eps,
                    const JacobianForm &form, double *out);

/* The model's Jacobian at (t, x): by forward differences (the one owner
   of the step rule, W255), or the exact one when the numerics say so
   (W260; then eps and f0 are not used). `f0` is f(t, x) (for a map,
   already f(x)-x), `dfdt`, if given, receives df/dt. */
void jacobian(RunParts &s, double t, const double *x, const double *f0, int n, double eps, const JacobianForm &form, double *out, double *dfdt = nullptr);

/* An exact derivative that is not finite where the right-hand side is
   (W260: sqrt or log at 0, 1/x at 0, a power of a base at most 0): the
   run stops there. The exact Jacobian's functions below throw it, with
   the equation's line, the variable, the time and the state; the
   computation that asked catches it where it ends and returns its error
   (Solver::advance, the equilibria's newton_iterate, the adjoint, autoX's user_right_hand_side as
   an AutoxFailed, which a collocation worker's caller rethrows). No
   difference is taken instead. */
struct JacobianFailed {
  Error error;
};
/* its error's `where`, by which a run knows it (integrate.cpp offers to
   go on with differences) */
inline constexpr std::string_view JACOBIAN_FAILED = "exact jacobian";
/* what a run the failure stopped offers (W260, W275): the command that
   sets the Jacobian to difference, then `resume`, the protocol command
   that goes on from where the run stopped, both as JSON objects a
   recording replays */
ErrorAction switch_to_differences(std::string resume);

/* The model's exact Jacobian at (t, x) with the constants c (W260), its
   n = Model::node equations' d f/d x in `form`, from the compiled
   derivatives alone: nothing of the Session is written, so an autoX
   collocation worker gives its own constants and gets the same bits as
   the caller's thread. f is the right-hand side there (for a map's form,
   f(x)-x): an entry not finite where f is throws JacobianFailed. The
   model must have one (Model::jacobian). Each call adds the IR nodes it evaluates to native_work: the core thread's ParserState::native_work,
   or a worker's own count, which its caller adds (AutoxRun::native_work), never one counter shared by threads. */
void exact_jacobian(const RunParts &s, JacobianScratch &scratch, std::uint64_t &native_work, const double *c, double t, const double *x, const double *f, int n, const JacobianForm &form, double *out);
/* d f/d c[k] at (t, x) with the constants c into out[0..n), 0 where no
   equation depends on constant k; d f/dt for the time; checked as above */
void exact_constant_derivative(const RunParts &s, JacobianScratch &scratch, std::uint64_t &native_work, const double *c, int k, double t, const double *x, const double *f, int n, double *out);
void exact_time_derivative(const RunParts &s, JacobianScratch &scratch, std::uint64_t &native_work, const double *c, double t, const double *x, const double *f, int n, double *out);

} // namespace xpp
