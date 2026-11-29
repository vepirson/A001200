"""Renderer for a scripts/run.py state directory. A separate process: it only reads the runner's machine state and
can be run at any time (also while the runner works, or with --watch). It prints the progress (chunks and pieces
done, partial counts, measured ETA, heartbeat age) and, once the journal is complete, the release checks:

  1. complete: every chunk id 0..C-1 is journaled, and no chunk id is journaled twice;
  2. piece coverage: the journaled piece ranges are exactly the runner's split of 0..P-1;
  3. raw files: every chunk's raw engine output exists and its hash matches the journal;
  4. raw re-parse: in every raw file, the TOTAL count, the histogram and the sum of the PIECE lines agree with
     the journal record, and the histogram sums to the count;
  5. reference values: for n <= 12 the total and the refined counts equal the published A001200, A001548, A001403;
     for n = 13 the disconnected count equals the Euler-transform prediction from A001548, the (13_3)
     configurations equal A001403(13) = 2036, the Steiner triple systems equal 2, and the histogram entries
     m = 0..10 equal the independent genbg values.

The last line is "**a(n) = X** (FINAL: all checks passed)" ONLY when every check passes; otherwise it is
"a(n) NOT FINAL" followed by the failed checks, and no bold value is printed. Totals are summed once per distinct
chunk id. Exit status: 0 when FINAL, 1 otherwise.

Usage:  python3 scripts/render.py --state DIR [--out FILE] [--watch SECONDS]
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (A001200, A001403, A001548, A001403_13, A001403_14, GENBG_N13_NLHIST_0_10, STS_13, STS_14,  # noqa: E402
                    disconnected_prediction_13, disconnected_prediction_14, parse_engine_output)

FIELDS = ("count", "connected", "disconnected", "n3config", "sts", "regular")


def raw_hash_ok(path: Path, rec: dict) -> bool:
    if not path.exists():
        return False
    data = path.read_bytes()
    if "raw_sha256" in rec:
        return hashlib.sha256(data).hexdigest() == rec["raw_sha256"]
    if "raw_md5" in rec:
        return hashlib.md5(data).hexdigest() == rec["raw_md5"]
    return False


def render(state: Path) -> tuple[str, bool, bool]:
    """Returns (text, journal complete, FINAL)."""
    run = json.loads((state / "run.json").read_text())
    all_recs = []
    jp = state / "journal.jsonl"
    torn = 0
    if jp.exists():
        lines = [x for x in jp.read_text().splitlines() if x.strip()]
        for i, x in enumerate(lines):
            try:
                all_recs.append(json.loads(x))
            except json.JSONDecodeError:
                torn += 1
    C, P, n = run["chunks"], run["pieces"], run["n"]
    recs = {}
    dups = 0
    for r in all_recs:
        if r["chunk"] in recs:
            dups += 1
        else:
            recs[r["chunk"]] = r  # first record per chunk id
    rl = list(recs.values())
    tot = {k: sum(r[k] for r in rl) for k in FIELDS}
    pieces = sum(r["to"] - r["from"] for r in rl)
    cpu = sum(r["secs"] for r in rl)
    hb = json.loads((state / "heartbeat.json").read_text()) if (state / "heartbeat.json").exists() else {}
    lines = [f"# a({n}) run, split level {run['split']}, rule {run.get('rule', 'orig')}", "",
             f"- chunks {len(recs)}/{C} ({100.0 * len(recs) / C:.1f}%), pieces {pieces}/{P}"
             + (f", {dups} duplicate journal record(s)" if dups else "")
             + (f", {torn} unparsable journal line(s)" if torn else ""),
             f"- partial count {tot['count']} (connected {tot['connected']}, disconnected {tot['disconnected']}, "
             f"(n_3) {tot['n3config']}, STS {tot['sts']}, regular {tot['regular']})",
             f"- chunk CPU time so far {cpu:.0f} s ({cpu / 3600:.2f} thread-hours)"]
    if rl and len(recs) < C:
        wall = max(r["finished"] for r in rl) - min(r["finished"] - r["secs"] for r in rl)
        if wall > 0:
            frac = pieces / P
            lines.append(f"- wall so far {wall:.0f} s, measured ETA {wall * (1 - frac) / max(frac, 1e-12):.0f} s "
                         f"(by pieces)")
    if hb:
        lines.append(f"- heartbeat age {time.time() - hb.get('time', 0):.0f} s, running {len(hb.get('running', []))}"
                     f", failed {hb.get('failed')}, STOP file {hb.get('stop_file')}, exited {hb.get('exited', False)}")
    complete = len(recs) == C and set(recs) == set(range(C))
    if not complete:
        lines.append(f"- a({n}) NOT FINAL: the journal is incomplete")
        return "\n".join(lines) + "\n", False, False

    checks = []  # (name, ok, detail)
    checks.append(("complete, no duplicate or unparsable journal record", dups == 0 and torn == 0,
                   f"{dups} duplicates, {torn} unparsable"))
    expected = [(c * P // C, (c + 1) * P // C) for c in range(C)]
    cover_ok = all((recs[c]["from"], recs[c]["to"]) == expected[c] for c in range(C))
    checks.append(("piece coverage exact", cover_ok, f"pieces {pieces}/{P}"))
    bad_hash = [c for c in range(C) if not raw_hash_ok(state / "chunks" / recs[c].get("raw", "?"), recs[c])]
    checks.append(("raw files present, hashes match", not bad_hash, f"bad: {bad_hash[:10]}"))
    nlh = {}
    types = {}
    bad_parse = []
    for c in range(C):
        r = recs[c]
        p = state / "chunks" / r.get("raw", "?")
        if not p.exists():
            bad_parse.append(c)
            continue
        res = parse_engine_output(p.read_text())
        jn = {int(k): v for k, v in r["nlhist"].items()}
        if (res["total"] is None or res["total"]["count"] != r["count"] or res["nlhist"] != jn
                or sum(x["total"] for x in res["pieces"]) != r["count"] or sum(jn.values()) != r["count"]):
            bad_parse.append(c)
        for m, v in jn.items():
            nlh[m] = nlh.get(m, 0) + v
        for t, v in res["types"].items():
            types[t] = types.get(t, 0) + v
    checks.append(("raw re-parse agrees with the journal", not bad_parse, f"bad: {bad_parse[:10]}"))
    checks.append(("histogram sums to the count", sum(nlh.values()) == tot["count"],
                   f"{sum(nlh.values())} vs {tot['count']}"))
    if n <= 12:
        checks.append((f"count = A001200({n}) = {A001200[n]}", tot["count"] == A001200[n], str(tot["count"])))
        if n >= 1:
            checks.append((f"connected = A001548({n}) = {A001548[n]}", tot["connected"] == A001548[n],
                           str(tot["connected"])))
        checks.append((f"(n_3) configurations = A001403({n}) = {A001403[n]}", tot["n3config"] == A001403[n],
                       str(tot["n3config"])))
    elif n == 13:
        pred = disconnected_prediction_13()
        checks.append((f"disconnected = Euler-transform prediction {pred}", tot["disconnected"] == pred,
                       str(tot["disconnected"])))
        checks.append((f"(13_3) configurations = A001403(13) = {A001403_13}", tot["n3config"] == A001403_13,
                       str(tot["n3config"])))
        checks.append((f"Steiner triple systems = {STS_13}", tot["sts"] == STS_13, str(tot["sts"])))
        got = [nlh.get(m, 0) for m in range(11)]
        checks.append(("histogram m = 0..10 = genbg values", got == GENBG_N13_NLHIST_0_10, str(got)))
    elif n == 14:
        pred = disconnected_prediction_14()
        checks.append((f"disconnected = Euler-transform prediction {pred} (uses the connected count at n = 13)",
                       tot["disconnected"] == pred, str(tot["disconnected"])))
        checks.append((f"(14_3) configurations = A001403(14) = {A001403_14}", tot["n3config"] == A001403_14,
                       str(tot["n3config"])))
        checks.append((f"Steiner triple systems = {STS_14}", tot["sts"] == STS_14, str(tot["sts"])))
    lines += ["", "## Release checks"]
    for name, ok, detail in checks:
        lines.append(f"- {'PASS' if ok else 'FAIL'}: {name} ({detail})")
    lines += [f"- histogram (nontrivial lines: count): {sorted(nlh.items())}",
              f"- distinct line-size multisets: {len(types)}", ""]
    final = all(ok for _, ok, _ in checks)
    if final:
        lines.append(f"**a({n}) = {tot['count']}** (FINAL: all {len(checks)} checks passed)")
    else:
        lines.append(f"a({n}) NOT FINAL: failed checks: " + "; ".join(name for name, ok, _ in checks if not ok))
    return "\n".join(lines) + "\n", True, final


def main() -> None:
    ap = argparse.ArgumentParser(description="Renderer for a run.py state directory (read only).")
    ap.add_argument("--state", required=True)
    ap.add_argument("--out", help="write the view to this file instead of stdout")
    ap.add_argument("--watch", type=float, default=0, help="re-render every SECONDS until the journal is complete")
    a = ap.parse_args()
    while True:
        text, complete, final = render(Path(a.state))
        if a.out:
            Path(a.out).write_text(text)
        else:
            print(text, flush=True)
        if not a.watch or complete:
            break
        time.sleep(a.watch)
    sys.exit(0 if final else 1)


if __name__ == "__main__":
    main()
