"""W969 (#1053): are the cycle folds autoX labelled on motoneuron6c's cycles of the fourth Hopf point (branch -5 of the T2 pilot's diagram) real? By shooting.

The diagram is tests/autox's ode_motoneuron6c_low_amplitude description as it was before W969 (git show 30ada90f for the core; the description's
window is T2's: ampPar -0.5 to 0.62, 100000 steps reach the zigzag below). For each `--rows` row of branch `--ibr` the cycle at the row's ampPar is found by
docs/studies/floquet_check.py's `Shooter` with `--segments` segments (the cycles have multipliers of 1e6 to 1e8: the default 8 overflows beyond
row 58) and docs/studies/w960_motoneuron_floquet.py's `cycle_at`; psi, the product of (1 - mu) over the multipliers but the trivial one, is printed. A
real fold has a multiplier at +1 and psi changes sign where ampPar turns; a label with psi of one sign on both sides is spurious.

Found (row = ntot - 1; 32 segments):
row 54 (ampPar 0.0297195, before the label): psi -8.37e+01, largest multiplier 1.6e6; row 57 (0.0280551, after it): psi -4.07e+03, largest 5.6e7. psi has
one sign on both sides of the cycle_fold labelled at row 55 (ampPar 0.0291386), and ampPar falls through all of it (0.029720, 0.029139, 0.029117,
0.028582): no multiplier crosses +1, no turn. The label was spurious; W969 refuses it (autox_zero_is_beyond).
Not decided: the labelled folds at ampPar 0.02248 to 0.02252 (rows 72, 77, 81, 83). Their cycles have multipliers beyond 1e8 and no shooting from the stored state
reaches them: from row 68 on the variational equations overflow at 8, 16, 32, 64 and 128 segments (row 72: all of them), because the flow from the stored state
loses its digits to a multiplier that large; a start from the neighbouring row's solution stalls in LSODA at row 58 (more than 20 minutes). W969 gives no
verdict there; after the fix the branch ends at ampPar 0.0223171 (point 74), before the zigzag, so the description keeps none of those labels.

    uv run --locked python docs/studies/w969_motoneuron_branch4.py --diagram DIAGRAM.csv --rows 54,57 --segments 32
"""
import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import floquet_check  # noqa: E402
import w960_motoneuron_floquet as w960  # noqa: E402
from odex_model import Odex  # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--diagram', required=True)
    p.add_argument('--ibr', type=int, default=-5)
    p.add_argument('--segments', type=int, default=32)
    p.add_argument('--rows', required=True, help='comma-separated rows of the branch')
    a = p.parse_args()
    odex = Odex(ROOT / 'examples/ode/motoneuron6c.odex')
    rows = w960.rows_of(a.diagram, a.ibr)
    with tempfile.TemporaryDirectory(prefix='w969-') as tmp:
        shooter = floquet_check.Shooter(odex, dict(ampPar=0.0, CaDen_Max=w960.CA_DEN_MAX), dict(runs=[dict(parameter='ampPar')]), Path(tmp), 'ampPar', odex.states[0])
        for i in (int(k) for k in a.rows.split(',')):
            try:
                par, period, others, _ = w960.cycle_at(shooter, odex, rows[i], a.segments)
            except (SystemExit, np.linalg.LinAlgError) as e:
                print('row %3d %-11s: %s' % (i, rows[i]['itp'], e), flush=True)
                continue
            psi = np.prod([1 - m for m in others]).real
            print('row %3d %-11s ampPar %.10f period %.5f psi %+.4e  largest %.5g' % (i, rows[i]['itp'], par, period, psi, max(abs(m) for m in others)), flush=True)


if __name__ == '__main__':
    main()
