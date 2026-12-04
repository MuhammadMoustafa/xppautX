/* The model's Jacobian by forward differences: one owner (W255) of what
   gear.cpp, odesol2.cpp, stiff.cpp, del_stab.cpp and autoX's user_right_hand_side each
   wrote for themselves; or the exact one, from the model's compiled
   derivatives (W260). */
#include "jacobian.h"
#include <algorithm>
#include <cmath>
#include <vector>
#include <memory>
#include <span>
#include <utility>
#include "model.h"
#include "model_place.h"
#include "run_parts.h"
#include "integrate.h"
#include "model_numerics.h"
#include "xpp_text.h"
#include "expr.h"
#include "model_native.h"
#include "xpp_mem.h"
#include "expr_program.h"
#include "native_code.h"

namespace xpp {

namespace {

/* the values of p's entries at (t, x) with the constants c, each finite
   where the right-hand side f is, else JacobianFailed; wrt(k) names the
   variable entry k differentiates by */
template <class By>
std::span<const double> entries(const RunParts &s, JacobianScratch &scratch, std::uint64_t &native_work, const JacobianProgram &p, const double *c, double t, const double *x, const double *f, int n, By &&wrt)
{
  const Model &m = s.model();
  auto &v = scratch.point;
  v.resize(xpp::size_sum(m.node, 1));
  if (scratch.values.size() < p.rows.size()) scratch.values.resize(p.rows.size());
  const std::span<double> out(scratch.values.data(), p.rows.size());
  v[0] = t;
  std::copy_n(x, m.node, v.begin() + 1);
  /* the helpers only read the Session (its tables); until MIR's code is built, the graph (W717) */
  if (p.function) {
    native_work += p.native_nodes;
    native::call(p.function, c, v.data(), &s.parser, out.data());
  }
  else evaluate_derivatives(s.tables, *m.jacobian.graph, p, c, v.data(), scratch.graph, out);
  for (size_t k = 0; k < out.size(); k++) {
    const int row = p.rows[k];
    if (std::isfinite(out[k]) || row >= n || !std::isfinite(f[row])) continue;
    std::string state;
    for (int i = 0; i < m.node; i++) state += xpp::format("{}{}={}", i ? ", " : "", m.uvar_names[i], x[i]);
    const std::string &name = m.uvar_names[row];
    throw JacobianFailed{Error{std::string(JACOBIAN_FAILED),
                               xpp::format("the exact Jacobian's d{}'/d{} is {} at t={} ({}), where {}' is {}: switch the Numerics' "
                                           "Jacobian to difference",
                                           name, wrt(k), out[k], t, state, name, f[row]),
                               model_place(m, name)}};
  }
  return out;
}

/* a column's entries into out[0..n), by the variable by() names */
template <class By>
void column(const RunParts &s, JacobianScratch &scratch, std::uint64_t &native_work, const JacobianProgram &p, const double *c, double t, const double *x, const double *f, int n, By &&by,
            double *out)
{
  const auto e = entries(s, scratch, native_work, p, c, t, x, f, n, [&by](size_t) { return by(); });
  std::fill_n(out, n, 0.0);
  for (size_t k = 0; k < e.size(); k++)
    if (p.rows[k] < n) out[p.rows[k]] = e[k];
}

/* m's difference groups for its n states (DifferenceGroups) */
DifferenceGroups make_difference_groups(const Model &m, int n)
{
  if (!m.rhs_impurity.empty() || n != m.node) return {};
  const auto reads = equation_reads(m);
  DifferenceGroups g;
  g.rows.resize(static_cast<size_t>(n));
  for (int j = 0; j < n; j++)
    for (const int i : reads[static_cast<size_t>(j)]) g.rows[static_cast<size_t>(i)].push_back(j);
  /* greedy coloring: a state joins the first group none of whose states
     an equation reading it also reads */
  std::vector<int> group(static_cast<size_t>(n), -1);
  std::vector<char> taken;
  for (int i = 0; i < n; i++) {
    taken.assign(g.groups.size() + 1, 0);
    for (const int j : g.rows[static_cast<size_t>(i)])
      for (const int k : reads[static_cast<size_t>(j)])
        if (group[static_cast<size_t>(k)] >= 0) taken[static_cast<size_t>(group[static_cast<size_t>(k)])] = 1;
    const int c = static_cast<int>(std::find(taken.begin(), taken.end(), 0) - taken.begin());
    if (c == static_cast<int>(g.groups.size())) g.groups.emplace_back();
    g.groups[static_cast<size_t>(c)].push_back(i);
    group[static_cast<size_t>(i)] = c;
  }
  return g;
}

} // namespace

const DifferenceGroups *difference_groups(const Model &m, JacobianScratch &scratch, int n)
{
  if (!scratch.groups) scratch.groups = make_difference_groups(m, n);
  const DifferenceGroups &g = *scratch.groups;
  if (g.groups.empty() || g.rows.size() != static_cast<size_t>(n) || g.groups.size() + 1 >= static_cast<size_t>(n)) return nullptr;
  return &g;
}

ErrorAction switch_to_differences(std::string resume)
{
  return ErrorAction{"Switch to differences and continue",
                     {xpp::format(R"({{"cmd":"set","kind":"num","name":"{}","text":"{}"}})", JACOBIAN_KEY, jacobian_names[JACOBIAN_DIFFERENCE]),
                      std::move(resume)}};
}

void exact_jacobian(const RunParts &s, JacobianScratch &scratch, std::uint64_t &native_work, const double *c, double t, const double *x, const double *f, int n, const JacobianForm &form, double *out)
{
  const Model &m = s.model();
  const JacobianProgram &p = m.jacobian.states;
  const auto e = entries(s, scratch, native_work, p, c, t, x, f, n, [&](size_t k) -> std::string_view { return m.uvar_names[p.columns[k]]; });
  const int mt = form.lower + form.upper + 1;
  /* where d f_row / d x_col goes in the form, -1 outside a band */
  auto at = [&](int row, int col) -> long {
    switch (form.layout) {
    case JacobianLayout::RowMajor: return static_cast<long>(row) * n + col;
    case JacobianLayout::ColumnMajor: return row + static_cast<long>(n) * col;
    case JacobianLayout::Banded: break;
    }
    const int d = col - row;
    return d < -form.lower || d > form.upper ? -1 : static_cast<long>(row) * mt + d + form.lower;
  };
  std::fill_n(out, jacobian_entries(n, form), 0.0);
  for (size_t k = 0; k < e.size(); k++) {
    if (p.rows[k] >= n || p.columns[k] >= n) continue;
    if (const long i = at(p.rows[k], p.columns[k]); i >= 0) out[i] = e[k];
  }
  if (form.discrete_map)
    for (int i = 0; i < n; i++) out[at(i, i)] -= 1;
}

void exact_constant_derivative(const RunParts &s, JacobianScratch &scratch, std::uint64_t &native_work, const double *c, int k, double t, const double *x, const double *f, int n, double *out)
{
  const auto &columns = s.model().jacobian.by_constant;
  const auto it = std::ranges::lower_bound(columns, k, {}, [](const auto &e) { return e.first; });
  if (it == columns.end() || it->first != k) std::fill_n(out, n, 0.0);
  else column(s, scratch, native_work, it->second, c, t, x, f, n, [&]() -> std::string_view {
    /* the parameter constant k is: autoX's are the model's parameters */
    const std::string_view name = s.model().parameter_name(k);
    return name.empty() ? "a constant" : name;
  }, out);
}

void exact_time_derivative(const RunParts &s, JacobianScratch &scratch, std::uint64_t &native_work, const double *c, double t, const double *x, const double *f, int n, double *out)
{
  column(s, scratch, native_work, s.model().jacobian.time, c, t, x, f, n, []() -> std::string_view { return "t"; }, out);
}

double difference_step(double eps, double x)
{
  return eps * std::max(eps, std::fabs(x));
}

namespace {
/* the step of component x: the forward one's rule, or the central one's, which ignores eps */
double step_of(const JacobianForm &form, double eps, double x)
{
  return form.central ? CENTRAL_DIFFERENCE_STEP * std::max(1.0, std::fabs(x)) : difference_step(eps, x);
}
} // namespace

JacobianForm model_jacobian_form(const RunParts &s, int n)
{
  if (!s.numerics->cv_bandflag) return {};
  return {JacobianLayout::Banded, std::min(s.numerics->cv_bandlower, n - 1), std::min(s.numerics->cv_bandupper, n - 1)};
}

int jacobian_entries(int n, const JacobianForm &form)
{
  return form.layout == JacobianLayout::Banded ? n * (form.lower + form.upper + 1) : n * n;
}

void jacobian(const JacobianEvaluate &evaluate, const double *x, const double *f0, int n, double eps, const JacobianForm &form, double *out)
{
  const bool banded = form.layout == JacobianLayout::Banded;
  const int mt = form.lower + form.upper + 1;
  std::vector<double> f1(n), fm(form.central ? n : 0);
  if (banded) std::fill_n(out, static_cast<size_t>(n) * mt, 0.0);
  for (int i = 0; i < n; i++) {
    const double r = step_of(form, eps, x[i]);
    evaluate(i, x[i] + r, f1.data());
    if (form.central) evaluate(i, x[i] - r, fm.data());
    auto entry = [&](int j) { return form.central ? (f1[j] - fm[j]) / (2 * r) : (f1[j] - f0[j]) / r; };
    switch (form.layout) {
    case JacobianLayout::RowMajor:
      for (int j = 0; j < n; j++) out[static_cast<size_t>(j) * n + i] = entry(j);
      break;
    case JacobianLayout::ColumnMajor:
      for (int j = 0; j < n; j++) out[j + static_cast<size_t>(n) * i] = entry(j);
      break;
    case JacobianLayout::Banded:
      for (int d = -form.lower; d <= form.upper; d++) {
        const int k = i - d;
        if (k < 0 || k > n - 1) continue;
        out[static_cast<size_t>(k) * mt + d + form.lower] = entry(k);
      }
      break;
    }
  }
}

void jacobian(RunParts &s, double t, const double *x, const double *f0, int n, double eps, const JacobianForm &form, double *out, double *dfdt)
{
  const bool exact = s.numerics->jacobian == JACOBIAN_EXACT;
  if (dfdt && !exact) {
    std::vector<double> xp(x, x + n), f1(n);
    const double r = difference_step(eps, t);
    s.integrator->rhs(t + r, xp.data(), f1.data(), n);
    for (int i = 0; i < n; i++) dfdt[i] = (f1[i] - f0[i]) / r;
  }
  model_jacobian(s, *s.jacobian_scratch, s.parser.constants.data(), t, [&](double *xp, double *f) { s.integrator->rhs(t, xp, f, n); }, x, f0, n, eps, form, out);
  if (dfdt && exact) exact_time_derivative(s, *s.jacobian_scratch, s.parser.native_work, s.parser.constants.data(), t, x, f0, n, dfdt);
}

void model_jacobian(const RunParts &s, JacobianScratch &scratch, const double *c, double t,
                    const std::function<void(double *x, double *f)> &evaluate_rhs, const double *x, const double *f0, int n, double eps,
                    const JacobianForm &form, double *out)
{
  if (s.numerics->jacobian == JACOBIAN_EXACT) {
    exact_jacobian(s, scratch, s.parser.native_work, c, t, x, f0, n, form, out);
    return;
  }
  std::vector<double> xp(x, x + n);
  /* the right-hand side at xp into f (for a map's fixed point, f(x)-x) */
  auto rhs = [&](double *f) {
    evaluate_rhs(xp.data(), f);
    if (form.discrete_map)
      for (int j = 0; j < n; j++) f[j] -= xp[j];
  };
  const DifferenceGroups *grouped = difference_groups(s.model(), scratch, n);
  if (!grouped) {
    auto evaluate = [&](int i, double xi, double *f) {
      xp[i] = xi;
      rhs(f);
      xp[i] = x[i];
    };
    jacobian(evaluate, x, f0, n, eps, form, out);
    return;
  }
  /* By groups, the same bits as one state at a time: an equation that
     does not read state i gets, with i perturbed, its value at x itself
     (fx, the same computation of the same values), so its entry is
     (fx-f0)/r as before; one that reads i reads no other state of i's
     group, so the group's evaluation gives it f at x with i alone
     perturbed. */
  const DifferenceGroups &g = *grouped;
  std::vector<double> fx(n), f1(n), fm(form.central ? n : 0), entry(n);
  rhs(fx.data());
  const bool banded = form.layout == JacobianLayout::Banded;
  const int mt = form.lower + form.upper + 1;
  if (banded) std::fill_n(out, static_cast<size_t>(n) * mt, 0.0);
  for (const std::vector<int> &group : g.groups) {
    for (const int i : group) xp[i] = x[i] + step_of(form, eps, x[i]);
    rhs(f1.data());
    if (form.central) {
      for (const int i : group) xp[i] = x[i] - step_of(form, eps, x[i]);
      rhs(fm.data());
    }
    for (const int i : group) xp[i] = x[i];
    for (const int i : group) {
      const double r = step_of(form, eps, x[i]);
      /* an equation that does not read i: its difference is (fx-f0)/r forward, nothing central */
      for (int j = 0; j < n; j++) entry[j] = form.central ? 0.0 : (fx[j] - f0[j]) / r;
      for (const int j : g.rows[static_cast<size_t>(i)]) entry[j] = form.central ? (f1[j] - fm[j]) / (2 * r) : (f1[j] - f0[j]) / r;
      switch (form.layout) {
      case JacobianLayout::RowMajor:
        for (int j = 0; j < n; j++) out[static_cast<size_t>(j) * n + i] = entry[j];
        break;
      case JacobianLayout::ColumnMajor:
        std::copy_n(entry.data(), n, out + static_cast<size_t>(n) * i);
        break;
      case JacobianLayout::Banded:
        for (int d = -form.lower; d <= form.upper; d++) {
          const int k = i - d;
          if (k < 0 || k > n - 1) continue;
          out[static_cast<size_t>(k) * mt + d + form.lower] = entry[k];
        }
        break;
      }
    }
  }
}

} // namespace xpp
