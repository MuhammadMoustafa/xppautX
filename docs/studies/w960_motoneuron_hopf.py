"""W960 (#1044): the Hopf point cycles of motoneuron6c end at (W959 #1043), from the model's own equations.

The equilibrium of examples/ode/motoneuron6c.odex at ampPar (Newton's method with the exact Jacobian of
docs/studies/floquet_check.py's equation file, from the steady branch's stored Hopf point) and the eigenvalues of its Jacobian: the
Hopf parameter is where the complex pair with the largest real part has real part zero (a root found by bisection), its period 2 pi / omega.
The cycles branches -4, -7 and -9 of the pilot's diagram end at 0.1942746575 with period 24.198, the steady branch's Hopf point is
0.19427431999 with period 24.19058, XPPAUT's 0.1942745 with 24.190711.

    uv run --locked python docs/studies/w960_motoneuron_hopf.py --diagram /tmp/w960/on-diagram.csv
"""
import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'paper/benchmarks/auto/auto07p'))
import floquet_check  # noqa: E402
import w960_motoneuron_floquet as scan  # noqa: E402
from odex_model import Odex  # noqa: E402

NEWTON_STEPS = 20
NEWTON_TOLERANCE = 1e-12  # relative, of the equilibrium's residual
BISECTIONS = 60


def equilibrium(shooter, par, x):
    shooter.par[shooter.slot] = par
    for _ in range(NEWTON_STEPS):
        f, jac = shooter.func(x, 1)
        if np.max(np.abs(f)) < NEWTON_TOLERANCE * max(1.0, np.max(np.abs(x))):
            return x, jac
        x = x - np.linalg.solve(jac, f)
    raise SystemExit('the equilibrium did not converge at ampPar %r' % par)


def leading_pair(jac):
    values = np.linalg.eigvals(jac)
    complex_pair = [v for v in values if v.imag > 1e-9]
    return max(complex_pair, key=lambda v: v.real)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--diagram', required=True)
    p.add_argument('--hopf-label', type=int, default=7, help="the steady branch's label of the Hopf point to start from")
    a = p.parse_args()
    odex = Odex(ROOT / 'examples/ode/motoneuron6c.odex')
    row = next(r for r in scan.rows_of(a.diagram, 1) if int(r['lab']) == a.hopf_label)
    par0 = float(row['values'].split(';')[0])
    x0 = np.array([float(row['u0.' + s.upper()]) for s in odex.states])
    with tempfile.TemporaryDirectory(prefix='w960-') as tmp:
        shooter = floquet_check.Shooter(odex, dict(ampPar=0.0, CaDen_Max=scan.CA_DEN_MAX), dict(runs=[dict(parameter='ampPar')]), Path(tmp), 'ampPar', odex.states[0])
        lo, hi = par0 - 1e-4, par0 + 1e-4
        reals = []
        x = x0
        for par in (lo, hi):
            x, jac = equilibrium(shooter, par, x0)
            reals.append(leading_pair(jac).real)
        if reals[0] * reals[1] > 0:
            raise SystemExit('no sign change of the leading pair\'s real part in [%r, %r]: %r' % (lo, hi, reals))
        for _ in range(BISECTIONS):
            mid = 0.5 * (lo + hi)
            x, jac = equilibrium(shooter, mid, x0)
            if leading_pair(jac).real * reals[0] > 0:
                lo = mid
            else:
                hi = mid
        pair = leading_pair(jac)
        print('Hopf point: ampPar %.10f, pair %.3e%+.8fj, period %.6f' % (mid, pair.real, pair.imag, 2 * np.pi / pair.imag))
        for par in (0.1942744606, 0.1942746575):
            x, jac = equilibrium(shooter, par, x0)
            pair = leading_pair(jac)
            print('ampPar %.10f: leading pair %.3e%+.8fj (real part / imaginary part %.2e)' % (par, pair.real, pair.imag, pair.real / pair.imag))


if __name__ == '__main__':
    main()
