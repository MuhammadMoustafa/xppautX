/* The core's numerics toolbox: Fourier transform, random numbers, linear
   algebra, special functions. See xpp_math.h for what each does and for
   the copies left elsewhere on purpose. */
#include "xpp_math.h"
#include "../third_party/musl-bessel/bessel.h"

#include "xpp_log.h"
#include "xpp_text.h"

#include <cmath>
#include <algorithm>
#include <numeric>
#include <limits>
#include <complex>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <array>
#include <charconv>
#include <numbers>
#include <sstream>
#include <string>
#include <vector>

/* The unmodified musl C sources call this bridge to the numerics owner.
   C linkage is declared once, in third_party/musl-bessel/bessel.h. */
double xpp_musl_sin(double x) { return xpp::math::sin(x); }
double xpp_musl_cos(double x) { return xpp::math::cos(x); }
double xpp_musl_log(double x) { return xpp::math::log(x); }

/* the core is single-threaded: no thread pool */
#define POCKETFFT_NO_MULTITHREADING
/* gcc 16 (MSYS2 UCRT64) reports multi_iter's p_i/p_o as maybe used
   uninitialized: advance() sets them before any read, a false positive in
   vendored code, silenced here only (clang has no such warning) */
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wmaybe-uninitialized"
#endif
/* the twiddle factors' cos and sin: ours, correctly rounded (third_party/pocketfft/README.md) */
#define POCKETFFT_COS(x) ::xpp::math::cos(x)
#define POCKETFFT_SIN(x) ::xpp::math::sin(x)
#include "../third_party/pocketfft/pocketfft_hdronly.h"
#if defined(__GNUC__) && !defined(__clang__)
#pragma GCC diagnostic pop
#endif

namespace xpp {

/* ------------------------------------------------------------------ */
/* Fourier transform                                                   */

namespace {

using cplx = std::complex<double>;

/* pocketfft throws only std::bad_alloc here (the shapes and strides are
   always valid): a loud, final exit (xpp::out_of_memory) */
[[noreturn]] void fft_failed(const std::exception &e, size_t n)
{
    xpp::log(XPP_LOG_ERROR, "Fourier transform of {} points failed: {}\n", n, e.what());
    std::exit(1);
}

} // namespace

void fft(std::span<double> re, std::span<double> im, int sign, double factor)
{
    const size_t n = re.size();
    if (n == 0) return;
    try {
        std::vector<cplx> c(n);
        for (size_t i = 0; i < n; i++) c[i] = cplx(re[i], im[i]);
        const pocketfft::stride_t stride{static_cast<ptrdiff_t>(sizeof(cplx))};
        /* pocketfft's forward transform has the exponent's minus sign */
        pocketfft::c2c<double>({n}, stride, stride, {0}, sign < 0, c.data(), c.data(), factor);
        for (size_t i = 0; i < n; i++) {
            re[i] = c[i].real();
            im[i] = c[i].imag();
        }
    } catch (const std::exception &e) {
        fft_failed(e, n);
    }
}

void fft_real(std::span<const double> in, std::span<double> re, std::span<double> im, int sign,
              double factor)
{
    const size_t n = in.size();
    if (n == 0) return;
    try {
        std::vector<cplx> c(n / 2 + 1);
        pocketfft::r2c<double>({n}, {static_cast<ptrdiff_t>(sizeof(double))},
                               {static_cast<ptrdiff_t>(sizeof(cplx))}, size_t{0}, sign < 0, in.data(),
                               c.data(), factor);
        for (size_t i = 0; i < c.size(); i++) {
            re[i] = c[i].real();
            im[i] = c[i].imag();
        }
    } catch (const std::exception &e) {
        fft_failed(e, n);
    }
}

/* ------------------------------------------------------------------ */
/* Random numbers                                                      */

void Random::seed(int seed)
{
    words_[0] = static_cast<std::uint64_t>(static_cast<std::int64_t>(seed));
    /* MT19937-64's initialization multiplier and upper-word shift. */
    constexpr std::uint64_t INITIAL_MULTIPLIER = 6364136223846793005ULL;
    for (size_t i = 1; i < STATE_WORDS; ++i)
        words_[i] = INITIAL_MULTIPLIER * (words_[i - 1] ^ (words_[i - 1] >> 62)) + i;
    index_ = STATE_WORDS;
    have_spare_ = false;
}

std::uint64_t Random::draw()
{
    /* MT19937-64's twist and tempering masks (the standard parameters). */
    constexpr std::uint64_t LOWER_MASK = 0x7fffffffULL;
    constexpr std::uint64_t TWIST_MASK = 0xb5026f5aa96619e9ULL;
    constexpr std::uint64_t TEMPER_D = 0x5555555555555555ULL;
    constexpr std::uint64_t TEMPER_B = 0x71d67fffeda60000ULL;
    constexpr std::uint64_t TEMPER_C = 0xfff7eee000000000ULL;
    if (index_ == STATE_WORDS) {
        for (size_t i = 0; i < STATE_WORDS; ++i) {
            const std::uint64_t joined = (words_[i] & ~LOWER_MASK) | (words_[(i + 1) % STATE_WORDS] & LOWER_MASK);
            words_[i] = words_[(i + RECURRENCE_OFFSET) % STATE_WORDS] ^ (joined >> 1) ^
                        ((joined & 1) ? TWIST_MASK : 0);
        }
        index_ = 0;
    }
    std::uint64_t value = words_[index_++];
    value ^= (value >> 29) & TEMPER_D;
    value ^= (value << 17) & TEMPER_B;
    value ^= (value << 37) & TEMPER_C;
    return value ^ (value >> 43);
}

int next_seed(int seed)
{
    /* a generator of its own, seeded by seed and never touching a
       Random: a pure function, so the same run seed always picks the same
       following seed regardless of what that run itself drew */
    Random stream;
    stream.seed(seed);
    /* stir it once so consecutive seeds (0,1,2,...) do not pick visibly
       close following seeds (mt19937_64's own mixing needs one step); the
       low 31 bits keep the result a non-negative int like every other
       seed in the UI and the .ode "@ seed=" option */
    stream.draw();
    constexpr std::uint64_t SEED_MASK = 0x7fffffff; /* the UI's non-negative 31-bit seeds */
    return static_cast<int>(stream.draw() & SEED_MASK);
}

std::vector<int> seed_stream(int seed, std::size_t n)
{
    std::vector<int> seeds(n);
    for (int &value : seeds) {
        value = seed;
        seed = next_seed(seed);
    }
    return seeds;
}

double Random::uniform()
{
    /* the top 53 bits, centred in their interval: (0,1), never 0 (the
       callers take its log) nor 1 */
    return (static_cast<double>(draw() >> 11) + 0.5) * 0x1.0p-53;
}

double Random::normal(double mean, double std)
{
    if (have_spare_) {
        have_spare_ = false;
        return spare_ * std + mean;
    }
    double v1, v2, r;
    do {
        v1 = 2.0 * uniform() - 1.0;
        v2 = 2.0 * uniform() - 1.0;
        r = v1 * v1 + v2 * v2;
    } while (r >= 1.0 || r == 0.0);
    const double fac = std::sqrt(-2.0 * xpp::math::log(r) / r);
    spare_ = v1 * fac;
    have_spare_ = true;
    return v2 * fac * std + mean;
}

double Random::poisson(double xm)
{
    double em, t, y;
    if (xm < 12.0) { /* multiply uniforms until the product drops below e^-xm */
        const double g = xpp::math::exp(-xm);
        em = -1;
        t = 1.0;
        do {
            ++em;
            t *= uniform();
        } while (t > g);
    } else { /* rejection from a Lorentzian */
        const double sq = std::sqrt(2.0 * xm);
        const double alxm = xpp::math::log(xm);
        const double g = xm * alxm - xpp::math::lgamma(xm + 1.0);
        do {
            do {
                y = xpp::math::tan(std::numbers::pi * uniform());
                em = sq * y + xm;
            } while (em < 0.0);
            em = std::floor(em);
            t = 0.9 * (1.0 + y * y) * xpp::math::exp(em * alxm - xpp::math::lgamma(em + 1.0) - g);
        } while (uniform() > t);
    }
    return em;
}

std::string Random::save() const
{
    constexpr std::size_t word_chars = 21; /* a 64-bit value's at most 20 digits and the space after it */
    constexpr std::size_t tail_chars = 64; /* the index, the flag and the spare */
    std::string text(STATE_WORDS * word_chars + tail_chars, ' ');
    char *const end = text.data() + text.size();
    char *at = text.data();
    const auto put = [&at, end](std::uint64_t v) {
        at = std::to_chars(at, end, v).ptr;
        *at++ = ' ';
    };
    for (std::uint64_t word : words_) put(word);
    put(index_);
    put(have_spare_ ? 1 : 0);
    text.resize(static_cast<std::size_t>(at - text.data()));
    xpp::format_append(text, "{:.17g}", spare_);
    return text;
}

bool Random::load(const std::string &state)
{
    std::istringstream is(state);
    is.imbue(std::locale::classic());
    std::array<std::uint64_t, STATE_WORDS> loaded{};
    int index = 0;
    int spare_flag = 0;
    double spare_value = 0.0;
    bool nonzero = false;
    std::string token;
    for (std::uint64_t &word : loaded) {
        if (!(is >> token) || !xpp::parse_uint64(token, word)) return false;
        nonzero = nonzero || word != 0;
    }
    if (!(is >> token) || !xpp::parse_int(token, index) || index < 0 || index > static_cast<int>(STATE_WORDS)) return false;
    if (!(is >> token) || !xpp::parse_int(token, spare_flag) || (spare_flag != 0 && spare_flag != 1)) return false;
    if (!(is >> token) || !xpp::parse_number(token, spare_value) || !std::isfinite(spare_value) || !nonzero) return false;
    is >> std::ws;
    if (is.peek() != std::istringstream::traits_type::eof()) return false;
    words_ = loaded;
    index_ = index;
    have_spare_ = spare_flag != 0;
    spare_ = spare_value;
    return true;
}

/* ------------------------------------------------------------------ */
/* Dense LU (LINPACK's lu_factor/lu_solve, row-major)                          */

/* the BLAS-1 kernels lu_factor/lu_solve use, with their stride conventions
   (LINPACK's saxpy and sscal, and EISPACK's daxpy and dscal: one copy) */
void add_multiple(int n, double sa, const double *sx, int incx, double *sy, int incy)
{
    if (n <= 0) return;
    if (sa == 0.0) return;
    int ix = 0, iy = 0;
    if (incx < 0) ix = (1 - n) * incx;
    if (incy < 0) iy = (1 - n) * incy;
    for (int i = 0; i < n; i++, ix += incx, iy += incy) sy[iy] = sy[iy] + sa * sx[ix];
}

void scale_vector(int n, double sa, double *sx, int incx)
{
    if (n <= 0) return;
    const int nincx = n * incx;
    for (int i = 0; i < nincx; i += incx) sx[i] *= sa;
}

int largest_magnitude(const double *x, int n, int stride)
{
    if (n < 1) return -1;
    int imax = 0;
    double smax = std::fabs(x[0]);
    for (int i = 1, ix = stride; i < n; i++, ix += stride) {
        if (std::fabs(x[ix]) > smax) {
            imax = i;
            smax = std::fabs(x[ix]);
        }
    }
    return imax;
}

/* LINPACK partial pivoting, first maximum in each column, negative stored
   multipliers (autoX's gauss_eliminate instead searches the complete trailing matrix and
   accumulates a determinant and pivot log). LINPACK eliminates column by
   column, skipping a column whose pivot-row element t is zero; on this
   row-major block a column strides by lda. When the pivot row has no zero
   past the pivot, the rows below it are updated along their own contiguous
   elements instead, through xpp::subtract_scaled, which vectorizes (W503,
   W476 F1; the W488 comment claimed gcc did); a sparse pivot
   row (a model's Jacobian mostly is) keeps LINPACK's column sweep, which
   leaves its zero columns alone. Either way every element gets the same
   product added in the same step k, so the bits are LINPACK's. */
/* sgefa: dense LU with partial pivoting in place (LINPACK sgefa) */
void lu_factor(double *a, int lda, int n, int *ipvt, int *info)
{
    *info = -1;
    for (int k = 0; k < n - 1; k++) {
        double *const pivot_row = a + k * lda;
        const int l = largest_magnitude(&pivot_row[k], n - k, lda) + k;
        ipvt[k] = l;
        double *const row_l = a + l * lda;
        if (row_l[k] == 0.0) {
            *info = k;
            continue;
        }
        if (l != k) std::swap(row_l[k], pivot_row[k]);
        const double t = -1.0 / pivot_row[k];
        double *const multipliers = a + (k + 1) * lda + k;
        scale_vector(n - k - 1, t, multipliers, lda);
        if (l != k)
            for (int j = k + 1; j < n; j++) std::swap(row_l[j], pivot_row[j]);
        if (std::find(pivot_row + k + 1, pivot_row + n, 0.0) == pivot_row + n) {
            for (int i = k + 1; i < n; i++) {
                double *const row = a + i * lda;
                subtract_scaled(row + k + 1, pivot_row + k + 1, -row[k], n - k - 1);
            }
        } else {
            for (int j = k + 1; j < n; j++) add_multiple(n - k - 1, pivot_row[j], multipliers, lda, multipliers + (j - k), lda);
        }
    }
    ipvt[n - 1] = n - 1;
    if (a[(n - 1) * lda + n - 1] == 0.0) *info = n - 1;
}

/* Solve from lu_factor's partial-pivot LU in LINPACK's order. Its column
   sweeps stay: the forward pass's updates are ordered after each
   interchange, and both passes skip a whole column where b's element is
   zero, which a row-by-row back substitution measured slower (W488). */
/* sgesl: solve with sgefa's factors (LINPACK sgesl) */
void lu_solve(double *a, int lda, int n, int *ipvt, double *b)
{
    for (int k = 0; k < n - 1; k++) {
        const int l = ipvt[k];
        const double t = b[l];
        if (l != k) {
            b[l] = b[k];
            b[k] = t;
        }
        add_multiple(n - k - 1, t, a + lda * (k + 1) + k, lda, b + k + 1, 1);
    }
    for (int k = n - 1; k >= 0; k--) {
        b[k] = b[k] / a[k * lda + k];
        const double t = -b[k];
        add_multiple(k, t, a + k, lda, b, 1);
    }
}

/* lu_factor on a column-major matrix (a[j*lda+i] is M(i,j), CVODE's layout), in
   place: each element gets the same product in the same step k, so the bits
   are lu_factor's of the transposed copy, without the copy. A zero in the pivot
   row skips its column (add_multiple), as lu_factor's sparse path does and its dense
   path (no zero) makes no difference to. */
/* sgefa_columns: sgefa for a transposed (column-major) block (xpp_math.cpp) */
void lu_factor_columns(double *a, int lda, int n, int *ipvt, int *info)
{
    *info = -1;
    for (int k = 0; k < n - 1; k++) {
        double *const column_k = a + static_cast<std::size_t>(k) * lda;
        const int l = largest_magnitude(&column_k[k], n - k, 1) + k;
        ipvt[k] = l;
        if (column_k[l] == 0.0) {
            *info = k;
            continue;
        }
        if (l != k) std::swap(column_k[l], column_k[k]);
        scale_vector(n - k - 1, -1.0 / column_k[k], column_k + k + 1, 1);
        for (int j = k + 1; j < n; j++) {
            double *const column_j = a + static_cast<std::size_t>(j) * lda;
            const double t = column_j[l];
            if (l != k) {
                column_j[l] = column_j[k];
                column_j[k] = t;
            }
            add_multiple(n - k - 1, t, column_k + k + 1, 1, column_j + k + 1, 1);
        }
    }
    ipvt[n - 1] = n - 1;
    if (a[static_cast<std::size_t>(n - 1) * lda + n - 1] == 0.0) *info = n - 1;
}

/* lu_solve for lu_factor_columns' factors, in lu_solve's order */
/* sgesl_columns: sgesl for a transposed block (xpp_math.cpp) */
void lu_solve_columns(const double *a, int lda, int n, const int *ipvt, double *b)
{
    for (int k = 0; k < n - 1; k++) {
        const int l = ipvt[k];
        const double t = b[l];
        if (l != k) {
            b[l] = b[k];
            b[k] = t;
        }
        add_multiple(n - k - 1, t, a + static_cast<std::size_t>(k) * lda + k + 1, 1, b + k + 1, 1);
    }
    for (int k = n - 1; k >= 0; k--) {
        const double *const column_k = a + static_cast<std::size_t>(k) * lda;
        b[k] = b[k] / column_k[k];
        add_multiple(k, -b[k], column_k, 1, b, 1);
    }
}

/* sgefa_det_sign: sign of the determinant from the pivots (xpp_math.cpp) */
int lu_determinant_sign(const double *a, int lda, int n, const int *ipvt)
{
    /* det = the product of U's diagonal, negated once per row swap */
    int sign = 1;
    for (int k = 0; k < n; k++) {
        const double pivot = a[k * lda + k];
        if (pivot == 0.0) return 0;
        if (pivot < 0.0) sign = -sign;
        if (ipvt[k] != k) sign = -sign;
    }
    return sign;
}

void BlockLu::factor(double *a, int lda, int n, std::span<const std::vector<int>> blocks, int *info, bool transposed)
{
    std::size_t covered = 0;
    for (const auto &block : blocks) covered += block.size();
    split_ = blocks.size() > 1 && covered == static_cast<std::size_t>(n);
    pivots_.resize(static_cast<std::size_t>(n));
    transposed_ = transposed;
    if (!split_) {
        /* one block covers the matrix: factored where it lies */
        if (transposed) lu_factor_columns(a, lda, n, pivots_.data(), info);
        else lu_factor(a, lda, n, pivots_.data(), info);
        return;
    }
    blocks_ = blocks;
    std::size_t cells = 0, widest = 0;
    for (const auto &block : blocks_) {
        cells += block.size() * block.size();
        widest = std::max(widest, block.size());
    }
    lu_.resize(cells);
    rhs_.resize(widest);
    *info = -1;
    double *block_lu = lu_.data();
    int *block_pivots = pivots_.data();
    for (const auto &block : blocks_) {
        const std::size_t m = block.size();
        for (std::size_t i = 0; i < m; i++)
            for (std::size_t j = 0; j < m; j++) {
                const std::size_t row = static_cast<std::size_t>(block[i]), col = static_cast<std::size_t>(block[j]);
                block_lu[i * m + j] = transposed ? a[col * static_cast<std::size_t>(lda) + row] : a[row * static_cast<std::size_t>(lda) + col];
            }
        int local;
        lu_factor(block_lu, static_cast<int>(m), static_cast<int>(m), block_pivots, &local);
        if (local != -1) *info = std::max(*info, block[static_cast<std::size_t>(local)]);
        /* a holds the factors, as after lu_factor (a caller that scales it again, Rosenbrock's retry, reads them) */
        for (std::size_t i = 0; i < m; i++)
            for (std::size_t j = 0; j < m; j++) {
                const std::size_t row = static_cast<std::size_t>(block[i]), col = static_cast<std::size_t>(block[j]);
                (transposed ? a[col * static_cast<std::size_t>(lda) + row] : a[row * static_cast<std::size_t>(lda) + col]) = block_lu[i * m + j];
            }
        block_lu += m * m;
        block_pivots += m;
    }
}

void BlockLu::solve(double *a, int lda, double *b)
{
    if (!split_) {
        const int n = static_cast<int>(pivots_.size());
        if (transposed_) lu_solve_columns(a, lda, n, pivots_.data(), b);
        else lu_solve(a, lda, n, pivots_.data(), b);
        return;
    }
    double *block_lu = lu_.data();
    int *block_pivots = pivots_.data();
    for (const auto &block : blocks_) {
        const std::size_t m = block.size();
        for (std::size_t i = 0; i < m; i++) rhs_[i] = b[block[i]];
        lu_solve(block_lu, static_cast<int>(m), static_cast<int>(m), block_pivots, rhs_.data());
        for (std::size_t i = 0; i < m; i++) b[block[i]] = rhs_[i];
        block_lu += m * m;
        block_pivots += m;
    }
}

/* ------------------------------------------------------------------ */
/* Banded LU, no pivoting                                              */

/* Band LU without pivoting, in-place row updates; a zero diagonal returns
   -1-row. Neither dense pivot policy preserves this factorization's order. */
/* bandfac: banded LU without pivoting (xpp_math.cpp; not CVODE's pivoting gbfa) */
int band_factor(double *a, int ml, int mr, int n)
{
    const int n1 = n - 1, mt = ml + mr + 1;
    for (int row = 0; row < n; row++) {
        const int r0 = row * mt + ml;
        double al;
        if ((al = a[r0]) == 0.0) return -1 - row;
        al = 1.0 / al;
        const int m = std::min(mr, n1 - row);
        for (int j = 1; j <= m; j++) a[r0 + j] = a[r0 + j] * al;
        a[r0] = al;
        for (int i = 1; i <= ml; i++) {
            const int rowi = row + i;
            if (rowi > n1) break;
            const int ri0 = rowi * mt + ml;
            al = a[ri0 - i];
            if (al == 0.0) continue;
            for (int k = 1; k <= m; k++) a[ri0 - i + k] = a[ri0 - i + k] - (al * a[r0 + k]);
            a[ri0 - i] = -al;
        }
    }
    return 0;
}

/* Forward/back substitution for the unpivoted band factors, preserving each
   band-limited sum's direction. */
/* bandsol: solve with bandfac's factors */
void band_solve(double *a, double *b, int ml, int mr, int n)
{
    const int mt = ml + mr + 1, n1 = n - 1;
    for (int i = 0; i < n; i++) {
        const int r0 = i * mt + ml;
        for (int j = std::max(-ml, -i); j < 0; j++) b[i] += a[r0 + j] * b[i + j];
        b[i] *= a[r0];
    }
    for (int row = n1 - 1; row >= 0; row--) {
        const int m = std::min(mr, n1 - row);
        const int r0 = row * mt + ml;
        for (int k = 1; k <= m; k++) b[row] = b[row] - a[r0 + k] * b[row + k];
    }
}

/* ------------------------------------------------------------------ */
/* Eigenvalues: EISPACK's gear_hessenberg_reduce (Householder reduction to Hessenberg  */
/* form) and gear_hessenberg_qr_values (shifted QR), column-major, 1-based loops as in the   */
/* Fortran, with a fixed convergence tolerance                         */

/* sign (xpp_math) and transfer_sign (f2c's libF77): FORTRAN's SIGN(a,b) */
/* d_sign: FORTRAN SIGN(a,b): |a| with the sign of b, -0 counts as positive (f2c d_sign; one with xpp_math's sign) */
double transfer_sign(double a, double b)
{
    const double magnitude = a >= 0 ? a : -a;
    return b >= 0 ? magnitude : -magnitude;
}

namespace {

/* Gear Householder variant: fabs/sign scalar semantics, reversed inner sums,
   no eigenvector accumulation; autoX's leading-dimension overload retains
   f2c abs/SIGN semantics (notably -0 and NaN) in xpp_math_eispack.cpp. */
/* orthes: EISPACK's Householder reduction to Hessenberg form, XPPAUT's (Gear's) variant */
void gear_hessenberg_reduce(int n, int low, int igh, double *a, double *ort)
{
    const int la = igh - 1;
    const int kp1 = low + 1;
    if (la < kp1) return;
    for (int m = kp1; m <= la; m++) {
        double h = 0.0;
        ort[m - 1] = 0.0;
        double scale = 0.0;
        for (int i = m; i <= igh; i++) scale = scale + std::fabs(a[i - 1 + (m - 2) * n]);
        if (scale == 0.0) continue;
        const int mp = m + igh;
        for (int ii = m; ii <= igh; ii++) {
            const int i = mp - ii;
            ort[i - 1] = a[i - 1 + (m - 2) * n] / scale;
            h = h + ort[i - 1] * ort[i - 1];
        }
        const double g = -transfer_sign(std::sqrt(h), ort[m - 1]);
        h = h - ort[m - 1] * g;
        ort[m - 1] = ort[m - 1] - g;
        for (int j = m; j <= n; j++) {
            double f = 0.0;
            for (int ii = m; ii <= igh; ii++) {
                const int i = mp - ii;
                f = f + ort[i - 1] * a[i - 1 + (j - 1) * n];
            }
            f = f / h;
            for (int i = m; i <= igh; i++) a[i - 1 + (j - 1) * n] = a[i - 1 + (j - 1) * n] - f * ort[i - 1];
        }
        for (int i = 1; i <= igh; i++) {
            double f = 0.0;
            for (int jj = m; jj <= igh; jj++) {
                const int j = mp - jj;
                f = f + ort[j - 1] * a[i - 1 + (j - 1) * n];
            }
            f = f / h;
            for (int j = m; j <= igh; j++) a[i - 1 + (j - 1) * n] = a[i - 1 + (j - 1) * n] - f * ort[j - 1];
        }
        ort[m - 1] = scale * ort[m - 1];
        a[m - 1 + (m - 2) * n] = scale * g;
    }
}

/* EISPACK's gear_hessenberg_qr_values, labels kept from the Fortran (l60: next eigenvalue,
   l70: next iteration, l270: one root found, l280: two, l1000: no
   convergence) */
/* Gear QR variant: fixed 1e-10 relative convergence, 30 iterations per root,
   eigenvalues only. EISPACK's floating-addition convergence and shared 30*n
   budget cannot replace this without changing roots and failure status. */
/* hqr: EISPACK's shifted QR, XPPAUT's (Gear's) variant */
void gear_hessenberg_qr_values(int n, int low, int igh, double *h, double *ev, int *ierr)
{
    int i, j, k, l = 0, m = 0, en, ll, mm, na, its, mp2, enm2;
    double p = 0.0, q = 0.0, r = 0.0, s, t, w, x, y, zz, norm;
    const double machep = 1.e-10;
    bool notlas;
    *ierr = 0;
    norm = 0.0;
    k = 1;
    for (i = 1; i <= n; i++) {
        for (j = k; j <= n; j++) norm = norm + std::fabs(h[i - 1 + (j - 1) * n]);
        k = i;
        if ((i >= low) && (i <= igh)) continue;
        ev[(i - 1) * 2] = h[i - 1 + (i - 1) * n];
        ev[1 + (i - 1) * 2] = 0.0;
    }
    en = igh;
    t = 0.0;
l60:
    if (en < low) return;
    its = 0;
    na = en - 1;
    enm2 = na - 1;
l70:
    for (ll = low; ll <= en; ll++) {
        l = en + low - ll;
        if (l == low) break;
        s = std::fabs(h[l - 2 + (l - 2) * n]) + std::fabs(h[l - 1 + (l - 1) * n]);
        if (s == 0.0) s = norm;
        if (std::fabs(h[l - 1 + (l - 2) * n]) <= machep * s) break;
    }
    x = h[en - 1 + (en - 1) * n];
    if (l == en) goto l270;
    y = h[na - 1 + (na - 1) * n];
    w = h[en - 1 + (na - 1) * n] * h[na - 1 + (en - 1) * n];
    if (l == na) goto l280;
    if (its == 30) goto l1000;
    if ((its != 10) && (its != 20)) goto l130;
    t = t + x;
    for (i = low; i <= en; i++) h[i - 1 + (i - 1) * n] = h[i - 1 + (i - 1) * n] - x;
    s = std::fabs(h[en - 1 + (na - 1) * n]) + std::fabs(h[na - 1 + (enm2 - 1) * n]);
    x = 0.75 * s;
    y = x;
    w = -0.4375 * s * s;
l130:
    its++;
    for (mm = l; mm <= enm2; mm++) {
        m = enm2 + l - mm;
        zz = h[m - 1 + (m - 1) * n];
        r = x - zz;
        s = y - zz;
        p = (r * s - w) / h[m + (m - 1) * n] + h[m - 1 + m * n];
        q = h[m + m * n] - zz - r - s;
        r = h[m + 1 + m * n];
        s = std::fabs(p) + std::fabs(q) + std::fabs(r);
        p = p / s;
        q = q / s;
        r = r / s;
        if (m == l) break;
        if ((std::fabs(h[m - 1 + (m - 2) * n]) * (std::fabs(q) + std::fabs(r))) <=
            (machep * std::fabs(p) *
             (std::fabs(h[m - 2 + (m - 2) * n]) + std::fabs(zz) + std::fabs(h[m + m * n]))))
            break;
    }
    mp2 = m + 2;
    for (i = mp2; i <= en; i++) {
        h[i - 1 + (i - 3) * n] = 0.0;
        if (i == mp2) continue;
        h[i - 1 + (i - 4) * n] = 0.0;
    }
    for (k = m; k <= na; k++) {
        notlas = (k != na);
        if (k != m) {
            p = h[k - 1 + (k - 2) * n];
            q = h[k + (k - 2) * n];
            r = 0.0;
            if (notlas) r = h[k + 1 + (k - 2) * n];
            x = std::fabs(p) + std::fabs(q) + std::fabs(r);
            if (x == 0.0) continue;
            p = p / x;
            q = q / x;
            r = r / x;
        }
        s = transfer_sign(std::sqrt(p * p + q * q + r * r), p);
        if (k != m)
            h[k - 1 + (k - 2) * n] = -s * x;
        else if (l != m)
            h[k - 1 + (k - 2) * n] = -h[k - 1 + (k - 2) * n];
        p = p + s;
        x = p / s;
        y = q / s;
        zz = r / s;
        q = q / p;
        r = r / p;
        for (j = k; j <= en; j++) {
            p = h[k - 1 + (j - 1) * n] + q * h[k + (j - 1) * n];
            if (notlas) {
                p = p + r * h[k + 1 + (j - 1) * n];
                h[k + 1 + (j - 1) * n] = h[k + 1 + (j - 1) * n] - p * zz;
            }
            h[k + (j - 1) * n] = h[k + (j - 1) * n] - p * y;
            h[k - 1 + (j - 1) * n] = h[k - 1 + (j - 1) * n] - p * x;
        }
        j = std::min(en, k + 3);
        for (i = l; i <= j; i++) {
            p = x * h[i - 1 + (k - 1) * n] + y * h[i - 1 + k * n];
            if (notlas) {
                p = p + zz * h[i - 1 + (k + 1) * n];
                h[i - 1 + (k + 1) * n] = h[i - 1 + (k + 1) * n] - p * r;
            }
            h[i - 1 + k * n] = h[i - 1 + k * n] - p * q;
            h[i - 1 + (k - 1) * n] = h[i - 1 + (k - 1) * n] - p;
        }
    }
    goto l70;
l270:
    ev[(en - 1) * 2] = x + t;
    ev[1 + (en - 1) * 2] = 0.0;
    en = na;
    goto l60;
l280:
    p = (y - x) / 2.0;
    q = p * p + w;
    zz = std::sqrt(std::fabs(q));
    x = x + t;
    if (q < 0.0) goto l320;
    zz = p + transfer_sign(zz, p);
    ev[(na - 1) * 2] = x + zz;
    ev[(en - 1) * 2] = ev[(na - 1) * 2];
    if (zz != 0.0) ev[(en - 1) * 2] = x - w / zz;
    ev[1 + (na - 1) * 2] = 0.0;
    ev[1 + (en - 1) * 2] = 0.0;
    goto l330;
l320:
    ev[(na - 1) * 2] = x + p;
    ev[(en - 1) * 2] = x + p;
    ev[1 + (na - 1) * 2] = zz;
    ev[1 + (en - 1) * 2] = -zz;
l330:
    en = enm2;
    goto l60;
l1000:
    *ierr = en;
}

} // namespace

/* eigenvalues: eigenvalues of a real matrix through orthes and hqr */
void real_eigenvalues(int n, double *a, double *ev, double *work, int *ierr)
{
    gear_hessenberg_reduce(n, 1, n, a, work);
    gear_hessenberg_qr_values(n, 1, n, a, ev, ierr);
}

/* ------------------------------------------------------------------ */
/* Special functions                                                   */

double bessel_j(double n, double x)
{
    return xpp_musl_jn(static_cast<int>(n), x);
}

double bessel_y(double n, double x)
{
    return xpp_musl_yn(static_cast<int>(n), x);
}

namespace {

/* I_0 and I_1 (Numerical Recipes' polynomial fits), times exp(-|x|) when
   scaled */
double bessel_i0(double x, bool scaled)
{
    const double ax = std::fabs(x);
    double y;
    if (ax < 3.75) {
        y = x / 3.75;
        y *= y;
        const double p = 1.0 + y * (3.5156229 + y * (3.0899424 + y * (1.2067492 + y * (0.2659732 + y * (0.360768e-1 + y * 0.45813e-2)))));
        return scaled ? p * xpp::math::exp(-ax) : p;
    }
    y = 3.75 / ax;
    return (scaled ? 1.0 / std::sqrt(ax) : xpp::math::exp(ax) / std::sqrt(ax)) *
           (0.39894228 + y * (0.1328592e-1 + y * (0.225319e-2 + y * (-0.157565e-2 + y * (0.916281e-2 + y * (-0.2057706e-1 + y * (0.2635537e-1 + y * (-0.1647633e-1 + y * 0.392377e-2))))))));
}

double bessel_i1(double x, bool scaled)
{
    const double ax = std::fabs(x);
    double y, ans;
    if (ax < 3.75) {
        y = x / 3.75;
        y *= y;
        ans = (scaled ? xpp::math::exp(-ax) * ax : ax) *
              (0.5 + y * (0.87890594 + y * (0.51498869 + y * (0.15084934 + y * (0.2658733e-1 + y * (0.301532e-2 + y * 0.32411e-3))))));
    } else {
        y = 3.75 / ax;
        ans = 0.2282967e-1 + y * (-0.2895312e-1 + y * (0.1787654e-1 - y * 0.420059e-2));
        ans = 0.39894228 + y * (-0.3988024e-1 + y * (-0.362018e-2 + y * (0.163801e-2 + y * (-0.1031555e-1 + y * ans))));
        ans *= scaled ? 1. / std::sqrt(ax) : xpp::math::exp(ax) / std::sqrt(ax);
    }
    return x < 0.0 ? -ans : ans;
}

/* I_n for n >= 2 by Miller's downward recurrence, normalised by I_0 */
double bessel_i(double nn, double x, bool scaled)
{
    constexpr double acc = 40.0, bigno = 1.0e10, bigni = 1.0e-10;
    constexpr int max_order = 100000; /* Bounds the input-controlled recurrence length and its int arithmetic. */
    if (!std::isfinite(nn) || !std::isfinite(x) || nn >= max_order + 1.0 || nn < -max_order - 1.0)
        return std::numeric_limits<double>::quiet_NaN();
    const int n = static_cast<int>(nn);
    const int order = std::abs(n);
    if (order == 0) return bessel_i0(x, scaled);
    if (order == 1) return bessel_i1(x, scaled);
    if (x == 0.0) return 0.0;
    const double tox = 2.0 / std::fabs(x);
    double bip = 0.0, ans = 0.0, bi = 1.0;
    for (int j = 2 * (order + static_cast<int>(std::sqrt(acc * order))); j > 0; j--) {
        const double bim = bip + j * tox * bi;
        bip = bi;
        bi = bim;
        if (std::fabs(bi) > bigno) {
            ans *= bigni;
            bi *= bigni;
            bip *= bigni;
        }
        if (j == order) ans = bip;
    }
    ans *= bessel_i0(x, scaled) / bi;
    return x < 0.0 && (order & 1) ? -ans : ans;
}

} // namespace

double bessel_i(double n, double x)
{
    return bessel_i(n, x, false);
}

double bessel_i_scaled(double n, double x)
{
    return bessel_i(n, x, true);
}

bool all_finite(std::span<const double> values)
{
    for (double value : values) if (!std::isfinite(value)) return false;
    return true;
}

double bracketed_root(const std::function<double(double)> &f, double a, double b, double fa, double fb)
{
    // A guarded step contracts the bracket by at least 1/4; 128 suffice
    // to reach the scaled double-precision time tolerance.
    constexpr int root_iterations=128;
    constexpr double guard_fraction=0.25; // Keep a secant away from either bracket edge.
    for(int i=0;i<root_iterations;++i){
        if(fa==0)return a;
        if(fb==0)return b;
        const double mid=a+(b-a)*0.5;
        constexpr double time_roundoff=8*std::numeric_limits<double>::epsilon();
        if(mid==a||mid==b||fabs(b-a)<=time_roundoff*std::max({1.0,fabs(a),fabs(b)}))return mid;
        double c=a-fa*(b-a)/(fb-fa);
        const double u=(c-a)/(b-a);
        if(!std::isfinite(c)||u<guard_fraction||u>1-guard_fraction)c=mid;
        const double fc=f(c);
        if(fc==0)return c;
        if((fa<0)==(fc<0)){a=c;fa=fc;}else{b=c;fb=fc;}
    }
    return a+(b-a)*0.5;
}

void product_accumulate(double *__restrict c, std::ptrdiff_t ldc, const double *__restrict a, std::ptrdiff_t lda,
                        const double *__restrict b, std::ptrdiff_t ldb, std::ptrdiff_t m, std::ptrdiff_t n, std::ptrdiff_t p)
{
    /* A term whose b factor is zero adds +-0, which leaves c(i,j) as it is
       (c has no -0: +0 + -0 is +0, and a sum that starts at +0 or a nonzero
       value is never -0, x + -x being +0) unless a's factor is not finite
       (0*inf is NaN). With a finite, those terms are skipped, the others
       added in the same order, as reference BLAS's matrix_multiply skips a zero
       b(k,j): a Jacobian is mostly zero. */
    bool finite=true;
    for(std::ptrdiff_t k=0;k<p;++k)
        for(std::ptrdiff_t i=0;i<m;++i) finite&=a[i+k*lda]-a[i+k*lda]==0;
    for(std::ptrdiff_t j=0;j<n;++j)
        for(std::ptrdiff_t k=0;k<p;++k){
            const double factor=b[k+j*ldb];
            if(finite&&factor==0) continue;
            for(std::ptrdiff_t i=0;i<m;++i) c[i+j*ldc]+=a[i+k*lda]*factor;
        }
}
} // namespace xpp
