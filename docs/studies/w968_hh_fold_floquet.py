"""W968 (#1052): is there a fold of cycles on hodgkin_huxley's branch where autoX labels one (I = 7.92168)? By shooting.

For each `--rows` row of branch `--ibr` of tests/autox/hodgkin_huxley_hopf_pair.diagram.csv (the diagram xppautX writes) the cycle at the row's I (or at
each `--at` value of I, from the row's state) is found by docs/studies/floquet_check.py's `Shooter` (multiple shooting on the model's own equations
with exact derivatives and the variational equations: none of xppautX's, XPPAUT's or AUTO-07p's collocation or continuation), and the multipliers
and the test function psi, the product of (1 - mu) over the multipliers but the trivial one, are printed. A fold of cycles has a real multiplier at +1,
so psi changes sign across it, and the shooting system is singular there.

Found (the baseline's rows of branch -2, 0-based: row 5 the fold at I = 7.84625, row 6 the one at I = 7.921685 W968 labels): row 4 (I = 7.9102) mu = 0.216;
row 5 mu = 0.9992 (the fold, 8e-4 off 1); row 6 at its own I mu = 0.702 (the other multipliers 7e-10 and 4494); at I = 7.92168 mu = 0.361 (8883): mu
rises towards 1 as I rises by 5e-6, and from I = 7.92169 on the shooting system is singular (Newton's matrix: LinAlgError) and no cycle of that state
is found at 7.9217: the cycle ceases to exist there, the fold at I about 7.92169, 4e-6 above the stored 7.921685 (a collocation with 30 intervals
puts a point of so sharp a turn that near). I rises from 7.846 to 7.9217 and falls back to 7.416: a turn.

    uv run --locked python docs/studies/w968_hh_fold_floquet.py --ibr -2 --rows 4,5,6
    uv run --locked python docs/studies/w968_hh_fold_floquet.py --ibr -2 --rows 6 --at 7.92168
"""
import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import floquet_check  # noqa: E402
import w960_motoneuron_floquet as w960  # noqa: E402
from odex_model import Odex  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DIAGRAM = ROOT / 'tests/autox/hodgkin_huxley_hopf_pair.diagram.csv'


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--diagram', default=str(DIAGRAM))
    p.add_argument('--ibr', type=int, default=-2, help="the cycle branch's number in the diagram")
    p.add_argument('--segments', type=int, default=floquet_check.SEGMENTS, help="of multiple shooting: a cycle with a multiplier of 1e6 needs many")
    p.add_argument('--at', help="comma-separated values of I: the cycle at each, from each row's state, instead of at the row's own I")
    p.add_argument('--rows', required=True, help='comma-separated rows of the branch')
    a = p.parse_args()
    odex = Odex(ROOT / 'tools/models/hodgkin_huxley.odex')
    rows = w960.rows_of(a.diagram, a.ibr)
    with tempfile.TemporaryDirectory(prefix='w968-') as tmp:
        shooter = floquet_check.Shooter(odex, dict(I=0.0), dict(runs=[dict(parameter='I')]), Path(tmp), 'I', odex.states[0])
        for i, at in ((int(k), v) for k in a.rows.split(',') for v in (a.at.split(',') if a.at else [None])):
            r = rows[i]
            par = float(at) if at is not None else float(r['values'].split(';')[0])
            x = np.array([float(r['u0.' + s.upper()]) for s in odex.states])
            try:
                period, x0, monodromy = shooter.multiple_shooting(x, par, float(r['per']), a.segments)
            except (SystemExit, np.linalg.LinAlgError) as e:  # no cycle found, or the shooting system singular
                print('row %3d I %.10f: %s' % (i, par, e), flush=True)
                continue
            values, trivial = w960.multipliers(shooter, x0, monodromy)
            others = [m for k, m in enumerate(values) if k != trivial]
            psi = np.prod([1 - m for m in others]).real
            near = min(others, key=lambda m: abs(m - 1))
            rest = ' '.join('%.6g%+.2gj' % (m.real, m.imag) if abs(m.imag) > 1e-9 else '%.6g' % m.real for m in sorted(others, key=abs))
            print('row %3d %-10s I %.10f period %.5f psi %+.4e  nearest +1: %.7g%+.2gj  trivial %.8f  others: %s' % (
                i, r['itp'], par, period, psi, near.real, near.imag, values[trivial].real, rest), flush=True)


if __name__ == '__main__':
    main()
