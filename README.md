# Plot Mechanisms

A searchable library of plot turns, connections between stories, and the methods used to find them.

Search for a dramatic situation, compare how it plays out in different books, and inspect the source passages behind each result. The atlas is an optional browser for the same records; the data and query code also work on their own.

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

## Corpus status

| Snapshot | Works with at least one plot-turn reading | Plot-turn readings | Availability |
| --- | ---: | ---: | --- |
| Working snapshot, 2026-12-06 | 10,000 | 60,284 | Not yet publicly released |
| Public release, v0.1.0 | 990 | 5,284 | [Download the SQLite archive](https://github.com/davidgegiya/plot-mechanisms/releases/tag/v0.1.0) |

The working snapshot draws on 10,824 source records. Automated checks verified that 484,561 cited fragments match their recorded positions in the source texts. An authorship review resolved credits for 453 of 464 reviewed works, confirmed that nine are anonymous and left two unresolved or disputed. These checks do not validate every interpretation. A source-by-source redistribution review is still needed before the expanded snapshot can replace the public download.

The public release also includes 9,963 bibliographic records. A catalogue entry is not the same as a work with an accepted reading.

### Use the public dataset

Unpack the public archive at the project root and run the same commands with data/narrative-readings.sqlite3 instead of the sample path. To enable semantic search, install requirements-search.txt, run scripts/fetch_e5.py, and pass --semantic to reading_search.py. The optional model is fetched from its provider, with a pinned digest.

The exported corpus and the retrieval and comparison code are included; the local book-ingestion and annotation workflow is not part of this release.

## Licenses

MIT applies to the project's code. The included sample and the downloadable corpus contain source material under separate terms. See [DATASET.md](DATASET.md) and each source's attribution record. Do not treat the data as MIT-licensed.
