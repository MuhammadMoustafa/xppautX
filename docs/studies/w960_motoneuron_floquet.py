"""W960 (#1044): the Floquet multipliers of motoneuron6c's cycles along a branch of a diagram, by shooting (no continuation).

For every `--every`-th stored point of branch `--ibr` of an autoX diagram.csv (the pilot's, written by xppautX) the cycle at the point's
ampPar is found by docs/studies/floquet_check.py's `Shooter` (Newton's method on the return map to the section "the state of the largest relative swing = its mean",
the model's own equations with exact derivatives, the variational equations: none of xppautX's, XPPAUT's or AUTO-07p's collocation or
continuation), started from the stored state, and its monodromy matrix's multipliers are printed: the period, the largest modulus, and
the test function psi, the product of (1 - mu) over the multipliers but the trivial one, whose sign changes where a real multiplier crosses +1,
and the multipliers nearest +1 besides the trivial one (the trivial one is the one whose eigenvector is the flow f(x0), which the monodromy matrix keeps).
A fold of cycles and a branch point of cycles both have mu2 = +1 (and the parameter turns at the fold only); a period doubling has -1;
a Hopf end has a pair at exp(+-i omega T) and the cycles' amplitude going to zero. So mu2 - 1 changing sign between two stored points
puts a fold or a branch point between them.

    uv run --locked python docs/studies/w960_motoneuron_floquet.py --diagram /tmp/w960/out-T2/T2/adaptive/pilot-xppautx-on/diagram.csv \
        --ibr -4 --every 5
"""
import argparse
import csv
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'paper/benchmarks/auto/auto07p'))
import auto_reference as ar  # noqa: E402
import floquet_check  # noqa: E402
from odex_model import Odex  # noqa: E402

CA_DEN_MAX = 0.000168  # the model's parameter of the comparison's workloads (ode_motoneuron6c's description)
NEAR_ONE = 0.5  # a multiplier within this of +1 is printed


def rows_of(path, ibr):
    with open(path, newline='') as f:
        lines = [r for r in csv.DictReader(line for line in f if not line.startswith('branch,'))]
    return [r for r in lines if int(r['ibr']) == ibr]


def multipliers(shooter, x0, monodromy):
    """(all multipliers, the trivial one's index): the eigenvector of the trivial one is the flow's direction at x0"""
    values, vectors = np.linalg.eig(monodromy)
    f = shooter.func(x0, 0)[0]
    f = f / np.linalg.norm(f)
    return values, int(np.argmax(np.abs(f @ vectors)))


def cycle_at(shooter, odex, r, segments=floquet_check.SEGMENTS):
    """(ampPar, period, x0, the multipliers but the trivial one, the trivial one) of the cycle the diagram row `r` stores (W969: a cycle with a
    multiplier of 1e8 needs more `segments` than the default)"""
    par = float(r['values'].split(';')[0])
    x = np.array([float(r['u0.' + s.upper()]) for s in odex.states])
    period, x0, monodromy = shooter.multiple_shooting(x, par, float(r['per']), segments)
    values, trivial = multipliers(shooter, x0, monodromy)
    return par, period, [m for k, m in enumerate(values) if k != trivial], values[trivial]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--diagram', required=True)
    p.add_argument('--ibr', type=int, required=True, help="the branch's number in the diagram (the cycle branches are negative)")
    p.add_argument('--every', type=int, default=5)
    p.add_argument('--rows', help="comma-separated rows of the branch, instead of --first, --last and --every")
    p.add_argument('--segments', type=int, default=floquet_check.SEGMENTS, help="of multiple shooting")
    p.add_argument('--first', type=int, default=0, help="the first row of the branch")
    p.add_argument('--last', type=int, default=None, help="the last row of the branch (default: its end)")
    a = p.parse_args()
    odex = Odex(ROOT / 'examples/ode/motoneuron6c.odex')
    rows = rows_of(a.diagram, a.ibr)
    last = len(rows) - 1 if a.last is None else a.last
    picks = [int(k) for k in a.rows.split(',')] if a.rows else sorted(set(range(a.first, last + 1, a.every)) | {last})
    parameters = dict(ampPar=0.0, CaDen_Max=CA_DEN_MAX)
    with tempfile.TemporaryDirectory(prefix='w960-') as tmp:
        shooter = floquet_check.Shooter(odex, parameters, dict(runs=[dict(parameter='ampPar')]), Path(tmp), 'ampPar', odex.states[0])
        for i in picks:
            r = rows[i]
            try:
                par, period, others, trivial = cycle_at(shooter, odex, r, a.segments)
            except SystemExit as e:
                print('row %3d ampPar %.10f: %s' % (i, float(r['values'].split(';')[0]), e), flush=True)
                continue
            near = sorted((m for m in others if abs(m - 1) < NEAR_ONE), key=lambda m: abs(m - 1))[:3]
            biggest = max(others, key=abs)
            psi = np.prod([1 - m for m in others]).real  # the test function of a fold or a branch point: its sign changes where a real multiplier crosses +1
            print('row %3d lab %3s %-18s ampPar %.10f period %.5f (diagram %.5f) psi %+.4e  near +1: %s  largest %.5g%+.3gj  trivial %.8f' % (
                i, r['lab'], r['itp'], par, period, float(r['per']), psi, ' '.join('%.7g%+.2gj' % (m.real, m.imag) if abs(m.imag) > 1e-9 else '%.7g' % m.real for m in near),
                biggest.real, biggest.imag, trivial.real), flush=True)


if __name__ == '__main__':
    main()
