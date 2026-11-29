"""Parallel runner for a(n) (n = 13 by default). It writes only machine state into the state directory STATE:

  LOCK                       exclusive lock held while a runner works on STATE (a second runner refuses to start)
  run.json                   the run's parameters and the engine's SHA-256, written once (a mismatch on resume aborts)
  journal.jsonl              one JSON line per finished chunk (piece range, totals, histogram, seconds, raw file hash)
  chunks/chunk_<c>_a<k>.out  raw engine output of attempt k of chunk c (never overwritten; a re-run gets a new k)
  heartbeat.json             replaced atomically every ~10 s (chunks done / running, count so far)

and one progress line per ~1% of the chunks on stdout. The human-readable view (and the final a(n) line) comes
from the separate renderer scripts/render.py, which may be run at any time, also while this runner works.

Work split: the pieces are the a(K) nodes at level K (K = 11: 232929 pieces) in the engine's deterministic
generation order; chunk c = pieces [c*P//C, (c+1)*P//C), one engine process each (`--split K --from a --to b
--types`). Resume: rerun the same command; journaled chunks are skipped. Graceful stop: create the file STATE/STOP
(no new chunk starts, running chunks finish and are journaled); the runner never removes it, remove it yourself to
resume.

Usage:  python3 scripts/run.py --state DIR [--n 13] [--split 11] [--chunks 2000] [--workers 8] [--rule orig|alt]
                               [--mem-kb 4000000] [--stop-file PATH]
"""
import argparse
import errno
import fcntl
import hashlib
import json
import random
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import A001200, ENGINE, capped, parse_engine_output, rule_args, sha256  # noqa: E402


def write_atomic(path: Path, obj) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1))
    os.replace(tmp, path)


def take_lock(state: Path):
    """Hold an exclusive lock on STATE/LOCK for the life of this process; exit if another runner holds it."""
    fd = os.open(state / "LOCK", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        if e.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
            holder = os.read(fd, 200).decode(errors="replace").strip()
            print(f"REFUSED: another runner holds the lock on {state} ({holder or 'no holder info'}). "
                  f"Only one runner per state directory.", flush=True)
            sys.exit(3)
        raise
    os.ftruncate(fd, 0)
    os.write(fd, f"pid {os.getpid()} host {socket.gethostname()} since {time.strftime('%Y-%m-%dT%H:%M:%S')}\n"
             .encode())
    return fd  # keep it open: the lock is released when the process exits


def load_journal(journal: Path) -> dict:
    """Journal records by chunk id. A torn (unparsable) LAST line is skipped with a message (that chunk is re-run);
    an unparsable line elsewhere aborts."""
    done = {}
    if not journal.exists():
        return done
    lines = [x for x in journal.read_text().splitlines() if x.strip()]
    for i, line in enumerate(lines):
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            if i == len(lines) - 1:
                print(f"note: skipping an unparsable last journal line (its chunk will be re-run): {line[:80]}")
                continue
            raise SystemExit(f"journal line {i + 1} is unparsable; repair {journal} by hand")
        if rec["chunk"] in done:
            print(f"note: chunk {rec['chunk']} is journaled more than once; the first record is used")
            continue
        done[rec["chunk"]] = rec
    return done


def main() -> None:
    ap = argparse.ArgumentParser(description="Parallel runner for a(n) (writes machine state only).")
    ap.add_argument("--state", required=True, help="state directory (created if missing)")
    ap.add_argument("--n", type=int, default=13)
    ap.add_argument("--split", type=int, default=11, help="split level K (the pieces are the level-K nodes)")
    ap.add_argument("--chunks", type=int, default=2000)
    ap.add_argument("--workers", type=int, default=8, help="engine processes at once")
    ap.add_argument("--rule", default="orig", choices=["orig", "alt"], help="canonical-deletion rule")
    ap.add_argument("--mem-kb", type=int, default=4000000, help="ulimit -v per engine process in kB (0 = none)")
    ap.add_argument("--stop-file", default=None, help="graceful-stop file (default STATE/STOP)")
    ap.add_argument("--order", default="index", choices=["index", "shuffle"],
                    help="chunk start order: by index, or a seeded random permutation (an unbiased early ETA)")
    ap.add_argument("--seed", type=int, default=1, help="seed of --order shuffle")
    args = ap.parse_args()
    if not 0 <= args.split < args.n or args.split > 12:
        ap.error("need 0 <= split < n and split <= 12")
    state = Path(args.state)
    (state / "chunks").mkdir(parents=True, exist_ok=True)
    lock_fd = take_lock(state)  # noqa: F841 (held until exit)
    stop_path = Path(args.stop_file) if args.stop_file else state / "STOP"
    P = A001200[args.split]
    C = min(args.chunks, P)
    engine_sha = sha256(ENGINE)
    params = {"n": args.n, "split": args.split, "pieces": P, "chunks": C, "rule": args.rule,
              "engine_sha256": engine_sha}
    run_json = state / "run.json"
    if run_json.exists():
        old = json.loads(run_json.read_text())
        if old != params:
            print(f"REFUSED: run.json on disk {old} differs from this run {params}; not mixing runs.", flush=True)
            sys.exit(2)
    else:
        run_json.write_text(json.dumps(params, indent=1))
    journal = state / "journal.jsonl"
    done = load_journal(journal)
    attempts = {}
    for f in (state / "chunks").glob("chunk_*_a*.out"):
        c, a = f.stem.split("_")[1], f.stem.split("_a")[-1]
        attempts[int(c)] = max(attempts.get(int(c), 0), int(a))
    todo = [c for c in range(C) if c not in done]
    if args.order == "shuffle":
        random.Random(args.seed).shuffle(todo)
    print(f"start: n={args.n} K={args.split} rule {args.rule} pieces {P} chunks {C} (done {len(done)}, todo "
          f"{len(todo)}) workers {args.workers} mem {args.mem_kb} kB engine sha256 {engine_sha[:16]}...", flush=True)
    t0 = time.time()
    done_at_start = len(done)
    running = {}
    partial = sum(r["count"] for r in done.values())
    pieces_done = sum(r["to"] - r["from"] for r in done.values())
    step = max(1, C // 100)
    last_hb = 0.0
    failed = []
    while todo or running:
        stop = stop_path.exists()
        while todo and not stop and len(running) < args.workers:
            c = todo.pop(0)
            a, b = c * P // C, (c + 1) * P // C
            k = attempts.get(c, 0) + 1
            attempts[c] = k
            out = state / "chunks" / f"chunk_{c:05d}_a{k}.out"
            fh = open(out, "x")
            cmd = capped([str(ENGINE), str(args.n), "--split", str(args.split), "--from", str(a), "--to", str(b),
                          "--types"] + rule_args(args.rule), args.mem_kb)
            pr = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.DEVNULL)
            running[c] = (pr, fh, out, a, b, time.time())
        if stop and not running:
            break
        for c in [c for c, v in running.items() if v[0].poll() is not None]:
            pr, fh, out, a, b, ts = running.pop(c)
            fh.close()
            res = parse_engine_output(out.read_text())
            tot = res["total"]
            ok = (pr.returncode == 0 and tot is not None and res["stat"].get("pieces_seen") == P
                  and sorted(p["idx"] for p in res["pieces"]) == list(range(a, b)))
            if not ok:
                failed.append(c)
                print(f"chunk {c} FAILED (exit {pr.returncode}, see {out.name}); not retried automatically, rerun "
                      f"the runner to retry", flush=True)
                continue
            rec = {"chunk": c, "from": a, "to": b, "count": tot["count"], "connected": tot["connected"],
                   "disconnected": tot["disconnected"], "n3config": tot["n3config"], "sts": tot["sts"],
                   "regular": tot["regular"], "nlhist": res["nlhist"], "ntypes": res["stat"].get("types"),
                   "candidates": res["stat"]["candidates"], "secs": round(time.time() - ts, 3),
                   "engine_secs": tot["seconds"], "raw": out.name,
                   "raw_sha256": hashlib.sha256(out.read_bytes()).hexdigest(), "finished": time.time()}
            with open(journal, "a") as jf:
                jf.write(json.dumps(rec) + "\n")
            done[c] = rec
            partial += rec["count"]
            pieces_done += b - a
            nd = len(done)
            if nd % step == 0 or nd == C:
                el = time.time() - t0
                frac = (nd - done_at_start) / max(1, C - done_at_start)
                eta = el * (1 - frac) / frac if frac > 0 else float("nan")
                print(f"PROGRESS chunks {nd}/{C} ({100.0 * nd / C:.1f}%) pieces {pieces_done}/{P} count-so-far "
                      f"{partial} running {len(running)} elapsed {el:.0f}s eta {eta:.0f}s", flush=True)
        now = time.time()
        if now - last_hb > 10:
            write_atomic(state / "heartbeat.json", {"time": now, "done": len(done), "chunks": C,
                                                    "running": sorted(running), "count_so_far": partial,
                                                    "pieces_done": pieces_done, "failed": failed,
                                                    "stop_file": stop_path.exists()})
            last_hb = now
        time.sleep(0.5)
    write_atomic(state / "heartbeat.json", {"time": time.time(), "done": len(done), "chunks": C, "running": [],
                                            "count_so_far": partial, "pieces_done": pieces_done, "failed": failed,
                                            "stop_file": stop_path.exists(), "exited": True})
    print(f"{'run complete' if len(done) == C else 'run stopped before completion'}: chunks {len(done)}/{C}, "
          f"pieces {pieces_done}/{P}, failed {failed}. The total is final only when the renderer says so: "
          f"python3 scripts/render.py --state {state}", flush=True)


if __name__ == "__main__":
    main()
