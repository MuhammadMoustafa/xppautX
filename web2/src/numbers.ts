/* Pure number helpers shared by the page's modules (one owner: a clamp written again in another file is a duplicate). */

/** v kept within [lo, hi]; the bounds may come in either order (the range is the one between them) */
export function clamp(v: number, lo: number, hi: number): number {
  return Math.max(Math.min(lo, hi), Math.min(Math.max(lo, hi), v));
}
