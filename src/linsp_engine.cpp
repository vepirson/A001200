// linsp_engine.cpp - exhaustive isomorph-free generation of linear spaces on n unlabeled points (OEIS A001200).
//
// Object: a family of subsets of size >= 3 ("nontrivial lines") of an n-set, pairwise meeting in <= 1 point; every
// pair not covered is a 2-point line. a(n) = number of isomorphism classes; the empty family (all lines of size 2)
// and the single line through all n points are both counted.
//
// Method: point-by-point canonical augmentation (B. D. McKay, Isomorph-free exhaustive generation, J. Algorithms 26
// (1998) 306-324). Children of S: add a new point p to every member of a set X of pairwise disjoint lines of S
// (nontrivial lines or uncovered pairs; X may be empty). Accept T = S+p iff p lies in the canonical deletion orbit
// m(T). Same-parent duplicates (only possible when Aut(S) != 1) are removed with a per-parent hash set of canonical
// codes. The canonical labelling is a self-contained individualisation-refinement search with automorphism pruning
// (no external library).
//
// Two canonical deletion rules (--rule), both isomorphism invariant, so both must give the same counts:
//   orig (default): key(v) = sum over nontrivial lines L through v of 8^(|L|-3); initial partition by key
//     DESCENDING; refine; candidate cell C1 = first cell; m(T) = the orbit of the v in C1 whose subtree code (the
//     minimal leaf code with v individualised first) is the SMALLEST. Pre-test: key(p) < max key -> reject;
//     key(p) > every other key -> accept.
//   alt: key2(v) = (d(v), c_3(v), c_4(v), ..., c_14(v)) compared lexicographically, d(v) = number of nontrivial
//     lines through v, c_s(v) = number of lines of size s through v (packed: d at bits 36.., c_s at bits
//     3*(14-s)..); initial partition by key2 ASCENDING; refine as before; C1 = first cell; m(T) = the orbit of the v
//     in C1 whose subtree code is the LARGEST. Pre-test: key2(p) > min key2 -> reject; key2(p) < every other key2
//     -> accept.
// Negative controls (NOT invariant, they must give wrong counts; used only to show the tests can fail):
//   --red noaccept (accept every child), --red nodedupe (no same-parent de-duplication), --rule rawlast (key2
//   pre-selection, then accept whenever p is in C1), --rule rawfirst (reject whenever |C1| > 1).
//
// Usage:
//   linsp_engine N [--split K --from A --to B --stride S --offset O] [--rule orig|alt|rawlast|rawfirst]
//                  [--red noaccept|nodedupe] [--progress PL] [--types]
//   N = 0..14. --split K: number the level-K nodes ("pieces") in the deterministic generation order and expand only
//   the pieces with A <= index < B and index = O mod S (one PIECE line each); every piece is generated exactly once.
// Output lines (stdout): LEVEL k count | PIECE idx total conn disc n3 sts reg secs | NLHIST m count (m = number of
//   nontrivial lines) | TYPE s^c ... count (line-size multisets, with --types) | STAT key value | TOTAL ...
//   With a non-default rule one extra line "STAT rule R" (R = 1 alt, 2 rawlast, 3 rawfirst) is printed.
//   Progress lines (--progress PL: one line per 1% of the level-PL nodes, PL <= 12) go to stderr.
//
// Build: g++ -O2 -march=x86-64-v2 -std=c++17 -Wall -o bin/linsp_engine src/linsp_engine.cpp
// Verification: the output is trusted only after the known-term gate (a(0..12) and refined counts) passes, and a
// count is never trusted from one rule alone.


#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;

typedef uint16_t mask_t;
static const int MAXN = 14;
static const int MAXL = 40;     // nontrivial lines: <= C(14,2)/3 = 30
static const int MAXALL = 100;  // nontrivial + pairs: <= C(14,2) = 91

static int N_TARGET = 0;
static int SPLIT_K = -1;
static long long PIECE_FROM = 0, PIECE_TO = -1, PIECE_STRIDE = 1, PIECE_OFFSET = 0;
static int RED_NOACCEPT = 0, RED_NODEDUPE = 0;
static int PROGRESS_LEVEL = -1;
static int WANT_TYPES = 0;
static int RULE = 0;  // 0 orig, 1 alt, 2 rawlast, 3 rawfirst (negative controls)

// contribution of a line of size s (s = 2: a 2-point line, contributes 0) to a point's key
static inline uint64_t lineKey(int s) {
    if (s < 3) return 0;
    if (RULE == 0) return 1ULL << (3 * (s - 3));
    return (1ULL << 36) + (1ULL << (3 * (14 - s)));
}

static const long long PUBLISHED[13] = {1, 1, 1, 2, 3, 5, 10, 24, 69, 384, 5250, 232929, 28872973};

struct Space {
    int n;
    int nl;
    mask_t L[MAXL];
};

static inline uint64_t mix64(uint64_t x) {
    x ^= x >> 33;
    x *= 0xff51afd7ed558ccdULL;
    x ^= x >> 33;
    x *= 0xc4ceb9fe1a85ec53ULL;
    x ^= x >> 33;
    return x;
}

// ---------------------------------------------------------------------------------------------------------------
// Canonical labelling / acceptance test
// ---------------------------------------------------------------------------------------------------------------
struct Canon {
    int n, nl;
    mask_t L[MAXL];
    int lsz[MAXL];
    mask_t cov[MAXN];   // partners of v on nontrivial lines
    int pl[MAXN][8];    // nontrivial lines through v (<= (n-1)/2 <= 6)
    int pdeg[MAXN];
    mask_t all;

    uint16_t best[MAXL];
    int bestPos[MAXN];
    bool haveBest;
    vector<array<int8_t, MAXN>> autos;
    int prefix[MAXN];
    int plen;
    long long leaves;

    void setup(const Space& T) {
        n = T.n;
        nl = T.nl;
        all = (mask_t)((1u << n) - 1);
        for (int v = 0; v < n; v++) { cov[v] = 0; pdeg[v] = 0; }
        for (int i = 0; i < nl; i++) {
            L[i] = T.L[i];
            lsz[i] = __builtin_popcount(L[i]);
            mask_t m = L[i];
            while (m) {
                int v = __builtin_ctz(m);
                m &= m - 1;
                cov[v] |= L[i];
                pl[v][pdeg[v]++] = i;
            }
        }
        for (int v = 0; v < n; v++) cov[v] &= (mask_t)~(1u << v);
        haveBest = false;
        autos.clear();
        plen = 0;
        leaves = 0;
    }

    // refine colours in place; returns number of cells
    int refine(int* col, int k) const {
        uint64_t lh[MAXL];
        uint64_t ph[MAXN];
        int idx[MAXN];
        int nc[MAXN];
        while (k < n) {
            for (int i = 0; i < nl; i++) {
                uint64_t s = 0;
                mask_t m = L[i];
                while (m) {
                    int u = __builtin_ctz(m);
                    m &= m - 1;
                    s += mix64((uint64_t)col[u] * 0x9E3779B97F4A7C15ULL + 0x1234567ULL);
                }
                lh[i] = mix64(s ^ ((uint64_t)lsz[i] << 56));
            }
            for (int v = 0; v < n; v++) {
                uint64_t s = 0;
                for (int t = 0; t < pdeg[v]; t++) s += mix64(lh[pl[v][t]] + 0x5bd1e995ULL);
                mask_t m = (mask_t)(all & ~cov[v] & ~(1u << v));
                while (m) {
                    int w = __builtin_ctz(m);
                    m &= m - 1;
                    s += mix64((uint64_t)col[w] * 0xC2B2AE3D27D4EB4FULL + 0xabcdef12345ULL);
                }
                ph[v] = mix64(s);
                idx[v] = v;
            }
            // insertion sort by (col, ph)
            for (int a = 1; a < n; a++) {
                int x = idx[a];
                int b = a - 1;
                while (b >= 0 && (col[idx[b]] > col[x] || (col[idx[b]] == col[x] && ph[idx[b]] > ph[x]))) {
                    idx[b + 1] = idx[b];
                    b--;
                }
                idx[b + 1] = x;
            }
            int c = 0;
            nc[idx[0]] = 0;
            for (int a = 1; a < n; a++) {
                int x = idx[a], y = idx[a - 1];
                if (col[x] != col[y] || ph[x] != ph[y]) c++;
                nc[x] = c;
            }
            int newk = c + 1;
            if (newk == k) return k;
            for (int v = 0; v < n; v++) col[v] = nc[v];
            k = newk;
        }
        return k;
    }

    void leafCode(const int* col, uint16_t* code) const {
        for (int i = 0; i < nl; i++) {
            uint16_t m = 0;
            mask_t x = L[i];
            while (x) {
                int u = __builtin_ctz(x);
                x &= x - 1;
                m |= (uint16_t)(1u << col[u]);
            }
            code[i] = m;
        }
        sort(code, code + nl);
    }

    static int cmpCode(const uint16_t* a, const uint16_t* b, int nl) {
        for (int i = 0; i < nl; i++) {
            if (a[i] != b[i]) return a[i] < b[i] ? -1 : 1;
        }
        return 0;
    }

    void recordAuto(const int* col) {
        // sigma(v) = w with col[w] = bestPos[v]
        int inv[MAXN];
        for (int w = 0; w < n; w++) inv[col[w]] = w;
        array<int8_t, MAXN> s;
        for (int v = 0; v < n; v++) s[v] = (int8_t)inv[bestPos[v]];
        for (int v = n; v < MAXN; v++) s[v] = (int8_t)v;
        autos.push_back(s);
    }

    // union-find orbits of the group generated by autos fixing prefix[0..plen-1]
    void orbits(int* par) const {
        for (int v = 0; v < n; v++) par[v] = v;
        for (const auto& s : autos) {
            bool fix = true;
            for (int t = 0; t < plen; t++)
                if (s[prefix[t]] != prefix[t]) { fix = false; break; }
            if (!fix) continue;
            for (int v = 0; v < n; v++) {
                int a = v, b = s[v];
                while (par[a] != a) a = par[a];
                while (par[b] != b) b = par[b];
                if (a != b) { if (a < b) par[b] = a; else par[a] = b; }
            }
        }
    }
    static int findr(int* par, int a) {
        while (par[a] != a) a = par[a];
        return a;
    }

    static void individualize(const int* col, int v, int* out, int n) {
        int cv = col[v];
        for (int u = 0; u < n; u++) {
            if (u == v) out[u] = cv;
            else if (col[u] >= cv) out[u] = col[u] + 1;
            else out[u] = col[u];
        }
    }

    // mode 0: full search (update best, record autos). mode 1: compare search against fixed best:
    // returns -1 if a leaf < best found, +1 if a leaf == best found (auto recorded), 0 otherwise.
    // mode 2 (rule alt): as mode 1, but a leaf < best returns 2 (this subtree's code is smaller: it loses to best).
    int dfs(int* col, int k, int mode) {
        k = refine(col, k);
        if (k == n) {
            leaves++;
            uint16_t code[MAXL];
            leafCode(col, code);
            if (!haveBest) {
                memcpy(best, code, sizeof(uint16_t) * nl);
                for (int v = 0; v < n; v++) bestPos[v] = col[v];
                haveBest = true;
                return 0;
            }
            int c = cmpCode(code, best, nl);
            if (c == 0) {
                recordAuto(col);
                return mode >= 1 ? 1 : 0;
            }
            if (c < 0) {
                if (mode == 1) return -1;
                if (mode == 2) return 2;
                memcpy(best, code, sizeof(uint16_t) * nl);
                for (int v = 0; v < n; v++) bestPos[v] = col[v];
            }
            return 0;
        }
        // first non-singleton cell
        int cnt[MAXN] = {0};
        for (int v = 0; v < n; v++) cnt[col[v]]++;
        int tc = 0;
        while (cnt[tc] < 2) tc++;
        int cell[MAXN], cs = 0;
        for (int v = 0; v < n; v++)
            if (col[v] == tc) cell[cs++] = v;
        int explored[MAXN], ne = 0;
        int par[MAXN];
        size_t nautos = (size_t)-1;
        for (int a = 0; a < cs; a++) {
            int w = cell[a];
            if (ne > 0) {
                if (autos.size() != nautos) { orbits(par); nautos = autos.size(); }
                int rw = findr(par, w);
                bool skip = false;
                for (int e = 0; e < ne; e++)
                    if (findr(par, explored[e]) == rw) { skip = true; break; }
                if (skip) continue;
            }
            int c2[MAXN];
            individualize(col, w, c2, n);
            prefix[plen++] = w;
            int r = dfs(c2, k + 1, mode);
            plen--;
            if (mode >= 1 && r != 0) return r;
            explored[ne++] = w;
        }
        return 0;
    }

    // Acceptance test for new point p given initial keys. needCode: compute canonical code + aut flag.
    // returns 1 accept, 0 reject. hasAut set when accepted and needCode (or when the search ran).
    int accept(int p, const uint64_t* key, bool needCode, bool& hasAut) {
        int col[MAXN];
        // initial colours: rank of key, descending
        int idx[MAXN] = {0};
        for (int v = 0; v < n; v++) idx[v] = v;
        for (int a = 1; a < n; a++) {
            int x = idx[a];
            int b = a - 1;
            if (RULE == 0) {
                while (b >= 0 && key[idx[b]] < key[x]) { idx[b + 1] = idx[b]; b--; }
            } else {  // rule alt (and its negative controls): key ascending
                while (b >= 0 && key[idx[b]] > key[x]) { idx[b + 1] = idx[b]; b--; }
            }
            idx[b + 1] = x;
        }
        int c = 0;
        col[idx[0]] = 0;
        for (int a = 1; a < n; a++) {
            if (key[idx[a]] != key[idx[a - 1]]) c++;
            col[idx[a]] = c;
        }
        int k = refine(col, c + 1);
        if (col[p] != 0 && !RED_NOACCEPT) return 0;
        int cs = 0;
        for (int v = 0; v < n; v++)
            if (col[v] == 0) cs++;
        if (cs == 1 || RED_NOACCEPT) {
            hasAut = false;
            if (!needCode) return 1;
            dfs(col, k, 0);
            hasAut = !autos.empty();
            return 1;
        }
        if (RULE == 2) {  // negative control rawlast: p (the largest raw label) is always chosen; full canonical search
            dfs(col, k, 0);
            hasAut = !autos.empty();
            return 1;
        }
        if (RULE == 3) return 0;  // negative control rawfirst: p is never the smallest raw label of C1 when |C1| > 1
        // phase P
        int c2[MAXN];
        individualize(col, p, c2, n);
        prefix[0] = p;
        plen = 1;
        dfs(c2, k + 1, 0);
        plen = 0;
        int explored[MAXN], ne = 0;
        explored[ne++] = p;
        int par[MAXN];
        for (int v = 0; v < n; v++) {
            if (v == p || col[v] != 0) continue;
            orbits(par);
            int rv = findr(par, v);
            bool skip = false;
            for (int e = 0; e < ne; e++)
                if (findr(par, explored[e]) == rv) { skip = true; break; }
            if (skip) continue;
            individualize(col, v, c2, n);
            prefix[0] = v;
            plen = 1;
            if (RULE == 0) {
                int r = dfs(c2, k + 1, 1);
                plen = 0;
                if (r < 0) return 0;
            } else {
                // rule alt: r = 2: c(v) < c(p) (v loses, continue); r = 1: c(v) = c(p) (v ~ p, auto recorded);
                // r = 0: subtree exhausted, every leaf > c(p), so c(v) > c(p): p is not in the max orbit, reject.
                int r = dfs(c2, k + 1, 2);
                plen = 0;
                if (r == 0) return 0;
            }
            explored[ne++] = v;
        }
        hasAut = !autos.empty();
        return 1;
    }
};

// ---------------------------------------------------------------------------------------------------------------
// Statistics
// ---------------------------------------------------------------------------------------------------------------
struct Stats {
    long long total = 0, conn = 0, n3 = 0, sts = 0, reg = 0;
    long long nlhist[MAXL + 1] = {0};
    unordered_map<uint64_t, long long> types;
    void add(const Stats& o) {
        total += o.total; conn += o.conn; n3 += o.n3; sts += o.sts; reg += o.reg;
        for (int i = 0; i <= MAXL; i++) nlhist[i] += o.nlhist[i];
        for (auto& kv : o.types) types[kv.first] += kv.second;
    }
};

static void leafStats(const Space& T, Stats& st) {
    int n = T.n;
    st.total++;
    st.nlhist[T.nl]++;
    // connectivity of the graph "pairs on a nontrivial line"
    bool connected;
    if (n <= 1) connected = true;
    else {
        mask_t comp = 1, prev = 0;
        while (comp != prev) {
            prev = comp;
            for (int i = 0; i < T.nl; i++)
                if (T.L[i] & comp) comp |= T.L[i];
        }
        connected = (comp == (mask_t)((1u << n) - 1));
    }
    if (connected) st.conn++;
    // degrees
    int ntl[MAXN] = {0};
    int cover[MAXN] = {0};
    bool all3 = true;
    uint64_t type = 0;
    for (int i = 0; i < T.nl; i++) {
        int s = __builtin_popcount(T.L[i]);
        if (s != 3) all3 = false;
        if (WANT_TYPES) type += 1ULL << (5 * (s - 3));
        mask_t m = T.L[i];
        while (m) {
            int v = __builtin_ctz(m);
            m &= m - 1;
            ntl[v]++;
            cover[v] += s - 1;
        }
    }
    bool n3 = all3 && T.nl > 0;
    bool reg = true;
    int r0 = -1;
    for (int v = 0; v < n; v++) {
        if (ntl[v] != 3) n3 = false;
        int r = ntl[v] + (n - 1 - cover[v]);
        if (r0 < 0) r0 = r;
        else if (r != r0) reg = false;
    }
    if (n3) st.n3++;
    if (all3 && T.nl > 0 && T.nl * 6 == n * (n - 1)) st.sts++;
    if (reg) st.reg++;
    if (WANT_TYPES) st.types[type]++;
}

// ---------------------------------------------------------------------------------------------------------------
// Generation
// ---------------------------------------------------------------------------------------------------------------
static long long levelCount[MAXN + 2];
static long long pieceCounter = 0;
static long long candidates = 0, fastReject = 0, fastAccept = 0, searched = 0, dupDropped = 0;
static long long progressCount = 0;
static chrono::steady_clock::time_point t0;
static Stats* curStats;

static void gen(const Space& S, bool sym);

struct Augmenter {
    const Space* S;
    bool sym;
    int n0;
    int nall;
    mask_t al[MAXALL];
    int isPair[MAXALL];
    int lineIdx[MAXALL];
    uint64_t addP[MAXALL], deltaQ[MAXALL];
    uint64_t key[MAXN + 1];
    int chosen[MAXALL];
    int nch;
    unordered_set<string> seen;
    Canon cn;

    void run() {
        n0 = S->n;
        nall = 0;
        mask_t cov[MAXN] = {0};
        for (int v = 0; v < n0; v++) key[v] = 0;
        for (int i = 0; i < S->nl; i++) {
            int s = __builtin_popcount(S->L[i]);
            al[nall] = S->L[i];
            isPair[nall] = 0;
            lineIdx[nall] = i;
            if (RULE == 0) {
                addP[nall] = 1ULL << (3 * (s - 2));
                deltaQ[nall] = (1ULL << (3 * (s - 2))) - (1ULL << (3 * (s - 3)));
            } else {  // unsigned wrap-around: deltaQ may be "negative"; key values stay exact mod 2^64
                addP[nall] = lineKey(s + 1);
                deltaQ[nall] = lineKey(s + 1) - lineKey(s);
            }
            nall++;
            mask_t m = S->L[i];
            while (m) {
                int v = __builtin_ctz(m);
                m &= m - 1;
                cov[v] |= S->L[i];
                if (RULE == 0) key[v] += 1ULL << (3 * (s - 3));
                else key[v] += lineKey(s);
            }
        }
        for (int a = 0; a < n0; a++)
            for (int b = a + 1; b < n0; b++)
                if (!((cov[a] >> b) & 1)) {
                    al[nall] = (mask_t)((1u << a) | (1u << b));
                    isPair[nall] = 1;
                    lineIdx[nall] = -1;
                    addP[nall] = (RULE == 0) ? 1 : lineKey(3);
                    deltaQ[nall] = (RULE == 0) ? 1 : lineKey(3);
                    nall++;
                }
        nch = 0;
        rec(0, 0, 0);
    }

    void evaluate(uint64_t keyP) {
        candidates++;
        bool unique = false;
        if (RULE == 0) {
            uint64_t mx = 0;
            for (int q = 0; q < n0; q++)
                if (key[q] > mx) mx = key[q];
            if (!RED_NOACCEPT) {
                if (keyP < mx) { fastReject++; return; }
                unique = (keyP > mx) || n0 == 0;
            }
        } else {  // rule alt (and negative controls): the smallest key wins
            uint64_t mn = ~0ULL;
            for (int q = 0; q < n0; q++)
                if (key[q] < mn) mn = key[q];
            if (!RED_NOACCEPT) {
                if (keyP > mn) { fastReject++; return; }
                unique = (keyP < mn) || n0 == 0;
            }
        }
        bool leafLevel = (n0 + 1 == N_TARGET);
        bool needCode = !leafLevel || (sym && !RED_NODEDUPE);
        // build T
        Space T;
        T.n = n0 + 1;
        T.nl = 0;
        mask_t pb = (mask_t)(1u << n0);
        int inX[MAXL];
        for (int i = 0; i < S->nl; i++) inX[i] = 0;
        for (int c = 0; c < nch; c++)
            if (!isPair[chosen[c]]) inX[lineIdx[chosen[c]]] = 1;
        for (int i = 0; i < S->nl; i++) T.L[T.nl++] = S->L[i] | (inX[i] ? pb : 0);
        for (int c = 0; c < nch; c++)
            if (isPair[chosen[c]]) T.L[T.nl++] = al[chosen[c]] | pb;
        bool hasAut = false;
        if (unique && !needCode) {
            fastAccept++;
        } else {
            key[n0] = keyP;
            cn.setup(T);
            searched++;
            if (!cn.accept(n0, key, needCode, hasAut)) return;
        }
        if (sym && !RED_NODEDUPE) {
            string s((const char*)cn.best, sizeof(uint16_t) * T.nl);
            if (!seen.insert(s).second) { dupDropped++; return; }
        }
        child(T, hasAut);
    }

    void child(const Space& T, bool hasAut) {
        int lev = T.n;
        levelCount[lev]++;
        if (lev == PROGRESS_LEVEL) {
            progressCount++;
            long long denom = (lev <= 12) ? PUBLISHED[lev] : 0;
            long long step = denom >= 100 ? denom / 100 : 1;
            if (denom > 0 && progressCount % step == 0) {
                double el = chrono::duration<double>(chrono::steady_clock::now() - t0).count();
                double frac = (double)progressCount / denom;
                fprintf(stderr, "PROGRESS level %d nodes %lld/%lld (%.1f%%) leaves-so-far %lld cand %lld fastrej %.1f%% "
                        "elapsed %.1fs eta %.1fs\n", lev, progressCount, denom, 100 * frac, levelCount[N_TARGET],
                        candidates, candidates ? 100.0 * fastReject / candidates : 0.0, el,
                        frac > 0 ? el * (1 - frac) / frac : 0.0);
                fflush(stderr);
            }
        }
        if (lev == N_TARGET) {
            leafStats(T, *curStats);
            return;
        }
        if (lev == SPLIT_K) {
            long long idx = pieceCounter++;
            if (idx < PIECE_FROM || (PIECE_TO >= 0 && idx >= PIECE_TO) || idx % PIECE_STRIDE != PIECE_OFFSET) return;
            Stats ps;
            Stats* saved = curStats;
            curStats = &ps;
            auto ts = chrono::steady_clock::now();
            gen(T, hasAut);
            double secs = chrono::duration<double>(chrono::steady_clock::now() - ts).count();
            curStats = saved;
            printf("PIECE %lld %lld %lld %lld %lld %lld %lld %.3f\n", idx, ps.total, ps.conn, ps.total - ps.conn, ps.n3,
                   ps.sts, ps.reg, secs);
            fflush(stdout);
            curStats->add(ps);
            return;
        }
        gen(T, hasAut);
    }

    void rec(int j0, mask_t used, uint64_t keyP) {
        evaluate(keyP);
        for (int j = j0; j < nall; j++) {
            if (al[j] & used) continue;
            mask_t m = al[j];
            while (m) {
                int v = __builtin_ctz(m);
                m &= m - 1;
                key[v] += deltaQ[j];
            }
            chosen[nch++] = j;
            rec(j + 1, used | al[j], keyP + addP[j]);
            nch--;
            m = al[j];
            while (m) {
                int v = __builtin_ctz(m);
                m &= m - 1;
                key[v] -= deltaQ[j];
            }
        }
    }
};

static void gen(const Space& S, bool sym) {
    Augmenter* A = new Augmenter();
    A->S = &S;
    A->sym = sym;
    A->run();
    delete A;
}

int main(int argc, char** argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: linsp_engine N [--split K --from A --to B --stride S --offset O] [--rule orig|alt] "
                        "[--red noaccept|nodedupe] [--progress PL] [--types]\n");
        return 2;
    }
    N_TARGET = atoi(argv[1]);
    for (int i = 2; i < argc; i++) {
        string a = argv[i];
        if (a == "--split") SPLIT_K = atoi(argv[++i]);
        else if (a == "--from") PIECE_FROM = atoll(argv[++i]);
        else if (a == "--to") PIECE_TO = atoll(argv[++i]);
        else if (a == "--stride") PIECE_STRIDE = atoll(argv[++i]);
        else if (a == "--offset") PIECE_OFFSET = atoll(argv[++i]);
        else if (a == "--progress") PROGRESS_LEVEL = atoi(argv[++i]);
        else if (a == "--types") WANT_TYPES = 1;
        else if (a == "--rule") {
            string r = argv[++i];
            if (r == "orig") RULE = 0;
            else if (r == "alt") RULE = 1;
            else if (r == "rawlast") RULE = 2;
            else if (r == "rawfirst") RULE = 3;
            else { fprintf(stderr, "unknown rule %s\n", r.c_str()); return 2; }
        }
        else if (a == "--red") {
            string r = argv[++i];
            if (r == "noaccept") RED_NOACCEPT = 1;
            else if (r == "nodedupe") RED_NODEDUPE = 1;
            else { fprintf(stderr, "unknown negative control %s\n", r.c_str()); return 2; }
        } else { fprintf(stderr, "unknown option %s\n", a.c_str()); return 2; }
    }
    if (N_TARGET < 0 || N_TARGET > 14) { fprintf(stderr, "N must be 0..14 (key packing and type packing)\n"); return 2; }
    if (SPLIT_K >= N_TARGET) SPLIT_K = -1;
    t0 = chrono::steady_clock::now();
    Stats total;
    curStats = &total;
    Space S0;
    S0.n = 0;
    S0.nl = 0;
    levelCount[0] = 1;
    if (N_TARGET == 0) {
        leafStats(S0, total);
    } else {
        gen(S0, true);
    }
    double el = chrono::duration<double>(chrono::steady_clock::now() - t0).count();
    for (int k = 0; k <= N_TARGET; k++) printf("LEVEL %d %lld\n", k, levelCount[k]);
    for (int m = 0; m <= MAXL; m++)
        if (total.nlhist[m]) printf("NLHIST %d %lld\n", m, total.nlhist[m]);
    if (WANT_TYPES) {
        vector<pair<uint64_t, long long>> tv(total.types.begin(), total.types.end());
        sort(tv.begin(), tv.end());
        for (auto& kv : tv) {
            printf("TYPE");
            for (int s = 3; s <= N_TARGET; s++) {
                int c = (int)((kv.first >> (5 * (s - 3))) & 31);
                if (c) printf(" %d^%d", s, c);
            }
            printf(" %lld\n", kv.second);
        }
        printf("STAT types %zu\n", tv.size());
    }
    printf("STAT candidates %lld\nSTAT fastreject %lld\nSTAT fastaccept %lld\nSTAT searched %lld\nSTAT dupdropped %lld\n",
           candidates, fastReject, fastAccept, searched, dupDropped);
    printf("STAT pieces_seen %lld\n", pieceCounter);
    if (RULE != 0) printf("STAT rule %d\n", RULE);
    printf("TOTAL n %d count %lld connected %lld disconnected %lld n3config %lld sts %lld regular %lld seconds %.3f\n",
           N_TARGET, total.total, total.conn, total.total - total.conn, total.n3, total.sts, total.reg, el);
    return 0;
}
