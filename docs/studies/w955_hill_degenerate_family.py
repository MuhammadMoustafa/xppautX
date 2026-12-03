"""W955 (#1038): the cycles of hill_cycles' second Hopf point (mu = -c = 0.3) are a vertical family, so no fold is on them.

At c + mu = 0 the (w, v) subsystem of tools/models/hill_cycles.odex is an undamped linear oscillator beside the Hopf normal form's
origin (x = y = 0): a cycle of every amplitude at the same mu, period 2 pi / sqrt(d). The monodromy matrix of each, by the model's
own variational equations (shooting, scipy), has the multipliers 1, 1 (the trivial one and the amplitude direction) and
exp(mu T) twice, whatever the amplitude: none crosses +1 and the parameter never turns, so every cycle_fold label on the branch
(xppautX's 23 and 22, XPPAUT's 19 and 14) is the fold test function's noise around its double zero.

    uv run --locked python docs/studies/w955_hill_degenerate_family.py
"""
import numpy as np
from scipy.integrate import solve_ivp

C, D, Q, MU = -0.3, 0.25, 0.3, 0.3  # the pd description's parameters (d, q) and the second Hopf point's mu = -c
PERIOD = 2 * np.pi / np.sqrt(D)


def rhs(u):
    x, y, w, v = u
    return [MU * x - y - x * (x * x + y * y), x + MU * y - y * (x * x + y * y), v, -(D + Q * x) * w - (C + MU) * v]


def variational(_, z):
    x, y, w, v = z[:4]
    jac = np.array([[MU - 3 * x * x - y * y, -1 - 2 * x * y, 0, 0], [1 - 2 * x * y, MU - x * x - 3 * y * y, 0, 0],
                    [0, 0, 0, 1], [-Q * w, 0, -(D + Q * x), -(C + MU)]])
    return np.concatenate([rhs(z[:4]), (jac @ z[4:].reshape(4, 4)).ravel()])


for amplitude in (0.05, 0.5, 1.7):
    z = solve_ivp(variational, [0, PERIOD], np.concatenate([[0, 0, amplitude, 0], np.eye(4).ravel()]), rtol=1e-12, atol=1e-14).y[:, -1]
    print(amplitude, np.round(sorted(np.linalg.eigvals(z[4:].reshape(4, 4)), key=abs), 6))
print('exp(mu T) =', np.exp(MU * PERIOD))
