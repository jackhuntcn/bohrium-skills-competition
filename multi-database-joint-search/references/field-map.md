# Cross-source field mapping

Canonical fields are defined in `../config/fields.json`. The table below is the
human-readable contract; `screen.py` implements common aliases and
`multi_search.py` applies field priorities.

| Canonical | Crossref | EuropePMC | PubMed / publisher / local | Normalization |
|---|---|---|---|---|
| `title` | `title[]` + `subtitle[]` | `title` | `title`, `citation_title`, local `title` | strip markup, NFKC, whitespace |
| `abstract` | `abstract` (JATS XML, often absent) | `abstractText` | `abstract`, `description`, PDF text | strip XML/HTML, keep verbatim spans for evidence |
| `full_text` | usually absent | `fullTextXML`/link | PDF text when supplied | extract with pdftotext/OCR; keep locator/page |
| `authors` | `author[] {given, family, name}` | `authorString`, `authorList` | `authors`, byline | given+family; EuropePMC comma/initial form split safely |
| `first_author` | first `author.family` | first parsed author | first author | casefold key for matching; display preserved |
| `year` | `published*`, `issued` date-parts | `pubYear`, `firstPublicationDate` | `year`, `date`, citation date | prefer published year; keep `published_date` separately |
| `published_date` | `published-print/online/other` | `firstPublicationDate` | publisher date | YYYY / YYYY-MM / YYYY-MM-DD |
| `venue` | `container-title[]` | `journalInfo.journal.title` | `journal`, `container`, byline venue | strip markup; journal abbreviation separately |
| `journal_abbr` | `short-container-title[]` | `journalInfo.journal.isoabbrev` | abbreviation fields | do not expand an abbreviation by guessing |
| `volume` / `issue` / `pages` | `volume`, `issue`, `page` | journalInfo volume/issue/pages | publisher fields | keep as supplied; `pages` may be an article number |
| `publisher` | `publisher` | journal/publisher if supplied | publisher/byline | separate from venue |
| `doi` | `DOI` | `doi` | `doi`, DOI link | lowercase, strip `https://doi.org/` and `doi:` prefixes |
| `pmid` | often absent | `pmid`, `id` when source=MED | PubMed ID | digits only in the canonical value; preserve raw in variants |
| `pmcid` | usually absent | `pmcid` | PMC link | `PMC` + digits |
| `trial_ids` | registry IDs in DOI/title/abstract/text | registry IDs in text | trial pages | NCT/ISRCTN/ChiCTR/ACTRN/EudraCT/DRKS/UMIN patterns |
| `publication_type` | `type` | `pubType` | `type`, PDF type | normalize journal-article/preprint/review/protocol/comment |
| `language` | `language[]` | `language`/`inEPMC` context | language field | ISO-like display as supplied |
| `keywords` | `subject[]`, `keyword[]` | keywordList / mesh | local keywords | list; strip markup |
| `references` | `reference[]` | `referenceList.reference[]` | reference section / local list | parse DOI/title/author/year/venue; dedupe by DOI/title |
| `source_system` | inferred from shape/file | inferred from shape/file | explicit source/PDF/local import | Crossref / EuropePMC / PubMed / Publisher / LocalImport / Unknown |

## Missing vs unknown

- `missing`: field absent in the supplied record.
- `unknown`: cannot be determined from supplied material.
- `not_applicable`: field does not apply (e.g. volume for a thesis).

Never backfill `missing` with a similar record's value without recording it as a
merge decision. `coverage.fields` reports merged completeness; `gaps` lists
systematically uncovered fields.

## Field priorities

Defaults live in `config/fields.json`. The union keeps every distinct value in
`all_values`; the chosen `canonical_value` follows source priority, then the
cluster canonical record, then completeness. A field-level conflict is emitted
whenever distinct normalized values disagree materially (abstracts use token
Jaccard < 0.4 as divergence).
