# Synthetic case study: from a keyword list to an auditable shortlist

> All records in this note are fictitious benchmark fixtures. They are not real
> papers and not organizer cases. The purpose is to show the decision chain,
> not to claim scientific findings.

## Case

Research question: *In adults with condition Z, does intervention X reduce
outcome Y compared with usual care?*

Eligibility:
- I1 adults with condition Z;
- I2 randomized controlled trial of X versus usual care;
- I3 reports outcome Y;
- E1 pediatric/animal population;
- E2 not a primary randomized study.

Candidate list: eight synthetic records, including a published trial, its
preprint, a duplicate export, a mouse study, a review, a record with no abstract,
an indirect-outcome study, and an off-topic trial.

## Step 1: identity before relevance

| Record | Identity decision |
|---|---|
| B1-01 published trial | canonical record |
| B1-02 `Preprint:` copy | merged into B1-01 (same title/author/year, version prefix stripped) |
| B1-03 duplicate export | merged into B1-01 (shared DOI) |
| B1-04 mouse study | separate; title contains X/Y/Z but the abstract is animal |
| B1-05 review | separate; background layer |
| B1-06 missing abstract | separate; pending |
| B1-07 outcome W | separate; indirect/partial evidence |
| B1-08 off-topic | separate; excluded |

The audit trail keeps all four IDs for the merged study: `B1-01`, `B1-02`,
`B1-03` and the duplicate export record. Ranking counts one study, not three
papers.

## Step 2: criterion-level judgments

For the merged B1-01 cluster:
- I1 matched: "420 adults with condition Z";
- I2 matched: "randomized ... to intervention X or usual care";
- I3 matched: "outcome Y improved by 18% (95% CI 9-27)";
- E1/E2 clear.

Label: `core`, decision `keep`, relevance class `direct`, evidence role
`core_evidence`. Evidence quotes are verbatim abstract spans. The preprint and
duplicate copy are merged, not counted twice.

For B1-04:
- I2 might look matched from the title ("intervention X", "outcome Y");
- the abstract says "Mice with condition Z received intervention X";
- I1 is violated by the animal population; E1 is triggered.

Label: `exclude`, with the animal trap and the violated criterion in the
rationale. This is the main failure mode of a title-only baseline.

## Step 3: ranking and review

The ranked list starts with the merged B1-01 cluster. The review queue contains
the missing-abstract record (needs the abstract), the indirect-outcome record
(outcome Y not measured), and any record with a material conflict. The exact
`top_k` and the expanded boundary tie group are reported separately.

## Step 4: conflicts and honesty

If two copies of the same DOI disagree (for example, one says the association
was protective and the other says null), the cluster keeps the published record
as canonical but adds an `abstract_conflict` with a review question. If two
different studies share the same title, the skill flags
`same_title_different_study` instead of silently merging them. If a record is
retracted, the retraction text triggers an exclusion trap.

Auto-filled judgments are marked `provisional`/`auto_generated`, listed in
`auto_filled`, and force `status: partial`. The auto fallback is a safety net,
not a substitute for the Agent's semantic judgment.

## What the synthetic benchmark shows

`scripts/evaluate.py` compares a naive title-keyword baseline with the skill on
three synthetic cases. In the current run, the baseline's mean P@k is 0.222 and
its mean key-paper rank is 3.667; the skill reaches mean P@k 0.417, recall@k
1.000, and key-paper rank 1.000. The no-dedup ablation shows duplicate extras in
the top-k. These are synthetic numbers, not official organizer results.

## Lessons

1. Deduplicate before counting; versions are not independent evidence.
2. A title match is a hypothesis; the abstract decides population, design and
   outcome.
3. Missing metadata is an honest `pending`, not an excuse to exclude.
4. Conflicts deserve a one-line question, not a silently chosen side.
5. A deterministic, transparent score is easier to audit than a plausible-
   looking order.
