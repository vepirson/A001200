"""Check the n = 13 certificate in certificate/ against the engine.

The certificate lists, for every one of the 232929 level-11 pieces of the default-rule run, the number of
13-point linear spaces generated below it (with the connected / disconnected split, the (13_3) configurations,
the Steiner triple systems and the regular spaces), and, for each of the 2000 chunks (consecutive piece ranges),
the chunk totals and the histogram by number of nontrivial lines.

Step 1 (always, no engine needed): internal consistency. The piece table covers 0..232928 once, the piece rows of
each chunk sum to the chunk record, the chunk ranges cover all pieces, the totals sum to a(13) as printed in
results/, and the chunk histograms sum to the n = 13 histogram in results/.
Step 2: re-run pieces with the engine and compare every field with the certificate:
  --pieces N   N random pieces (or --list i,j,k for chosen ones), one engine process each:
               `linsp_engine 13 --split 11 --from i --to i+1`; compares count, connected, disconnected, (13_3),
               STS, regular of the piece;
  --chunks M   M random whole chunks (or --chunk-list c,d), one engine process each; compares every piece line of
               the chunk, the chunk totals and the chunk's histogram by number of nontrivial lines.
Each engine process first regenerates all 232929 level-11 pieces (to find the index), which costs a few seconds.

Usage:  python3 scripts/check_certificate.py [--pieces 100] [--chunks 5] [--seed S] [--workers 4] [--mem-kb KB]
Exit status 0 and a final line "PASS" when everything matches.
"""
import argparse
import gzip
import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import REPO, rule_args, run_engine  # noqa: E402

CERT = REPO / "certificate"
RESULTS = REPO / "results" / "a001200.json"
PIECE_FIELDS = ("count", "connected", "disconnected", "n3config", "sts", "regular")
ENGINE_PIECE_KEYS = ("total", "conn", "disc", "n3", "sts", "reg")


def load_certificate():
    params = json.loads((CERT / "run_parameters.json").read_text())
    pieces = []
    with gzip.open(CERT / "pieces_n13.tsv.gz", "rt") as fh:
        for line in fh:
            if line.startswith("#") or not line.strip():
                continue
            f = [int(x) for x in line.split("\t")]
            pieces.append(f)
    chunks = [json.loads(x) for x in (CERT / "chunks_n13.jsonl").read_text().splitlines() if x.strip()]
    return params, pieces, chunks


def consistency(params, pieces, chunks, fails):
    P, C = params["pieces"], params["chunks"]
    if [p[0] for p in pieces] != list(range(P)):
        fails.append("piece table does not list 0..P-1 exactly once in order")
    if [c["chunk"] for c in chunks] != list(range(C)):
        fails.append("chunk table does not list 0..C-1 exactly once in order")
    for c in chunks:
        if (c["from"], c["to"]) != (c["chunk"] * P // C, (c["chunk"] + 1) * P // C):
            fails.append(f"chunk {c['chunk']}: range {c['from']}..{c['to']} is not the runner's split")
            continue
        rows = pieces[c["from"]:c["to"]]
        for j, k in enumerate(PIECE_FIELDS):
            s = sum(r[1 + j] for r in rows)
            if s != c[k]:
                fails.append(f"chunk {c['chunk']}: piece rows sum {k} {s} != chunk {c[k]}")
        if sum(c["nlhist"].values()) != c["count"]:
            fails.append(f"chunk {c['chunk']}: histogram sum != count")
    total = {k: sum(r[1 + j] for r in pieces) for j, k in enumerate(PIECE_FIELDS)}
    hist = {}
    for c in chunks:
        for m, v in c["nlhist"].items():
            hist[int(m)] = hist.get(int(m), 0) + v
    res = json.loads(RESULTS.read_text())
    r13 = res["n13"]
    want_hist = r13["histogram_by_nontrivial_lines"]
    got_hist = [hist.get(m, 0) for m in range(len(want_hist))]
    print(f"certificate: {len(pieces)} pieces, {len(chunks)} chunks; totals {total}")
    print(f"certificate histogram m = 0..{len(want_hist) - 1}: {got_hist}")
    if total["count"] != res["a"][13]:
        fails.append(f"piece totals sum to {total['count']}, results say a(13) = {res['a'][13]}")
    for k in ("connected", "disconnected", "n3config", "sts", "regular"):
        if total[k] != r13[k]:
            fails.append(f"piece {k} sum {total[k]} != results {r13[k]}")
    if got_hist != want_hist or set(hist) - set(range(len(want_hist))):
        fails.append("chunk histograms do not sum to the results histogram")
    return total


def run_piece(params, i, mem_kb):
    r = run_engine([params["n"], "--split", params["split"], "--from", i, "--to", i + 1]
                   + rule_args(params["rule"]), mem_kb)
    return i, r


def run_chunk(params, c, mem_kb):
    r = run_engine([params["n"], "--split", params["split"], "--from", c["from"], "--to", c["to"]]
                   + rule_args(params["rule"]), mem_kb)
    return c["chunk"], r


def piece_mismatch(row, got):
    return [f"{k} {got[e]} != {row[1 + j]}" for j, (k, e) in enumerate(zip(PIECE_FIELDS, ENGINE_PIECE_KEYS))
            if got[e] != row[1 + j]]


def main() -> None:
    ap = argparse.ArgumentParser(description="Check the n = 13 certificate against the engine.")
    ap.add_argument("--pieces", type=int, default=100, help="number of random pieces to re-run")
    ap.add_argument("--list", default="", help="comma-separated piece indices to re-run (instead of random)")
    ap.add_argument("--chunks", type=int, default=0, help="number of random whole chunks to re-run")
    ap.add_argument("--chunk-list", default="", help="comma-separated chunk ids to re-run (instead of random)")
    ap.add_argument("--seed", type=int, default=None, help="random seed (printed, so a check can be repeated)")
    ap.add_argument("--workers", type=int, default=4, help="engine processes at once")
    ap.add_argument("--mem-kb", type=int, default=0, help="optional ulimit -v cap per engine process (kB)")
    a = ap.parse_args()
    seed = a.seed if a.seed is not None else int(time.time())
    rng = random.Random(seed)
    params, pieces, chunks = load_certificate()
    fails = []
    consistency(params, pieces, chunks, fails)
    print(f"step 1 (consistency): {'ok' if not fails else 'FAILED'}", flush=True)
    P = params["pieces"]
    plist = [int(x) for x in a.list.split(",") if x.strip()] if a.list else sorted(rng.sample(range(P), a.pieces))
    clist = ([int(x) for x in a.chunk_list.split(",") if x.strip()] if a.chunk_list
             else sorted(rng.sample(range(params["chunks"]), a.chunks)))
    print(f"seed {seed}; pieces to re-run: {len(plist)}; chunks to re-run: {len(clist)}; workers {a.workers}",
          flush=True)
    t0 = time.time()
    jobs = len(plist) + len(clist)
    step = max(1, jobs // 100)
    done = 0
    ok_pieces = ok_chunks = 0
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(run_piece, params, i, a.mem_kb) for i in plist]
        futs += [ex.submit(run_chunk, params, chunks[c], a.mem_kb) for c in clist]
        cfuts = set(futs[len(plist):])
        for f in as_completed(futs):
            key, r = f.result()
            is_chunk = f in cfuts
            bad = []
            if r["returncode"] != 0 or r["total"] is None:
                bad.append(f"engine exit {r['returncode']}")
            elif r["stat"].get("pieces_seen") != P:
                bad.append(f"pieces_seen {r['stat'].get('pieces_seen')} != {P}")
            elif not is_chunk:
                got = r["pieces"]
                if len(got) != 1 or got[0]["idx"] != key:
                    bad.append("no single PIECE line for this index")
                else:
                    bad += piece_mismatch(pieces[key], got[0])
                    if sum(r["nlhist"].values()) != got[0]["total"]:
                        bad.append("histogram sum != piece count")
            else:
                c = chunks[key]
                got = {p["idx"]: p for p in r["pieces"]}
                if sorted(got) != list(range(c["from"], c["to"])):
                    bad.append("PIECE lines do not cover the chunk")
                else:
                    for i in range(c["from"], c["to"]):
                        mm = piece_mismatch(pieces[i], got[i])
                        if mm:
                            bad.append(f"piece {i}: " + ", ".join(mm))
                for k, ek in (("count", "count"), ("connected", "connected"), ("disconnected", "disconnected"),
                              ("n3config", "n3config"), ("sts", "sts"), ("regular", "regular")):
                    if r["total"][ek] != c[k]:
                        bad.append(f"chunk {k} {r['total'][ek]} != {c[k]}")
                if r["nlhist"] != {int(m): v for m, v in c["nlhist"].items()}:
                    bad.append("chunk histogram differs")
            label = f"chunk {key}" if is_chunk else f"piece {key}"
            if bad:
                fails.append(f"{label}: " + "; ".join(bad))
                print(f"MISMATCH {label}: {'; '.join(bad)}", flush=True)
            elif is_chunk:
                ok_chunks += 1
            else:
                ok_pieces += 1
            done += 1
            if done % step == 0 or done == jobs:
                el = time.time() - t0
                print(f"PROGRESS {done}/{jobs} ({100.0 * done / jobs:.0f}%) matched pieces {ok_pieces}/{len(plist)}"
                      f" chunks {ok_chunks}/{len(clist)} elapsed {el:.0f}s eta {el * (jobs - done) / done:.0f}s",
                      flush=True)
    print(f"re-ran {len(plist)} pieces ({ok_pieces} match) and {len(clist)} chunks ({ok_chunks} match) "
          f"in {time.time() - t0:.0f}s, seed {seed}")
    for f in fails:
        print("FAIL", f)
    print("PASS" if not fails else f"FAIL ({len(fails)} problems)", flush=True)
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
