# Synthetic case study: Crossref + EuropePMC duplicate union

> All records in this note are fictitious benchmark fixtures. They are not real
> papers and not organizer cases.

## Input shape

One synthetic study is supplied twice:

- Crossref-like row: DOI `10.9999/example.1`, structured authors, `published`
  date-parts, JATS abstract, and one reference.
- EuropePMC-like row: same DOI, PMID/PMCID, `authorString`, nested
  `journalInfo.journal.title`, `pubYear`, and a cleaner abstract.

Two traps are added:

- a mouse-model row whose title contains the same keywords;
- a local row with no abstract.

## What the skill does

1. **Inventory** — Crossref and EuropePMC query specs are recorded separately;
   the local row is a third source record, not a fourth database claim.
2. **Normalize** — Crossref `title[]` becomes one title; EuropePMC
   `authorString` is split into author names; JATS tags are stripped from the
   Crossref abstract; `journalInfo` becomes venue + abbreviation.
3. **Cluster** — shared DOI merges the two rows into one work. The mouse row and
   the local no-abstract row stay separate.
4. **Merge fields** — DOI comes from both; PMID/PMCID from EuropePMC; the
   abstract uses publisher/EuropePMC priority; the canonical record remains
   visible with all variants. Field provenance points to both source records.
5. **Reference graph** — the Crossref reference becomes one external node; no
   live expansion is claimed.
6. **Coverage** — Crossref contributed 2 rows, EuropePMC 2 rows, local import 1;
   the merged work reports both DOI and PMID coverage. The local missing
   abstract is a gap, not a reason to delete the record.

## What a reviewer can check

Every work answers:
- which source records formed it (`record_ids`, `source_record_ids`);
- which duplicate rule fired (`dedup_reasons`, `duplicate_type`);
- which record supplied each field (`field_provenance`);
- which values disagreed (`all_values`, `conflicting_fields`);
- which references were supplied and matched internally or externally.

## Lesson

Concatenating source responses would count the same study twice and lose the
PMID/PMCID and abstract information that only one source carried. Identity
resolution plus field-level provenance is the deliverable; a merged list alone
is not enough.
