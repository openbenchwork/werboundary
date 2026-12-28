# Methodology — werboundary

This document records the exact bounded protocol behind the pre-registered gate in
[`GATE.md`](../GATE.md) and the checked-in reports under [`reports/`](../reports/).

## 1. Problem statement and definitions

Input is an ordered sequence of `n` utterances `i = 0, …, n-1`. Each utterance carries
a reference transcript `r_i` and two system hypotheses `a_i` (system A) and `b_i`
(system B). A **shared partition** is obtained by choosing a subset `S` of the `n-1`
internal utterance boundaries (`boundary b` lies between utterance `b` and `b+1`).
Removing boundary `b` concatenates the two adjacent utterance texts into one block;
both systems are scored on exactly the same blocks.

Let `R_i, A_i, B_i` be the canonical normalized word-token sequences of utterance `i`.
Normalization is identical for references and both hypotheses:

1. Unicode NFKC normalization;
2. lowercase;
3. maximal runs of Unicode letters/digits (`[^\W_]+`) as word tokens; punctuation,
   whitespace and underscore are separators.

For a block containing utterances `i .. j-1`, let `edits_A(i, j)` be the word-level
Levenshtein distance (substitution, insertion, deletion each cost 1) between the
concatenated reference tokens and concatenated hypothesis-A tokens; similarly
`edits_B(i, j)`. For a shared partition with blocks `B_1, …, B_m`:

```
E_A(P) = sum_b edits_A(B_b)
E_B(P) = sum_b edits_B(B_b)
WER_A(P) = E_A(P) / T
WER_B(P) = E_B(P) / T
```

where `T = sum_i |R_i|` is the total reference word count. Because `T` is invariant
under every shared concatenation partition, `WER_A(P) < WER_B(P)` iff
`E_A(P) < E_B(P)`, i.e. iff the integer edit-count difference
`D(P) = E_A(P) - E_B(P) < 0`. Ranking comparisons therefore use integer edit counts
exactly; WER floats are reported for transparency only.

The **baseline** is the separate-utterance partition (`S = ∅`, one utterance per
block, `k = 0` removed boundaries). A **reversal** exists for a partition if the
baseline has a strict winner and the partition has the opposite strict winner:

- baseline winner `A` (`D_baseline < 0`) and `D(P) > 0` → partition winner `B`;
- baseline winner `B` (`D_baseline > 0`) and `D(P) < 0` → partition winner `A`.

`D(P) = 0` is an exact tie and is never classified as a reversal. If the baseline is
itself a tie, no partition is called a reversal even if that partition has a strict
winner. The **minimum removal count** is the smallest `k = |S|` for which a reversal
exists, and a **witness** is a concrete shared partition (removed boundary list and
contiguous blocks) achieving that reversal strictly.

## 2. Interval cost precomputation

All `n(n+1)/2` contiguous intervals `[i, j)` (`0 <= i < j <= n`) are precomputed once
per comparison using RapidFuzz `Levenshtein.distance` over normalized token sequences:

```
cost_A[i][j] = Levenshtein(R_i..R_{j-1}, A_i..A_{j-1})
cost_B[i][j] = Levenshtein(R_i..R_{j-1}, B_i..B_{j-1})
diff[i][j]   = cost_A[i][j] - cost_B[i][j]
```

Interval matrices are stored as `(n+1)`-column rows; only `i < j` entries are used.
The concrete implementation extends concatenated token lists incrementally for each
start `i` and delegates the edit-distance computation to pinned RapidFuzz 3.14.1.
JiWER 4.0.0's `process_words` also uses `rapidfuzz.distance.Levenshtein.opcodes` on
word tokens, so integer distances are directly comparable.

## 3. Exact dynamic program

For a partition into exactly `b` contiguous non-empty blocks covering the prefix
`[0, j)`, define:

```
min_dp[b][j] = min over i in [b-1, j-1] of (min_dp[b-1][i] + diff[i][j])
max_dp[b][j] = max over i in [b-1, j-1] of (max_dp[b-1][i] + diff[i][j])
```

with `min_dp[0][0] = max_dp[0][0] = 0`. Removing `k` of the `n-1` internal boundaries
leaves `b = n - k` blocks, so for every `k = 0, …, n-1`:

```
min_diff(k) = min_dp[n-k][n]
max_diff(k) = max_dp[n-k][n]
```

Predecessors of the min/max transitions are stored to reconstruct a witness partition
for every extrema value. For a baseline winner `A`, the minimum removal count is the
smallest `k` with `max_diff(k) > 0`, and the `max_dp` witness at that `k` is the
minimum-removal reversal witness; for baseline winner `B`, use the smallest `k` with
`min_diff(k) < 0` and the `min_dp` witness. Because `D(P)` is additive over blocks and
the DP considers every contiguous block decomposition, the extrema are exact. The DP
runs in `O(n^3)` time and `O(n^2)` memory after interval precomputation. User-facing
exact analysis is strictly capped at **100 utterances per independently evaluated
block**; larger blocks are rejected.

## 4. Exhaustive validation

For small instances all `2^(n-1)` masks are enumerated. Mask bit `b` (0-based) set
means boundary `b` is removed. Partition blocks are derived from the non-removed
boundaries; for every partition:

1. `E_A` and `E_B` are summed from the precomputed interval matrix;
2. both are independently recomputed by concatenating the actual normalized block
   tokens and calling RapidFuzz Levenshtein directly; any disagreement increments
   `direct_block_mismatches` (exhaustive partition disagreement, kill condition K1);
3. the integer difference `D` is recorded in deterministic mask order;
4. per-removal-count minima, maxima, partition counts and tie counts are accumulated;
5. the production partition classifier is checked on every partition: any exact tie
   classified as a reversal increments `tie_misclassifications`.

The gate exhaustively evaluates all 40 generated eight-utterance comparisons
(`40 × 128 = 5,120` shared partitions) and compares `min_diff(k)` / `max_diff(k)` for
every `k = 0..7` with the DP. All 12 gold fixtures are also exhaustively validated
(smaller `n`, so smaller enumeration sets). `dp_extrema_mismatches` counts any
comparison/removal-count cell where DP extrema differ from exhaustive extrema.

## 5. JiWER endpoint oracle

For every one of the 52 comparisons (40 generated + 12 gold), the normalized token
sequences are joined into normalized sentences and scored with real `jiwer==4.0.0`:

- **Separate endpoint:** `jiwer.process_words(ref_sentences, hyp_sentences,
  reference_transform=jiwer.wer_default, hypothesis_transform=jiwer.wer_default)`.
  This aligns each utterance sentence pair and aggregates counts across sentences.
  The integer oracle is `substitutions + deletions + insertions`, compared with
  `sum_i cost_X[i][i+1]` for each system X in {A, B}.
- **Explicitly contiguous endpoint:** `jiwer.process_words` with
  `reference_transform=jiwer.wer_contiguous` and
  `hypothesis_transform=jiwer.wer_contiguous`. `wer_contiguous` joins the sentence list
  into a single sentence before word alignment. The integer oracle is compared with
  `cost_X[0][n]` for each system.

Each comparison contributes two endpoint checks (separate and contiguous), each
checking both systems, for `52 × 2 = 104` checks. Any integer count disagreement
(including a stored `matches` disagreement) increments `jiwer_count_mismatches`
(kill condition K2). WER floats from the same JiWER `WordOutput` are retained in the
canonical report for transparency but are not the primary oracle.

## 6. Fixtures

- **40 generated comparisons** (`seed = 1729`, eight utterances each): a
  counter-mode SHA-256 PRNG chooses 2–5 word references from a 40-word vocabulary and
  cycles five construction patterns eight times each:
  1. A has one substitution; B has one cross-boundary last-token shift (separate:
     deletion + insertion = 2 errors; contiguous: exact = 0);
  2. A has one substitution; B has two independent shifts at separated boundaries;
  3. baseline tie: A has two substitutions and B has one shift gadget;
  4. control: A one substitution, B three substitutions spread out;
  5. opposite direction: B one substitution and A one shift gadget.
  These are synthetic mechanism demonstrations, not empirical ASR data.
- **12 hand-constructed gold fixtures**: four one-boundary reversals, four
  two-boundary reversals (two A→B, one B→A, plus distinct vocabulary/length variants)
  and four impossible reversals where a strict baseline winner cannot be overturned
  under any shared partition. Every fixture declares `expected_min_removals`
  (`1`, `2`, or `None`). `minimum_removal_errors` counts mismatches between observed
  DP minimum removals and declared expectations.
- **100-utterance scale fixture** (`at most eight words per utterance`): 4–7 word
  references, cross-boundary shifts at every fifth boundary, substitutions every
  seventh utterance, and occasional insertions. It is analyzed by the same interval
  precomputation and DP, without exhaustive enumeration (which is infeasible for
  `n=100`). Timing is measured around the full analysis and, when run via
  `experiments/run_experiment.py`, end-to-end subprocess wall time is recorded as
  `scale_seconds`; peak RSS is measured from `resource.getrusage(RUSAGE_SELF)` in the
  fresh scale subprocess.

## 7. Replay and gate recomputation

For every reported reversal (all 52 comparisons), the witness contains the removed
boundary list, contiguous blocks, integer edits for A and B, difference and winner.
During the experiment and again inside `experiments/check_gate.py`, the two systems are
rescored directly from normalized tokens under blocks derived from the witness removed
boundaries. Replay passes only if:

- A and B use the same shared partition (partition signatures equal and removed lists
  equal; any asymmetry increments `asymmetric_partitions`, kill condition K3);
- the replay winner is a strict winner (`edits_A != edits_B`);
- the replay winner equals the witness winner and is opposite the strict baseline
  winner;
- replay edits/difference/winner match the stored witness, and the removed-boundary
  count matches both the witness and `min_reversal_removed`.

Any replay failure, missing witness, witness with `D == 0`, or tie labelled reversal
is counted against S4/K4; any comparison reporting `min_reversal_removed` without a
witness (or a gold fixture expected to reverse without one) increments
`unwitnessed_min_reversals`. Ties across all enumerated partitions are also classified
again in `check_gate.py`; because classification returns `tie` whenever `D == 0`,
`tie_misclassifications` must remain zero.

`experiments/check_gate.py` reads only checked-in `canonical_report.json`,
`scale.json` and `run_manifest.json` and recomputes every criterion and kill condition
into `reports/gate.json`:

- S1: count generated comparisons (`40`), verify all have 8 utterances and 128
  per-mask differences (`partition_evaluations = 5120`), recompute exhaustive
  min/max per `k` from raw `diff_by_mask` and compare with stored DP extrema
  (`dp_extrema_mismatches`);
- S2: count gold fixtures (`12`), category counts (`4/4/4`), and mismatches between
  stored DP minimum removals and declared expectations (`minimum_removal_errors`);
- S3: count comparisons (`52`) and endpoint checks (`104`), compare stored our vs
  JiWER integer edits for both systems in both modes (`jiwer_count_mismatches`);
- S4: replay all reported reversals from stored normalized tokens and witnesses,
  recompute tie classifications from raw per-mask differences (`witness_replay_failures`,
  `tie_misclassifications`);
- S5: read measured scale seconds/RSS and fixture shape from `scale.json`, and verify
  `repeat_equal` by hashing the actual checked-in canonical report file against the two
  independent run hashes recorded in `run_manifest.json`.

Kill criteria K1–K4 map directly to these observations. Evidence files are validated
for schema and pinned versions; missing/malformed evidence raises
`GateEvidenceError`. `check_gate.py --check` additionally verifies that checked-in
`gate.json` and `findings.md` byte-match recomputation and that `gate_passed` is true.

## 8. Determinism and bounded resources

The canonical report is rendered with sorted JSON keys and contains no wall-clock or
RSS values. `experiments/run_experiment.py` builds it twice in fresh function calls and
hashes both serialized strings; `repeat_equal` is true only when the two byte strings
are identical and match the written file. The scale measurement runs in a fresh Python
subprocess so its peak RSS is isolated. Because wall-clock and RSS measurements vary
between machines and runs, `reports/scale.json` is a checked-in snapshot of the
generating run (used by `check_gate.py` for S5 observed values); the CI live job reruns
the complete experiment into `.runtime/ci_reports/`, asserts the current resource
thresholds and `gate_passed`, and compares the regenerated canonical report
byte-for-byte with the checked-in one. The canonical report, scale result digest, and
findings rendered from checked-in evidence are deterministic; only the measured
timing/RSS fields are inherently volatile.

## 9. Prior art and honest scope

- JiWER 4.0.0 provides standard/contiguous transformations, word alignment and
  integer error counts; this project uses it directly as the real oracle rather than
  assuming behavior from option names.
- MeetEval and the MeetEval paper cover several meeting-transcription WER variants,
  temporal constraints and multi-speaker evaluation.
- Hugging Face Evaluate's WER implementation exposes `concatenate_texts`; this project
  does not rely on that configuration surface and achieves segmentation only via the
  pinned JiWER transforms.
- Segmentation effects on WER are known; the bounded contribution claimed here is the
  exact paired-ranking shared-partition solver with minimum-removal witnesses and
  exhaustive/JiWER validation. A bounded search found no equivalent existing solver,
  but that is not a proof of novelty; an existing exact segmentation-sensitivity tool
  with equivalent witnesses would invalidate the wedge.
- Everything is synthetic and text-only: no audio, ASR models, weights, paid APIs,
  secrets, listeners/services, or empirical production WER claims. Only word-level
  Levenshtein WER under the single declared normalization policy and blocks up to 100
  utterances are supported exactly.
