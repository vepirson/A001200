"""Compare two runs of a(n): each given as a run.py state directory (its journal.jsonl is read) or as a file of
chunk records (one JSON object per line, as in certificate/chunks_n13.jsonl).

Each run is first checked on its own (every chunk id 0..C-1 exactly once, the chunk ranges cover the pieces);
then the totals are compared: count, connected, disconnected, (n_3) configurations, Steiner triple systems,
regular spaces, and the whole histogram by number of nontrivial lines. Runs under different canonical-deletion
rules number their pieces differently, so per-chunk numbers are only comparable for two runs of the same rule:
pass --per-chunk to compare those too.

Usage:  python3 scripts/compare_runs.py RUN_A RUN_B [--per-chunk]
Example (the two n = 13 runs of this repository):
        python3 scripts/compare_runs.py certificate/chunks_n13.jsonl certificate/alt_rule_chunks_n13.jsonl
Exit status 0 and a final line "MATCH" when every compared number agrees.
"""
import argparse
import json
import sys
from pathlib import Path

FIELDS = ("count", "connected", "disconnected", "n3config", "sts", "regular")


def load(src: str) -> list[dict]:
    p = Path(src)
    if p.is_dir():
        p = p / "journal.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def summarise(name: str, recs: list[dict], fails: list[str]) -> dict:
    ids = [r["chunk"] for r in recs]
    C = len(set(ids))
    if sorted(ids) != list(range(C)):
        fails.append(f"{name}: chunk ids are not 0..{C - 1} exactly once ({len(ids)} records, {C} distinct)")
    byc = {}
    for r in recs:
        byc.setdefault(r["chunk"], r)
    rs = [byc[c] for c in sorted(byc)]
    for x, y in zip(rs, rs[1:]):
        if x["to"] != y["from"]:
            fails.append(f"{name}: gap or overlap between chunks {x['chunk']} and {y['chunk']}")
            break
    tot = {k: sum(r[k] for r in rs) for k in FIELDS}
    hist = {}
    for r in rs:
        for m, v in r["nlhist"].items():
            hist[int(m)] = hist.get(int(m), 0) + v
    tot["hist"] = hist
    tot["byc"] = byc
    print(f"{name}: {len(rs)} chunks, pieces {rs[0]['from'] if rs else '-'}..{rs[-1]['to'] if rs else '-'}, "
          f"count {tot['count']}")
    return tot


def main() -> None:
    ap = argparse.ArgumentParser(description="Compare two runs of a(n).")
    ap.add_argument("run_a")
    ap.add_argument("run_b")
    ap.add_argument("--per-chunk", action="store_true", help="also compare chunk by chunk (same rule only)")
    a = ap.parse_args()
    fails = []
    ta = summarise("A", load(a.run_a), fails)
    tb = summarise("B", load(a.run_b), fails)
    print("| quantity | run A | run B | |")
    print("|---|---:|---:|---|")
    rows = [(k, ta[k], tb[k]) for k in FIELDS]
    for m in sorted(set(ta["hist"]) | set(tb["hist"])):
        rows.append((f"nontrivial lines m={m}", ta["hist"].get(m, 0), tb["hist"].get(m, 0)))
    for k, x, y in rows:
        print(f"| {k} | {x} | {y} | {'MATCH' if x == y else 'MISMATCH'} |")
        if x != y:
            fails.append(f"{k}: {x} != {y}")
    if a.per_chunk:
        bad = [c for c in sorted(set(ta["byc"]) | set(tb["byc"]))
               if c not in ta["byc"] or c not in tb["byc"]
               or any(ta["byc"][c][k] != tb["byc"][c][k] for k in FIELDS + ("from", "to"))
               or {int(m): v for m, v in ta["byc"][c]["nlhist"].items()}
               != {int(m): v for m, v in tb["byc"][c]["nlhist"].items()}]
        print(f"per-chunk comparison: {len(bad)} chunks differ {bad[:10]}")
        if bad:
            fails.append(f"{len(bad)} chunks differ")
    for f in fails:
        print("FAIL", f)
    print("MATCH" if not fails else f"MISMATCH ({len(fails)} differences)")
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
