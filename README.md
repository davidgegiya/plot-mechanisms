# Plot Mechanisms

A searchable library of plot turns, connections between stories, and the methods used to find them.

Search for a dramatic situation, compare how it plays out in different books, and inspect the source passages where available. The atlas is an optional browser for the same records; the data and query code also work on their own.

The current atlas code adds author and work directories, links to supporting authorship records where the dataset provides them, and keeps the bundled public sample compatible.

## Try it with 20 books

Run these commands from the repository root with Python 3.12:

    python3.12 -m venv .venv
    .venv/bin/python -m pip install -r requirements-atlas.txt
    .venv/bin/python reading_search.py "marriage proposal" --db sample/narrative-readings.sqlite3 --limit 5

The sample ships with the repository. No full dataset or model download is needed for keyword search.

To inspect the same data in a browser:

    .venv/bin/python atlas_server.py --db sample/narrative-readings.sqlite3

Open http://127.0.0.1:8743. Example pairs: [an automated match](http://127.0.0.1:8743/api/pair?left=86&right=2133) and [an editorial link](http://127.0.0.1:8743/api/pair?left=2134&right=5313). The sample retains the original reading IDs and source attribution.

## How connections are built

- A reading describes a plot turn and its setup, pivotal action, and payoff. The accompanying source records identify the exact normalized text and the excerpts that support the reading.
- Keyword retrieval uses SQLite FTS5. Optional semantic retrieval compares E5 embeddings; proximity retrieves candidates, not proof of a shared mechanism.
- The atlas pairs turns across works using normalized actions and evidence alignment. [Pivot matching](atlas_pivots.py) and [alignment](atlas_alignment.py) contain the rules. Some links are explicitly editorial, and the API distinguishes them from automated matches. These links are interpretations, not a claim that two stories are identical.

## Download the dataset

| Public release | Works with at least one plot-turn reading | Plot-turn readings |
| --- | ---: | ---: |
| [v0.2.2 · alternative evidence](https://github.com/davidgegiya/plot-mechanisms/releases/tag/v0.2.2) | 10,000 | 60,284 |
| [v0.2.1 · edition-reviewed excerpts](https://github.com/davidgegiya/plot-mechanisms/releases/tag/v0.2.1) | 10,000 | 60,284 |
| [v0.2.0: expanded SQLite corpus](https://github.com/davidgegiya/plot-mechanisms/releases/tag/v0.2.0) | 10,000 | 60,284 |
| [v0.1.0: initial SQLite corpus](https://github.com/davidgegiya/plot-mechanisms/releases/tag/v0.1.0) | 990 | 5,284 |

Version 0.2.2 adds passages from alternative editions to corroborate existing readings previously distributed as analysis only. The release summary gives the final counts. [Release summary](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.2/ALTERNATIVE-EVIDENCE.md) · [Reading decisions](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.2/alternative-evidence-review.jsonl) · [Edition registry](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.2/alternative-editions.jsonl).

In v0.2.1, 59,045 readings include excerpts for the setup, pivotal action and payoff. The other 1,239 retain searchable analysis. The [edition review](https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.1/evidence-rights-review.jsonl) lists all 139 source versions reviewed for this update, including the original authors, translators or summary editors where identified and the basis for each decision. The earlier releases and the bundled 20-work sample are also available.

### Use the public dataset

Unpack the public archive at the project root and run the same commands with data/narrative-readings.sqlite3 instead of the sample path. To enable semantic search, install requirements-search.txt, run scripts/fetch_e5.py, and pass --semantic to reading_search.py. The optional model is fetched from its provider, with a pinned digest.

The exported corpus and the retrieval and comparison code are included; the local book-ingestion and annotation workflow is not part of this release.

## Licenses

MIT applies to the project's code. The included sample and the downloadable corpus contain source material under separate terms. See [DATASET.md](DATASET.md) and each source's attribution record. Do not treat the data as MIT-licensed.
