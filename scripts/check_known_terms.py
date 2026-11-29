"""Known-term check: run the engine (unsplit) for n = 0..NMAX (default 12) and compare with published data.

  - total = A001200(n), and the per-level node counts of the NMAX run = A001200(0..NMAX);
  - connected = A001548(n); (n_3) configurations = A001403(n); distinct line-size multisets = A400149(n) for
    n >= 1; one Steiner triple system for n = 7 and n = 9;
  - the histogram by number of nontrivial lines sums to the total;
  - the Euler transform of the computed connected counts reproduces the computed totals.
It also prints the number of disconnected spaces on 13 points predicted from A001548(0..12).

Usage:  python3 scripts/check_known_terms.py [--nmax 12] [--rule orig|alt] [--mem-kb KB]
Exit status 0 and a final line "PASS" when everything matches. n = 12 takes a few minutes on one thread.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (A001200, A001403, A001548, A400149, disconnected_prediction_13, euler_transform,  # noqa: E402
                    rule_args, run_engine)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--nmax", type=int, default=12, help="largest n to check (at most 12)")
    ap.add_argument("--rule", default="orig", choices=["orig", "alt"], help="canonical-deletion rule")
    ap.add_argument("--mem-kb", type=int, default=0, help="optional ulimit -v cap per engine process (kB)")
    a = ap.parse_args()
    if not 0 <= a.nmax <= 12:
        ap.error("--nmax must be 0..12 (published range)")
    print(f"rule {a.rule}, n = 0..{a.nmax}", flush=True)
    fails = []
    totals, conns = [], []
    last = None
    for n in range(a.nmax + 1):
        t0 = time.time()
        r = run_engine([n, "--types"] + (["--progress", "10"] if n >= 12 else []) + rule_args(a.rule), a.mem_kb)
        t = r["total"]
        if r["returncode"] != 0 or t is None:
            fails.append(f"n={n}: engine exit {r['returncode']}")
            print(f"n={n} engine failed: {r['stderr_tail']}", flush=True)
            totals.append(None)
            conns.append(None)
            continue
        types = r["stat"].get("types")
        print(f"n={n:2d} count {t['count']} (published {A001200[n]}) connected {t['connected']} ({A001548[n]}) "
              f"n3 {t['n3config']} ({A001403[n]}) types {types} ({A400149[n] if n else '-'}) sts {t['sts']} "
              f"regular {t['regular']} [{time.time() - t0:.1f}s]", flush=True)
        if t["count"] != A001200[n]:
            fails.append(f"n={n}: count {t['count']} != {A001200[n]}")
        if n >= 1 and t["connected"] != A001548[n]:
            fails.append(f"n={n}: connected {t['connected']} != {A001548[n]}")
        if t["n3config"] != A001403[n]:
            fails.append(f"n={n}: (n_3) configurations {t['n3config']} != {A001403[n]}")
        if n >= 1 and types != A400149[n]:
            fails.append(f"n={n}: line-size types {types} != {A400149[n]}")
        if n in (7, 9) and t["sts"] != 1:
            fails.append(f"n={n}: Steiner triple systems {t['sts']} != 1")
        if sum(r["nlhist"].values()) != t["count"]:
            fails.append(f"n={n}: histogram sum != count")
        totals.append(t["count"])
        conns.append(t["connected"])
        last = r
    if last is not None:
        lv = [last["levels"].get(k) for k in range(a.nmax + 1)]
        print(f"per-level node counts of the n={a.nmax} run: {lv}")
        if lv != A001200[: a.nmax + 1]:
            fails.append("per-level node counts differ from A001200")
        print(f"n={a.nmax} histogram (nontrivial lines: count): {sorted(last['nlhist'].items())}")
    if None not in conns:
        et = euler_transform([1] + conns[1:])
        if et != totals:
            fails.append("Euler transform of the connected counts != the totals")
        print(f"Euler transform of the computed connected counts = computed totals: {et == totals}")
    print(f"prediction: disconnected linear spaces on 13 points = {disconnected_prediction_13()} "
          f"(Euler transform of A001548(0..12) with c(13) = 0)")
    for f in fails:
        print("FAIL", f)
    print("PASS" if not fails else f"FAIL ({len(fails)} mismatches)", flush=True)
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
