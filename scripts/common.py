"""Shared helpers for the A001200 scripts: published reference tables, the engine call (optionally under a
`ulimit -v` memory cap), the parser of the engine's output lines, and the Euler transform.

Every count printed by the engine is checked against these published tables before it is trusted.
"""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ENGINE = REPO / "bin" / "linsp_engine"

# OEIS A001200: linear spaces on n unlabeled points, a(0..12)
A001200 = [1, 1, 1, 2, 3, 5, 10, 24, 69, 384, 5250, 232929, 28872973]
# OEIS A001548: connected linear spaces, n = 0..12
A001548 = [1, 1, 0, 1, 1, 2, 4, 13, 42, 308, 4845, 227613, 28639650]
# OEIS A001403: combinatorial (n_3) configurations, n = 0..12 (first nonzero at n = 7)
A001403 = [0, 0, 0, 0, 0, 0, 0, 1, 1, 3, 10, 31, 229]
# OEIS A400149: number of distinct multisets of line sizes (sizes >= 3), n = 1..12 (index 0 unused)
A400149 = [None, 1, 1, 2, 3, 5, 9, 17, 29, 56, 106, 202, 384]
# Values at n = 13 that are known independently of this computation
A001403_13 = 2036  # (13_3) configurations
STS_13 = 2  # Steiner triple systems on 13 points
# n = 14 references: A001548(13) is the connected count at n = 13 from this repository's a(13) run (certificate),
# A001403(14) is published, and no Steiner triple system exists on 14 points (14 is not 1 or 3 mod 6)
A001548_13 = 8735220068
A001403_14 = 21399
STS_14 = 0
# m = 0..10 entries of the n = 13 histogram by number of nontrivial lines, from nauty's genbg (see README)
GENBG_N13_NLHIST_0_10 = [1, 11, 45, 149, 572, 3004, 19926, 152254, 1165667, 7737458, 40636744]


def rule_args(rule: str | None) -> list[str]:
    """Engine arguments for a canonical-deletion rule; the default rule adds nothing."""
    return [] if rule in (None, "", "orig") else ["--rule", rule]


def capped(cmd: list[str], mem_kb: int | None) -> list[str]:
    """Wrap a command so it runs under `ulimit -v mem_kb` in bash (no wrapping when mem_kb is None or 0)."""
    if not mem_kb:
        return cmd
    quoted = " ".join("'" + c.replace("'", "'\\''") + "'" for c in cmd)
    return ["bash", "-c", f"ulimit -v {int(mem_kb)}; exec {quoted}"]


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run_engine(args: list, mem_kb: int | None = None, engine: Path = ENGINE, timeout: float | None = None) -> dict:
    """Run the engine with the given arguments and return the parsed output (plus stdout and the exit code)."""
    if not Path(engine).exists():
        raise SystemExit(f"engine binary {engine} not found: run scripts/build.sh first")
    proc = subprocess.run(capped([str(engine)] + [str(a) for a in args], mem_kb), capture_output=True, text=True,
                          timeout=timeout)
    out = parse_engine_output(proc.stdout)
    out["stdout"] = proc.stdout
    out["returncode"] = proc.returncode
    out["stderr_tail"] = proc.stderr[-2000:]
    return out


def parse_engine_output(text: str) -> dict:
    """Parse LEVEL / NLHIST / TYPE / STAT / PIECE / TOTAL lines of the engine's stdout."""
    res = {"levels": {}, "nlhist": {}, "types": {}, "stat": {}, "pieces": [], "total": None}
    for line in text.splitlines():
        f = line.split()
        if not f:
            continue
        if f[0] == "LEVEL":
            res["levels"][int(f[1])] = int(f[2])
        elif f[0] == "NLHIST":
            res["nlhist"][int(f[1])] = int(f[2])
        elif f[0] == "TYPE":
            res["types"][" ".join(f[1:-1])] = int(f[-1])
        elif f[0] == "STAT":
            res["stat"][f[1]] = int(f[2])
        elif f[0] == "PIECE":
            res["pieces"].append({"idx": int(f[1]), "total": int(f[2]), "conn": int(f[3]), "disc": int(f[4]),
                                  "n3": int(f[5]), "sts": int(f[6]), "reg": int(f[7]), "secs": float(f[8])})
        elif f[0] == "TOTAL":
            kv = dict(zip(f[1::2], f[2::2]))
            res["total"] = {k: (float(v) if k == "seconds" else int(v)) for k, v in kv.items()}
    return res


def euler_transform(c: list[int]) -> list[int]:
    """a(n) = (1/n) sum_{k=1..n} b(k) a(n-k), b(k) = sum_{d|k} d c(d), a(0) = 1 (c(0) is ignored).

    With c = numbers of connected linear spaces this gives the numbers of all linear spaces (a space is the
    disjoint union of its connected components, cross pairs being 2-point lines)."""
    n_max = len(c) - 1
    b = [0] * (n_max + 1)
    for k in range(1, n_max + 1):
        b[k] = sum(d * c[d] for d in range(1, k + 1) if k % d == 0)
    a = [1] + [0] * n_max
    for n in range(1, n_max + 1):
        s = sum(b[k] * a[n - k] for k in range(1, n + 1))
        assert s % n == 0
        a[n] = s // n
    return a


def disconnected_prediction_13() -> int:
    """Number of disconnected linear spaces on 13 points predicted from A001548(0..12) alone."""
    return euler_transform(A001548 + [0])[13]


def disconnected_prediction_14() -> int:
    """Number of disconnected linear spaces on 14 points predicted from A001548(0..12) and the connected count at
    n = 13 of this repository's a(13) run."""
    return euler_transform(A001548 + [A001548_13, 0])[14]
