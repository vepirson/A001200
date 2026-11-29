"""Optional cross-check with an independent generator: nauty's genbg (B. D. McKay and A. Piperno).

A linear space with m nontrivial lines on n points is a bipartite graph with n point vertices (any degree) and m
line vertices (degree >= 3) in which two line vertices have at most one common neighbour, up to isomorphisms that
preserve the two classes. So, for m >= 1,

    genbg -u -d0:3 -Z1 n m

counts the linear spaces on n points with exactly m nontrivial lines (m = 0, the empty family, is added by hand).
Each point lies on at most floor((n-1)/2) nontrivial lines and each such line has >= 3 points, so
m <= n*floor((n-1)/2)/3 (this also keeps n + m <= 32, genbg's size limit, for n <= 12). The per-m counts are
compared with the engine's histogram and the totals with A001200.

Cost: n <= 11 takes seconds to minutes; n = 12 took about 3.3 thread-hours.
Usage:  python3 scripts/genbg_crosscheck.py [--nmin 3] [--nmax 11] [--workers 4] [--genbg PATH]
Exit status 0 and a final line "PASS" when everything matches.
"""
import argparse
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import A001200, run_engine  # noqa: E402

PAT = re.compile(r">Z\s+(\d+)\s+graphs generated in\s+([\d.]+)\s+sec")


def genbg_count(genbg: str, n: int, m: int) -> tuple[int, int, float]:
    t = time.time()
    proc = subprocess.run([genbg, "-u", "-d0:3", "-Z1", str(n), str(m)], capture_output=True, text=True)
    mt = PAT.search(proc.stderr)
    if proc.returncode != 0 or not mt:
        raise RuntimeError(f"genbg n={n} m={m} failed: exit {proc.returncode} {proc.stderr[-300:]}")
    return m, int(mt.group(1)), time.time() - t


def main() -> None:
    ap = argparse.ArgumentParser(description="Cross-check the engine's histogram with nauty's genbg.")
    ap.add_argument("--nmin", type=int, default=3)
    ap.add_argument("--nmax", type=int, default=11)
    ap.add_argument("--workers", type=int, default=4, help="genbg processes at once")
    ap.add_argument("--genbg", default=None, help="genbg binary (default: genbg or nauty-genbg on PATH)")
    a = ap.parse_args()
    genbg = a.genbg or shutil.which("genbg") or shutil.which("nauty-genbg")
    if not genbg:
        sys.exit("genbg not found: install nauty (e.g. the Debian/Ubuntu package 'nauty') or pass --genbg PATH")
    if not 1 <= a.nmin <= a.nmax <= 12:
        ap.error("need 1 <= nmin <= nmax <= 12")
    fails = []
    for n in range(a.nmin, a.nmax + 1):
        t0 = time.time()
        mmax = n * ((n - 1) // 2) // 3
        per_m = {0: 1}
        with ThreadPoolExecutor(max_workers=a.workers) as ex:
            futs = [ex.submit(genbg_count, genbg, n, m) for m in range(mmax, 0, -1)]  # slow (large m) first
            for k, f in enumerate(futs, 1):
                m, c, secs = f.result()
                per_m[m] = c
                print(f"n={n} m={m} genbg {c} ({secs:.1f}s) [{k}/{mmax} values of m, elapsed "
                      f"{time.time() - t0:.0f}s]", flush=True)
        ra = run_engine([n])
        eng = ra["nlhist"]
        total_g, total_e = sum(per_m.values()), ra["total"]["count"]
        print(f"n={n}: genbg total {total_g}, engine total {total_e}, A001200 {A001200[n]}", flush=True)
        for m in sorted(set(per_m) | set(eng)):
            if per_m.get(m, 0) != eng.get(m, 0):
                fails.append(f"n={n} m={m}: genbg {per_m.get(m, 0)} != engine {eng.get(m, 0)}")
        if not total_g == total_e == A001200[n]:
            fails.append(f"n={n}: totals genbg {total_g}, engine {total_e}, A001200 {A001200[n]}")
    for f in fails:
        print("FAIL", f)
    print("PASS" if not fails else f"FAIL ({len(fails)} mismatches)")
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
