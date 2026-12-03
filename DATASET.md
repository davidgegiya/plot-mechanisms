# Plot Mechanisms plot-turn dataset

The versioned ZIP contains a SQLite database of plot-turn interpretations and cited English Wikipedia excerpts. It records bibliographic entries independently of the number of accepted readings. See `dataset-manifest.json` for the exact counts, schema version, and SHA-256 digests.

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
