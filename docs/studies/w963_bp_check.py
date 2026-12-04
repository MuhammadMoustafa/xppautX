#!/usr/bin/env python3
"""W963 (#1047): is there a second branch of cycles at motoneuron6c's cycle branch points? An independent check from the
model's own equations (scipy), with none of xppautX's continuation or collocation.

    uv run --locked python docs/studies/w963_bp_check.py [--diagram CSV]

ode_motoneuron6c_follow_all's cycles from the second Hopf point (branch -4 of its baseline) have a cycle branch point
at ampPar 0.19262654 (label 15); the branch switched there (+DS) has one at 0.19490056 (label 19, branch -5). A
branch point of cycles is a point where two branches of cycles cross: the shooting equations G(x, T, p) = (Phi_T(x; p) - x,
phase) have there a two-dimensional kernel (and the monodromy matrix a second multiplier at 1). For each cycle
named below this prints

  - the cycle refined to the model's equations at its parameter (tools/autox-profile/closure_check.py's refine) and its
    period;
  - the monodromy matrix by central differences of the flow at 1e-7 of a state's size (closure_check.py's 1e-5 is too coarse for
    multipliers near 500; the multipliers themselves are then good to about 1e-2, too poor to show a double multiplier at 1,
    which is why the kernel's size is read from the bordered matrix below) and the multipliers nearest to 1;
  - the singular values of the bordered shooting matrix [Phi_x - I, f(Phi), Phi_p; f(x0) . , 0, 0] (n + 1 rows,
    n + 2 columns): the smallest is the kernel's one dimension (1e-6 here); a second small one, zero within the
    differencing's error, would be a crossing of two branches, and a second one that stays near 1e-3 or more, as at
    every cycle printed, a point where one branch passes;
  - for label 19's cycle, where it lies: the minimum of VS of the cycle of branch -4's descending leg between the two stored
    points around its parameter, interpolated to that parameter, against label 19's own (the same value: the cycle is
    branch -4's, which no branch crosses).
"""
import argparse
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for sub in ('tools', 'tools/autox-profile', 'tools/python-integration'):
    sys.path.insert(0, str(ROOT / sub))
import closure_check as C  # noqa: E402
from autoxcompare import diagram_rows  # noqa: E402

FLOW_STEP = 1e-7  # of a state's size: the flow's central differences (closure_check's 1e-5 is too coarse for multipliers near 500)
PARAMETER_STEP = 1e-7  # of ampPar, for Phi_p


def bordered(port, parameter, x, period):
    """The (n+1) x (n+2) matrix of the shooting equations in (x, T, p)"""
    n = len(x)
    model = port.at(parameter)
    phi_x = C.monodromy(model, x, period)
    end = C.flow(model, x, period).y[:, -1]
    h = PARAMETER_STEP
    ends = [C.flow(port.at(parameter + s * h), x, period).y[:, -1] for s in (1, -1)]
    matrix = np.zeros((n + 1, n + 2))
    matrix[:n, :n] = phi_x - np.eye(n)
    matrix[:n, n] = model.rhs(0, end)
    matrix[:n, n + 1] = (ends[0] - ends[1]) / (2 * h)
    matrix[n, :n] = model.rhs(0, x)
    return matrix, phi_x


def report(port, row, label):
    cycle = C.Cycle(row, port.states)
    model = port.at(cycle.parameter)
    x, period, residual = C.refine(model, cycle)
    matrix, phi_x = bordered(port, cycle.parameter, x, period)
    mu = sorted(np.linalg.eigvals(phi_x), key=lambda m: abs(m - 1))
    sv = np.linalg.svd(matrix, compute_uv=False)
    print('%s %s: ampPar %.10g, period %.8g (shooting residual %.1g); multipliers nearest 1: %s; smallest three bordered singular values %s'
          % (label, cycle.label, cycle.parameter, period, residual, ', '.join(C.text(m) for m in mu[:4]),
             ' '.join('%.2g' % s for s in sv[-3:])))
    return x, period


def main():
    C.RELATIVE_STEP = FLOW_STEP
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--diagram', type=Path, default=C.DIAGRAM)
    args = p.parse_args()
    port = C.Port(C.MODEL)
    rows = [r for r in diagram_rows(args.diagram.read_bytes()) if r['calc'] == 'periodic']
    at = lambda ibr, ntot: next(r for r in rows if r['ibr'] == str(ibr) and r['ntot'] == str(ntot))
    # the cycles of branch -4 around label 15's branch point (its ascending leg), and the cycles of its descending leg around
    # label 19's: the bordered matrix's second smallest singular value goes to zero where two branches cross, and stays
    # where one branch passes
    for ntot in (126, 127):
        report(port, at(-4, ntot), 'branch -4 ascending leg    ')
    report(port, at(-4, 128), 'branch point label 15       ')
    for ntot in (129, 130):
        report(port, at(-4, ntot), 'branch -4 ascending leg    ')
    for ntot in (138, 139):
        report(port, at(-4, ntot), 'branch -4 descending leg   ')
    report(port, at(-5, 3), 'branch point label 19       ')
    for ntot in (140, 141):
        report(port, at(-4, ntot), 'branch -4 descending leg   ')
    bp, lower, upper = (C.Cycle(at(*k), port.states) for k in ((-5, 3), (-4, 139), (-4, 140)))
    weight = (bp.parameter - upper.parameter) / (lower.parameter - upper.parameter)
    interpolated = weight * lower.lo[0] + (1 - weight) * upper.lo[0]
    print('label 19: minimum of VS %.5f; branch -4 descending leg at that ampPar (between points 139 and 140) %.5f' % (bp.lo[0], interpolated))
    return 0


if __name__ == '__main__':
    sys.exit(main())
