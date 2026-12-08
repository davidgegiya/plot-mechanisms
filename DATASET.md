# Plot Mechanisms plot-turn dataset

## Current dataset · v0.2.2

The [v0.2.2 archive](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.2/plot-mechanisms-data-v0.2.2.zip) retains 60,284 readings across 10,000 works. It reassesses readings distributed as analysis only in v0.2.1. Where another edition supports the setup, pivotal action and payoff, the release includes exact excerpts from that edition in its own language. The reading ID and interpretation are preserved. The original edition retains its earlier rights decision. The release summary gives the final counts. [Release summary](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.2/ALTERNATIVE-EVIDENCE.md) · [Reading decisions](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.2/alternative-evidence-review.jsonl) · [Edition registry](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.2/alternative-editions.jsonl).

The review records decisions by reading, including the comparison rationale and character offsets for matched passages. The edition registry records the source locator, language, credits and rights basis. Its SHA-256 digests cover normalized UTF-8 source text. Offsets are zero-based and end-exclusive in Unicode characters. In SQLite, join `narrative_arcs` with `source_attribution` on both `source_id` and `source_hash`. The reading payload sets `provenance.evidence_role` to `corroborating_edition` and stores the comparison rationale in `provenance.comparison`.

## Previous dataset · v0.2.1

The [v0.2.1 archive](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.1/plot-mechanisms-data-v0.2.1.zip) contains 60,284 readings across 10,000 works. It restores evidence for 7,811 readings that were distributed with empty evidence arrays in v0.2.0. The public database now includes source passages for 59,045 readings. The remaining 1,239 have searchable analysis and empty evidence arrays.

The [edition review](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.1/evidence-rights-review.jsonl) records 139 source versions, each identified by source ID and SHA-256 of the normalized text. It includes the publication decision, number of affected readings, creator roles, the reason and supporting links. The 116 editions restored include historical primary texts and translations, unsigned historical summaries, and the project's English factual notes on Bulgakov. Sources with unresolved translation or editorial rights and sources with a relevant unexpired term retain their analyses. The review documents the territories and editions considered. Reuse in a particular jurisdiction depends on its applicable law.

Look up a reading's source by joining `narrative_arcs` and `source_attribution` on both `source_id` and `source_hash`. The JSON record identifies the edition, creators, relevant rights statement, source URL and excerpt modifications. For an attributed section such as S. Stepniak’s introduction to *Rudin*, `reading_credits` adds the section credit keyed by reading ID. The same credits are available in `data/attribution.jsonl` in the archive. The [English note excerpts](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.1/project-note-excerpts.jsonl) identify the project as author of the wording and cite the Russian edition as a bibliographic reference. Rights in Standard Ebooks’ digital contributions are recorded separately from rights in the source text and its translation.

The 51,234 prior records with CC BY-SA excerpts retain their source terms. The SQLite keyword index and the semantic embeddings match v0.2.0. For the 9,050 readings previously released without evidence, these indexes continue to represent the published analysis. This edition adds evidence for inspection and citation. It does not add whole-book coverage records.

## Earlier releases

[v0.2.0](https://github.com/davidgegiya/plot-mechanisms/releases/tag/v0.2.0) includes 60,284 plot-turn readings across 10,000 works. See the archive's own `DATASET.md` and `dataset-manifest.json` for its exact counts, terms and SHA-256 digests. It contains two types of reading:

- 51,234 readings retain excerpts and per-source credits under CC BY-SA. Follow each source record's attribution and ShareAlike terms.
- 9,050 readings retain the analysis but omit the original excerpts. Their evidence arrays are empty, and `kind=analysis_only` denotes a catalogue placeholder, not a replacement source or a license grant. Their semantic vectors use only the retained setup and mechanism.

The schema and attribution notes below describe [v0.1.0](https://github.com/davidgegiya/plot-mechanisms/releases/tag/v0.1.0) and the bundled sample. A bibliographic entry is not itself a plot-turn reading.

- `data/narrative-readings.sqlite3` holds works and source versions in `reading_sources`, accepted annotations in `narrative_arcs`, a generated `narrative_fts` index, and the per-source rights records in `source_attribution`. Join rights on **both** `source_id` and `source_hash`. The latter is SHA-256 of the normalized source text.
- Each `narrative_arcs.payload` is zlib-compressed UTF-8 JSON. Its `source_evidence` groups excerpts by setup, pivot and payoff. The character offsets `start` (inclusive) and `end` (exclusive) are relative to the normalized source identified by the hash. `before_en`, `mechanism`, `stake_en` and editorial notes describe the reading. They are separate from the excerpts. The `vector` is an E5 embedding (384 little-endian float16 values) of the indexed reading.
- `data/attribution.jsonl` contains the same rights records for use outside SQLite. `data/curated.json` contains editor-selected links whose endpoints are both present in this release.

## Attribution and terms of reuse

Textual excerpts and source-dependent adaptations are distributed under the applicable license in the source record. Preserve the title, creator credit, source link, license and modification notice when redistributing. Share adaptations under the applicable ShareAlike terms. `source_url` can link to the article history for contributor names. `revision` is populated when the imported record supplies a Wikipedia revision. The source hash identifies the exact normalized input even when its historical revision is unavailable.

| Collection | Attribution and license |
| --- | --- |
| [CMU Book Summary Dataset](https://www.cs.cmu.edu/~dbamman/booksummaries.html) | English Wikipedia contributors, compiled by David Bamman and Noah A. Smith. [CC BY-SA 3.0 United States](https://creativecommons.org/licenses/by-sa/3.0/us/legalcode). |
| [Tell Me Again! v1](https://github.com/uhh-lt/tell-me-again#license) | English Wikipedia contributors, collected by Hans Ole Hatzel and Chris Biemann. [CC BY-SA 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/legalcode). Only original English summaries were used. |
| [English Wikipedia](https://foundation.wikimedia.org/wiki/Terms_of_Use#7._Licensing_of_Content) | English Wikipedia contributors. [CC BY-SA 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/legalcode). |

Normalization can change whitespace and decode source markup. The export selects evidence fragments, checks each excerpt against the hashed source text and rebuilds the search index. This edition limits the evidence corpus to identified CC-licensed Wikipedia plot summaries. The exporter omits full texts, editions with US-only public-domain evidence, sources with unresolved terms, drafts, model weights and internal logs. The licenses cover the supplied source material within the licensors' rights. Rights in the underlying novels, their translations and any separately credited embedded material are separate.

Readings may originate in a single analysis or in reconciliation. Their status and reduced review provenance are retained. The release does not independently verify every interpretation or cover every scene in a work.
