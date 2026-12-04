"""An independent check of a cycle's Floquet multipliers (W550 #615, W551 #616).

A fold of cycles has a multiplier at 1 besides the trivial one, a branch point of cycles too, a period doubling
one at -1. This computes the multipliers of the cycle the model's own equations give at a parameter, with none
of xppautX's, XPPAUT's or AUTO-07p's continuation or collocation, and with the Jacobian differentiated from the
equations, not differenced (XPPAUT's and AUTO-07p's step 1e-7*(1+|u|) is too large for PY_S1Bf's tiny states,
docs/auto-references.md W455):

  - the equations are a C file with exact derivatives: PY_S1Bf's is the hand-written
    paper/benchmarks/auto/auto07p/py_s1bf.c (`--c`), any other model's is paper/benchmarks/auto/auto07p/exact_source.py's
    forward-mode differentiation of the model's own formulas (W459, checked there against Richardson differences);
    compiled here and called through ctypes;
  - the cycle is found by Newton's method on the return map to a section (a state crossing a level upward), from the
    state of the nearest point of the diagram baseline, the map's derivative from the variational equations below;
  - the monodromy matrix is the solution of the variational equations Y' = J(x) Y, Y(0) = I, over the period of
    that return, integrated column by column with the state (the equations are linear in Y; nothing in
    the solution is differenced); its eigenvalues are the multipliers. `--difference` also prints the multipliers of the
    monodromy matrix got by central differences of the flow, to show what differencing does to them.

    uv run --locked python docs/studies/floquet_check.py --description ode_mu26_control --section SmV=-20 \
        --parameter SmIapp 0.09994824 0.9990257
    uv run --locked python docs/studies/floquet_check.py --odex PY_S1Bf.odex --c paper/benchmarks/auto/auto07p/py_s1bf.c \
        --diagram diagram.csv --section v --parameter Iapp 16394.43 16409
    uv run --locked python docs/studies/floquet_check.py --description ode_mu26_blocked --section SmV=-20 --norm \
        --parameter SmIapp 0.06999999993641051

Prints the period and the largest multipliers (by modulus) at each parameter value, with --norm the cycle's L2 norm too.
"""
import argparse
import csv
import math
import re
import ctypes
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.integrate import quad_vec, solve_ivp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'paper/benchmarks/auto/auto07p'))
import auto_reference as ar  # noqa: E402
import exact_source  # noqa: E402
from odex_model import Odex  # noqa: E402

AUTO_INCLUDE = Path.home() / 'xppautx-comparison/build/auto-07p/include'  # auto_f2c.h (integer, doublereal)
RTOL, ATOL = 1e-11, 1e-13
RELATIVE_STEP = 1e-6  # of a state's size, for --difference's central differences
STATE_FLOOR = 1e-2  # a state smaller than this is perturbed by RELATIVE_STEP times this
CONVERGED = 1e-9  # the section's return state, relative to the state (floor 1e-3), below which the cycle is found
MIN_PERIOD = 1.0  # a return sooner than this is the section's own crossing at the start of the integration
WARMUP = 3  # forward returns before Newton's method
MAX_NEWTON = 30  # Newton steps on the return map before the cycle is called not found
SEGMENTS = 8  # of multiple_shooting
MAX_TIME = 1e6  # of one return
SHOWN = 4  # multipliers printed
NORM_TOLERANCE = 1e-12  # relative, of --norm's quadrature over the period (the integration's own error is RTOL)
NORM_INTERVALS = 20000  # of that quadrature: a cycle near a SNIC spends most of its period in one slow stretch


def compile_equations(text_path, scratch):
    subprocess.run(['gcc', '-std=gnu17', '-O2', '-ffp-contract=off', '-fPIC', '-shared', '-I', str(AUTO_INCLUDE), str(text_path),
                    '-lm', '-o', str(scratch / 'libmodel.so')], check=True, capture_output=True)
    return ctypes.CDLL(str(scratch / 'libmodel.so'))


def nearest_cycle_point(diagram, odex, slot, target):
    """The state of the periodic point of a run continuing the parameter in `slot` (AUTO's PAR number) nearest `target`."""
    with open(diagram, newline='') as f:
        rows = [r for r in csv.DictReader(line for line in f if not line.startswith('branch,')) if float(r['per']) > 0 and int(r['icp1']) + 1 == slot]  # icp1 is 0-based
    row = min(rows, key=lambda r: abs(float(re.split(r'[;\s]', r['values'])[0]) - target))
    return np.array([float(row['u0.' + s.upper()]) for s in odex.states])


class UserFunctions(ctypes.Structure):
    """auto_f2c.h's `user_function_list`: the equation file's functions are static, reached through this table."""
    _fields_ = [(name, ctypes.c_void_p) for name in ('func', 'stpnt', 'bcnd', 'icnd', 'fopt', 'pvls')] + [('uses_fortran', ctypes.c_int)]


FUNC = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, *[ctypes.c_void_p] * 3, ctypes.c_int, *[ctypes.c_void_p] * 3)
STPNT = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_double, ctypes.c_void_p, ctypes.c_void_p)


def pointer(array):
    return array.ctypes.data_as(ctypes.c_void_p)


class Shooter:
    """The model's cycles by shooting, with its equations' exact derivatives: `cycle(x, target)` at `parameter` = target, from the state x
    near it, and `monodromy` of a cycle (W960 #1044: docs/studies/w960_motoneuron_floquet.py uses them along a branch)."""

    def __init__(self, odex, parameters, d, scratch, parameter, section, c_file=None):
        self.odex, self.parameter = odex, parameter
        self.name, _, level = section.partition('=')
        self.section_index = odex.states.index(self.name)
        self.n = n = len(odex.states)
        eqs = ar.Equations(odex, parameters)
        if c_file is None:
            c_file = scratch / 'exact.c'
            c_file.write_text(exact_source.source(eqs, [0.0] * n, d))
        lib = compile_equations(c_file, scratch)
        self.par = np.zeros(max(eqs.npar, ar.PERIOD))
        user = UserFunctions.in_dll(lib, 'user')
        self.compiled_func, compiled_stpnt = FUNC(user.func), STPNT(user.stpnt)
        compiled_stpnt(n, 0.0, pointer(np.zeros(n)), pointer(self.par))
        for k, v in parameters.items():
            self.par[eqs.slot[k] - 1] = v
        self.slot = eqs.slot[parameter] - 1
        self.icp = np.array([self.slot + 1], dtype=np.intc)
        self.level = float(level) if level else None

    def func(self, u, ijac):
        n = self.n
        f, dfdu, dfdp = np.empty(n), np.zeros((n, n), order='F'), np.zeros((n, max(self.slot + 1, 1)), order='F')
        self.compiled_func(n, pointer(u), pointer(self.icp), pointer(self.par), ijac, pointer(f), pointer(dfdu), pointer(dfdp))
        return f, dfdu

    def rhs(self, t, u):
        return self.func(u, 0)[0]

    def variational(self, t, w):
        f, j = self.func(w[:self.n], 1)
        out = np.concatenate([f, j @ w[self.n:]])
        if not np.all(np.isfinite(out)):  # W969: an overflowed integration (a multiplier of 1e8 over a long segment) otherwise goes on with NaN, storing every step: 11 GB
            raise SystemExit('the variational equations overflowed: use more segments')
        return out

    def flow(self, x, time, events=None):
        return solve_ivp(self.rhs, (0, time), x, method='LSODA', rtol=RTOL, atol=ATOL, events=events)

    def transition(self, x0, time):
        """the state at `time` from x0 and the matrix of the variational equations over it (the monodromy matrix when `time` is a cycle's
        period), one column at a time with the state (a matrix at once lost 4e-7 of the trivial multiplier)"""
        n = self.n
        ends = [solve_ivp(self.variational, (0, time), np.concatenate([x0, np.eye(n)[:, k]]), method='LSODA', rtol=RTOL, atol=ATOL).y[:, -1]
                for k in range(n)]
        return ends[0][:n], np.array([e[n:] for e in ends]).T

    def monodromy(self, x0, period):
        return self.transition(x0, period)[1]

    def section_return(self, x0, at):
        """the time and state of the next upward crossing of the section after x0 (a state on the section or not): the first
        MIN_PERIOD is integrated before the crossing is watched, so the one x0 is on does not count"""
        def crossing(t, u):
            return u[self.section_index] - at
        crossing.direction = 1
        crossing.terminal = True
        x_after = self.flow(x0, MIN_PERIOD).y[:, -1]
        r = self.flow(x_after, MAX_TIME, crossing)
        if not len(r.t_events[0]):
            raise SystemExit('no crossing of %s = %r up to t = %g at %s = %r' % (self.name, at, MAX_TIME, self.parameter, self.par[self.slot]))
        return MIN_PERIOD + r.t_events[0][0], r.y_events[0][0]

    def cycle(self, x, target, warmup=WARMUP):
        """the cycle at `parameter` = target that Newton's method on the return map finds from the state x: (period, a state of it on the section);
        an unstable cycle takes `warmup` 0, since the flow pulls a state away from it"""
        self.par[self.slot] = target
        at = self.level if self.level is not None else x[self.section_index]
        x0 = self.section_return(x, at)[1]
        unit = np.zeros(self.n)
        unit[self.section_index] = 1.0
        for _ in range(warmup):  # a few returns of the flow, which pull a stable cycle's neighbours in
            x0 = self.section_return(x0, at)[1]
        for _ in range(MAX_NEWTON):
            # Newton's method on the return map P (x0 on the section): DP = (I - f(x1) e^T / (e . f(x1))) Phi, e the section's state
            period, x1 = self.section_return(x0, at)
            if np.max(np.abs(x1 - x0) / np.maximum(np.abs(x0), 1e-3)) < CONVERGED:
                return period, x0
            f1 = self.func(x1, 0)[0]
            dp = (np.eye(self.n) - np.outer(f1, unit) / f1[self.section_index]) @ self.monodromy(x0, period)
            step = np.linalg.lstsq(dp - np.eye(self.n), -(x1 - x0), rcond=None)[0]
            x0 = x0 + step - unit * step[self.section_index]  # stay on the section
        raise SystemExit('the cycle did not converge in %d Newton steps at %s = %r' % (MAX_NEWTON, self.parameter, target))


    def multiple_shooting(self, x, target, period, segments=SEGMENTS):
        """the cycle at `parameter` = target by multiple shooting, for a cycle too unstable for one return (a multiplier of 1e3 turns a
        1e-4 error of the start into a lost orbit): from the state x on or near it and a guess of the period, `segments` states x_k with
        phi_h(x_k) = x_k+1 (h = T / segments, x_segments = x_0) and the phase condition (x_0 - x) . f(x) = 0, Newton's method on all
        of them and T together with the variational equations of each segment. Returns (period, x_0, the monodromy matrix at x_0: the product of
        the segments' matrices))"""
        n, m = self.n, segments
        self.par[self.slot] = target
        f_ref = self.func(x, 0)[0]
        xs = [x]
        for k in range(1, m):
            xs.append(self.flow(xs[-1], period / m).y[:, -1])
        z = np.concatenate(xs + [[period]])
        for _ in range(MAX_NEWTON):
            h = z[-1] / m
            f = np.empty(n * m + 1)
            jac = np.zeros((n * m + 1, n * m + 1))
            matrices = []
            for k in range(m):
                end, phi = self.transition(z[k * n:(k + 1) * n], h)
                matrices.append(phi)
                nxt = (k + 1) % m
                f[k * n:(k + 1) * n] = end - z[nxt * n:(nxt + 1) * n]
                jac[k * n:(k + 1) * n, k * n:(k + 1) * n] += phi
                jac[k * n:(k + 1) * n, nxt * n:(nxt + 1) * n] -= np.eye(n)
                jac[k * n:(k + 1) * n, -1] = self.func(end, 0)[0] / m
            f[-1] = (z[:n] - x) @ f_ref
            jac[-1, :n] = f_ref
            if np.max(np.abs(f[:-1]) / np.maximum(np.abs(np.tile(z[:n], m)), 1e-3)) < CONVERGED:
                monodromy = np.eye(n)
                for phi in matrices:
                    monodromy = phi @ monodromy
                return z[-1], z[:n], monodromy
            z = z + np.linalg.solve(jac, -f)
        raise SystemExit('the cycle did not converge in %d Newton steps at %s = %r' % (MAX_NEWTON, self.parameter, target))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--description', help="a tests/autox description's name: its model, parameters and diagram baseline")
    source.add_argument('--odex', help='a model (.odex); needs --diagram')
    p.add_argument('--c', help='a hand-written C equation file with exact derivatives (default: generated from the model)')
    p.add_argument('--diagram', help='a diagram.csv whose periodic points start the cycle')
    p.add_argument('--section', required=True, help="NAME[=LEVEL]: the state crossing LEVEL upward once per cycle (default: the start state's own value)")
    p.add_argument('--parameter', required=True, help='the parameter checked')
    p.add_argument('--difference', action='store_true', help="also the multipliers of a central-difference monodromy matrix")
    p.add_argument('--norm', action='store_true', help="also the cycle's L2 norm, AUTO's: the root of the period's mean of the states' squares (W578)")
    p.add_argument('values', nargs='+', type=float)
    a = p.parse_args()
    if a.description:
        d = ar.read_description(ROOT / 'tests/autox' / (a.description + '.json'))
        odex, parameters, diagram = Odex(ROOT / d['model']), d.get('parameters', {}), ROOT / 'tests/autox' / (a.description + '.diagram.csv')
    else:
        d = dict(runs=[dict(parameter=a.parameter)])
        odex, parameters, diagram = Odex(Path(a.odex)), {}, Path(a.diagram)
    with tempfile.TemporaryDirectory(prefix='floquet-') as tmp:
        shooter = Shooter(odex, parameters, d, Path(tmp), a.parameter, a.section, Path(a.c) if a.c else None)
        n = shooter.n
        for target in a.values:
            x = nearest_cycle_point(diagram, odex, shooter.slot + 1, target)
            period, x0 = shooter.cycle(x, target)
            if a.norm:
                cycle = solve_ivp(shooter.rhs, (0, period), x0, method='LSODA', rtol=RTOL, atol=ATOL, dense_output=True).sol
                mean_square = quad_vec(lambda t: (cycle(t) ** 2).sum(), 0, period, epsrel=NORM_TOLERANCE, limit=NORM_INTERVALS)[0] / period
                print('%s %r: period %.8f, L2 norm %.10f' % (a.parameter, target, period, math.sqrt(mean_square)))
            monodromies = {'exact': shooter.monodromy(x0, period)}
            if a.difference:
                phi = np.empty((n, n))
                for i in range(n):
                    h = RELATIVE_STEP * max(abs(x0[i]), STATE_FLOOR)
                    ends = []
                    for sign in (1, -1):
                        start = x0.copy()
                        start[i] += sign * h
                        ends.append(shooter.flow(start, period).y[:, -1])
                    phi[:, i] = (ends[0] - ends[1]) / (2 * h)
                monodromies['difference'] = phi
            for kind, phi in monodromies.items():
                multipliers = sorted(np.linalg.eigvals(phi), key=lambda m: -abs(m))
                print('%s %r: period %.8f, %s Jacobian, largest multipliers %s' % (a.parameter, target, period, kind, ', '.join(
                    '%.8g%+.3gj' % (m.real, m.imag) if m.imag else '%.8g' % m.real for m in multipliers[:SHOWN])))


if __name__ == '__main__':
    main()
