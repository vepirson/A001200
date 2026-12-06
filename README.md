# A001200

Algorithm: canonical augmentation (B. D. McKay, Isomorph-free exhaustive generation, J. Algorithms 26 (1998)
306-324).

Optimizations by Claude Opus 5.5: a cheap invariant point key (two variants, `--rule orig` and `--rule alt`, both
independently replicate the original algorithm's results but faster). The invariant rejects most candidates before
any canonical labelling, and duplicate checks run only for symmetric parents. a(12) takes 76 s, compared to about
3.3 hours with nauty's `genbg` (one thread each).

Computing a(13) takes about 7 hours on one thread, about 15 minutes on 32 threads (Intel i9-13900).

**a(13) = 8764098353.**

**a(14) = 6410233820202.** One run of the default rule with this version, 3681 thread-hours (7.1 days on 30
workers of a shared i9-13900). Checks: the disconnected count equals the Euler-transform prediction from A001548
(which uses this repository's connected count at n = 13, so it tests about 0.14% of a(14)), the (14_3)
configurations equal A001403(14) = 21399, there is no STS(14), the 1357 line-size multisets agree with M. Kim's
enumeration of line-size types, and in every one of the 20000 chunks the run's count of 13-point spaces equals
the n = 13 certificate (checked from the raw chunk outputs, which are not included here). The engine changes for
n = 14 were reviewed separately. The second rule was not run at n = 14, so the connected 14-point spaces rest on
this one run.

## What is counted

[OEIS A001200](https://oeis.org/A001200): linear spaces on n unlabeled points, that is, families of subsets of size
at least 3 (the nontrivial lines) of an n-set, any two meeting in at most one point, up to isomorphism. The empty
family and the single line through all n points both count. For n >= 3, a(n) = 1 + the number of simple rank-3
matroids on n elements ([A058731](https://oeis.org/A058731)).

a(0..12) = 1, 1, 1, 2, 3, 5, 10, 24, 69, 384, 5250, 232929, 28872973 (OEIS, reproduced here), a(13) = 8764098353
and a(14) = 6410233820202 (new).

The refined counts at n = 13 and 14 (connected, disconnected, by number of lines, line-size multisets) are in
[`results/`](results/).

## Build and run

Needs g++ with C++17 (GCC 11 or newer), Python 3.9 or newer (standard library only), bash, Linux or WSL, and about
5 MB of memory per worker.

```
bash scripts/build.sh                                  # builds bin/linsp_engine
python3 scripts/check_known_terms.py                   # a(0..12) and refined counts, about 1 minute
python3 scripts/run.py --state runs/n13 --workers 32   # a(13) in 2000 chunks, resumable
python3 scripts/render.py --state runs/n13             # progress, checks, the final value
```

`run.py` cuts the search at the 232929 spaces on 11 points and runs them in 2000 chunks, one engine process each.
It is resumable, stops gracefully when a file `STOP` appears in the state directory, and refuses a second runner on
the same directory. `render.py` prints `a(13) = ...` only when every chunk is present exactly once, every hash
matches and every check passes: the published terms for n <= 12, and at n = 13 the disconnected count predicted
from [A001548](https://oeis.org/A001548) by the Euler transform, (13_3) configurations = A001403(13) = 2036, the two
Steiner triple systems STS(13), and the genbg counts for up to 10 lines. A small trial:
`python3 scripts/run.py --state runs/n11 --n 11 --split 8 --chunks 20 --workers 4`. The engine accepts n <= 14, and
`--order shuffle` starts the chunks in a random order, so the ETA of a long run is unbiased from the start.

## How to verify

1. **Known terms.** `check_known_terms.py` compares a(0..12), the connected counts (A001548), the (n_3)
   configurations ([A001403](https://oeis.org/A001403)) and the line-size multisets
   ([A400149](https://oeis.org/A400149)) with the OEIS.
2. **Second rule.** `--rule alt` chooses the canonical deletion point differently, so it builds a different
   generation tree. The two recorded n = 13 runs agree in every number:
   `python3 scripts/compare_runs.py certificate/chunks_n13.jsonl certificate/alt_rule_chunks_n13.jsonl`. The second
   rule was not run at n = 14.
3. **Certificate.** `python3 scripts/check_certificate.py --pieces 100 --chunks 5` checks the certificate's sums,
   then re-runs random pieces and chunks and compares every number.
4. **genbg (optional, n <= 12).** `python3 scripts/genbg_crosscheck.py --nmin 3 --nmax 11` compares the counts by
   number of lines with nauty's `genbg -u -d0:3 -Z1 n m` (a space as a bipartite point-line graph).
5. **Files.** `sha256sum -c certificate/SHA256SUMS`.

## Method

Points are added one at a time. A child S + p, where the new point p joins a set of pairwise disjoint lines of S, is
kept only if p lies in its canonical deletion orbit, found with an invariant point key and an
individualisation-refinement search. Isomorphic siblings are removed with a hash set, which is needed only when the
parent has a nontrivial automorphism. By McKay's theorem each isomorphism class appears exactly once. The engine is
about 700 lines of C++ with no external library.

## Files

- `src/linsp_engine.cpp`: the engine.
- `scripts/`: build, known-term check, runner, renderer, certificate check, run comparison, genbg cross-check.
- `certificate/`: the n = 13 run per piece (`pieces_n13.tsv.gz`) and per chunk with histograms
  (`chunks_n13.jsonl`), the second rule's chunks, the run parameters and hashes (`run_parameters.json`, which also
  records re-runs of versions 1.0 and 2 of this repository as published, both reproducing every number, and the
  a(14) run), the n = 14 run per piece (`pieces_n14.tsv.gz`) and per chunk (`chunks_n14.jsonl.gz`), and
  `SHA256SUMS` (the hashes of version 2.0.0 are kept in `SHA256SUMS_v2.0.0`).
- `results/`: a(0..14), the refined counts and histograms at n = 13 and 14, the 729 line-size multisets at n = 13
  and the 1357 at n = 14.

## References

- B. D. McKay, Isomorph-free exhaustive generation, J. Algorithms 26 (1998) 306-324,
  [doi:10.1006/jagm.1997.0898](https://doi.org/10.1006/jagm.1997.0898).
- B. D. McKay and A. Piperno, Practical graph isomorphism, II, J. Symbolic Comput. 60 (2014) 94-112,
  [doi:10.1016/j.jsc.2013.09.003](https://doi.org/10.1016/j.jsc.2013.09.003) (genbg).
- A. Betten and D. Betten, Linear spaces with at most 12 points, J. Combin. Des. 7 (1999) 119-145,
  [doi:10.1002/(SICI)1520-6610(1999)7:2<119::AID-JCD5>3.0.CO;2-W](https://doi.org/10.1002/(SICI)1520-6610(1999)7:2%3C119::AID-JCD5%3E3.0.CO;2-W)
  (a(12)).
- M. Barakat, R. Behrends, C. Jefferson, L. Kuehne and M. Leuner, On the generation of rank 3 simple matroids with an
  application to Terao's freeness conjecture, SIAM J. Discrete Math. 35 (2021) 1201-1223,
  [doi:10.1137/19M1296744](https://doi.org/10.1137/19M1296744),
  [arXiv:1907.01073](https://arxiv.org/abs/1907.01073) (n = 13 left open).
- M. Kim, Line-size types of finite linear spaces: an exhaustive computation up to fifteen points, preprint (2026),
  [doi:10.5281/zenodo.24567131](https://doi.org/10.5281/zenodo.24567131) (1357 line-size types at n = 14).
- OEIS: [A001200](https://oeis.org/A001200), [A058731](https://oeis.org/A058731),
  [A056642](https://oeis.org/A056642) (labeled), [A001548](https://oeis.org/A001548) (connected),
  [A001403](https://oeis.org/A001403), [A400149](https://oeis.org/A400149).

## License and citation

MIT, see [LICENSE](LICENSE). Cite with [CITATION.cff](CITATION.cff): Matej Veselovac, A001200 a(13) and a(14), version
2.1.0, 2026-12-06.
