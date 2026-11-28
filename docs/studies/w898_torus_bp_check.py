"""W898 (#980): is the branch point (BP) xppautX labels beside the R2 of forced_pp_ns' Neimark-Sacker curve real?

Decided from the model's own equations (numpy, scipy), with none of xppautX's continuation, AUTO-07p's or XPPAUT's. A Neimark-Sacker
curve's defining system, written for the model's Poincare map P (docs/studies/w557_special_point_check.py: the forced system's period-1
cycle is the fixed point of P, and M = dP its monodromy matrix) has the unknowns y = (eps, b0, theta, v1, v2), v = v1 + i v2 in R^2 + iR^2:

    M(eps, b0) v = exp(i theta) v        (4 real equations)
    |v1|^2 + |v2|^2 = 1, c . v2 = 0      (2: the norm and the phase, c a fixed vector)

7 unknowns and 6 equations, a curve. A branch point of this system is a point where the 6 x 7 Jacobian has rank 5 (two null vectors: a
second solution curve crosses). At theta = pi the system is the period-doubling curve's (M v = -v), so where the Neimark-Sacker curve meets
it (the 1:2 resonance, R2: M with a double -1) the two curves cross, and the point is a branch point of the defining system, not of the
cycles: no multiplier is +1 there. This prints, at the true R2 and at points of the curve nearby, the smallest singular values of the
Jacobian, the null vectors, and the determinant of I - M (a multiplier +1 would make it 0).

    uv run --locked python docs/studies/w898_torus_bp_check.py
"""
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import fsolve

sys.path.insert(0, str(Path(__file__).resolve().parent))
import w557_special_point_check as w557  # noqa: E402

M_TR = 0.3175445941520383  # the cycles' TR the converged run's torus curve starts from (w585_torus_r2_check.py)
NS_START = (0.5, 0.338)  # (eps, b0) where the curve's cycle is first found
PHASE = np.array([1.0, 0.3])  # c: the phase condition c . v2 = 0
STEP = 1e-5  # of the differences dM/deps, dM/db0 (the monodromy matrix is exact to 1e-12)
DELTAS = (1e-1, 1e-2, 1e-3, 1e-4)  # theta = pi - delta: the curve's points approaching the 1:2 point


def make_cycle():
    cycle = w557.Cycle([0.33, 0.17], M_TR, 0.0)
    cycle.move_to(*NS_START)
    return cycle


def ns_point(cycle, theta, guess):
    """The (eps, b0) where M has the pair exp(+-i theta): trace = 2 cos(theta), det = 1."""
    def residual(p):
        M = cycle.multipliers(*p)
        return [np.trace(M) - 2 * np.cos(theta), np.linalg.det(M) - 1]
    return fsolve(residual, guess, xtol=1e-12)


def eigenvector(M, theta):
    """v = v1 + i v2 for exp(i theta), with the phase c . v2 = 0 and the norm 1."""
    values, vectors = np.linalg.eig(M)
    v = vectors[:, np.argmin(abs(values - np.exp(1j * theta)))].astype(complex)
    v = v * np.exp(-1j * np.angle(PHASE @ v))  # c . v real: c . v2 = 0
    return v / np.linalg.norm(v)


def jacobian(cycle, eps, b0, theta, v):
    """The 6 x 7 Jacobian of the system at (eps, b0, theta, v1, v2), columns in that order."""
    M = cycle.multipliers(eps, b0)
    dM = [(cycle.multipliers(eps + STEP, b0) - cycle.multipliers(eps - STEP, b0)) / (2 * STEP),
          (cycle.multipliers(eps, b0 + STEP) - cycle.multipliers(eps, b0 - STEP)) / (2 * STEP)]
    cycle.multipliers(eps, b0)
    e = np.exp(1j * theta)
    J = np.zeros((6, 7))
    for k in range(2):
        d = dM[k] @ v
        J[:2, k], J[2:4, k] = d.real, d.imag
    d = -1j * e * v  # d/dtheta of (M - e v)
    J[:2, 2], J[2:4, 2] = d.real, d.imag
    A = M - e * np.eye(2)  # on (v1, v2): Re and Im of A (v1 + i v2) = (A.real v1 - A.imag v2) + i (A.imag v1 + A.real v2)
    J[:2, 3:5], J[:2, 5:7] = A.real, -A.imag
    J[2:4, 3:5], J[2:4, 5:7] = A.imag, A.real
    J[4, 3:5], J[4, 5:7] = 2 * v.real, 2 * v.imag
    J[5, 5:7] = PHASE
    return J


def report(label, cycle, eps, b0, theta):
    M = cycle.multipliers(eps, b0)
    v = eigenvector(M, theta)
    J = jacobian(cycle, eps, b0, theta, v)
    U, s, Vt = np.linalg.svd(J)
    print('%s: eps = %.12f, b0 = %.12f, theta = pi%+.1e, det(I - M) = %.4f' % (label, eps, b0, theta - np.pi, np.linalg.det(np.eye(2) - M)))
    print('   singular values of the Jacobian: %s' % ' '.join('%.3e' % x for x in s))
    return s, Vt


def main():
    cycle = make_cycle()
    eps, b0 = 0.5966550338, 0.3401301118
    for theta in (np.pi - d for d in DELTAS):
        eps, b0 = ns_point(cycle, theta, (eps, b0))
        report('NS curve', cycle, eps, b0, theta)
    p = fsolve(lambda p: [np.trace(cycle.multipliers(*p)) + 2, np.linalg.det(cycle.multipliers(*p)) - 1], (eps, b0), xtol=1e-12)
    s, Vt = report('true R2', cycle, *p, np.pi)
    print('   null vectors (eps, b0, theta, v1, v2) of the true R2, the two right singular vectors of the smallest values:')
    for row in Vt[-2:]:
        print('     ' + ' '.join('%+.4f' % x for x in row))
    # the period-doubling curve through R2 is det(M + I) = 0: its tangent in (eps, b0) is perpendicular to that function's gradient
    g = np.array([(np.linalg.det(cycle.multipliers(*(p + h * e)) + np.eye(2)) - np.linalg.det(cycle.multipliers(*(p - h * e)) + np.eye(2))) / (2 * h)
                  for h in (1e-6,) for e in np.eye(2)])
    tangent = np.array([-g[1], g[0]]) / np.linalg.norm(g)
    first = Vt[-2][:2] / np.linalg.norm(Vt[-2][:2])
    print('   the period-doubling curve\'s tangent in (eps, b0) at R2: %s; the first null vector\'s (eps, b0) direction is parallel to it: |cos| = %.6f'
          % (tangent, abs(first @ tangent)))
    print('   the second null vector has no (eps, b0) part: the torus curve turns back there (eps and b0 stationary in theta)')

if __name__ == '__main__':
    main()
