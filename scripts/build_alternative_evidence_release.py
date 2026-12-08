"""Build v0.2.2 from v0.2.1 and an independently checked alternate-edition review."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import zlib

from build_evidence_release import PHASES, check, encoded, sha, write_jsonl

BASE_SHA = "c05c9f64d882768f195f2edc4a904eb767ee7da3f14bba29487cadd3a5b88005"
TAG = "v0.2.2"


def load(path):
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def url(value):
    parsed = urlsplit(value)
    return parsed.scheme in ("https", "http") and bool(parsed.hostname)


def add_sources(db, sources, text_dir):
    texts = {}
    for s in sources:
        sid, digest = s["source_id"], s["source_hash"]
        check(
            sid not in texts and sid.startswith("alt:"),
            "Duplicate or invalid alternate edition",
        )
        check(
            s["kind"] in ("original", "synopsis")
            and s["language"]
            and s["edition"]
            and s["normalization"],
            "Incomplete edition",
        )
        check(
            url(s["url"]) and s["rights_urls"] and all(map(url, s["rights_urls"])),
            "Missing bibliography",
        )
        check(s["basis"] and s["creators"] and s["license"], "Incomplete credit")
        path = text_dir / (digest + ".txt")
        check(len(digest) == 64 and sha(path) == digest, "Wrong normalized edition")
        texts[sid] = path.read_bytes().decode("utf-8")
        book = db.execute(
            """SELECT b.title,s.author FROM book_catalog b JOIN reading_sources s
                             USING (work_id,source_id,source_hash) WHERE b.work_id=?""",
            (s["work_id"],),
        ).fetchone()
        check(book, "Unknown work")
        db.execute(
            "INSERT INTO reading_sources (source_id,work_id,title,author,kind,url,source_hash,priority) VALUES(?,?,?,?,?,?,?,?)",
            (sid, s["work_id"], book[0], book[1], s["kind"], s["url"], digest, 0),
        )
        credit = dict(
            source_id=sid,
            source_title=s["title"],
            source_url=s["url"],
            creators=s["creators"],
            collection=s["edition"],
            collection_url=s.get("edition_url"),
            license=s["license"],
            license_url=s.get("license_url"),
            language=s["language"],
            revision=s.get("revision"),
            rights_evidence_urls=s["rights_urls"],
            release_rights_basis=s["basis"],
            source_role="corroborating_edition",
            normalization=s["normalization"],
            excerpt_changes="Selected passages from the alternative edition, quoted in its language. Character offsets refer to the identified normalized text.",
        )
        db.execute(
            "INSERT INTO source_attribution VALUES(?,?,?)",
            (sid, digest, encoded(credit)),
        )
    return texts


def update_readings(db, reviews, sources, texts):
    editions = {s["source_id"]: s for s in sources}
    pending = {
        r[0]: r[1]
        for r in db.execute("""SELECT a.id,a.work_id FROM narrative_arcs a JOIN reading_sources s
                                               USING(source_id,source_hash) WHERE s.kind='analysis_only'""")
    }
    check(
        len(pending) == 1239
        and len(reviews) == len(pending)
        and {r["reading_id"] for r in reviews} == pending.keys(),
        "Incomplete baseline cohort",
    )
    used = Counter()
    for review in reviews:
        rid = review["reading_id"]
        check(
            review["work_id"] == pending[rid]
            and review["reason"].strip()
            and review["status"] in ("matched", "unmatched"),
            "Invalid disposition",
        )
        check(
            review["candidates"] and all(map(url, review["candidates"])),
            "Missing candidate or search reference",
        )
        payload = json.loads(
            zlib.decompress(
                db.execute(
                    "SELECT payload FROM narrative_arcs WHERE id=?", (rid,)
                ).fetchone()[0]
            )
        )
        check(
            review["reading"]
            == {k: payload[k] for k in ("before_en", "mechanism", "stake_en")},
            f"Review describes a different reading: {rid}",
        )
        if review["status"] == "unmatched":
            check(
                "evidence" not in review and "source_id" not in review,
                "Evidence attached to unmatched row",
            )
            continue
        sid = review["source_id"]
        source = editions[sid]
        check(
            (source["work_id"], source["source_hash"])
            == (review["work_id"], review["source_hash"]),
            "Edition does not match the work",
        )
        check(set(review["evidence"]) == set(PHASES), "Incomplete phases")
        evidence = {}
        for phase in PHASES:
            units = []
            for item in review["evidence"][phase]:
                start, end, t = item["start"], item["end"], item["text"]
                check(
                    0 <= start < end <= len(texts[sid])
                    and texts[sid][start:end] == t
                    and t.strip(),
                    f"Bad source span: {rid}/{phase}",
                )
                units.append(
                    dict(
                        id=start + 1,
                        start=start,
                        end=end,
                        text=t,
                        chapter=item.get("chapter"),
                    )
                )
            check(
                units and len(units) == len({(u["start"], u["end"]) for u in units}),
                "Missing or repeated phase evidence",
            )
            evidence[phase] = units
        check(
            payload.pop("evidence_status") == "not_distributed"
            and not any(payload["source_evidence"].values()),
            "Reading already had evidence",
        )
        payload["source_evidence"] = evidence
        payload["source_unit_ids"] = {
            k: [u["id"] for u in v] for k, v in evidence.items()
        }
        payload["reading_scope"] = (
            "Existing plot-turn interpretation, subsequently checked against the cited alternative edition."
        )
        payload["provenance"] = dict(
            method="Existing project analysis with a later comparison to an alternative edition.",
            evidence_role="corroborating_edition",
            comparison=review["reason"],
            original_evidence_source_id=review["prior_source_id"],
            original_evidence_source_hash=review["prior_source_hash"],
        )
        db.execute(
            "UPDATE narrative_arcs SET source_id=?,source_hash=?,payload=? WHERE id=?",
            (sid, source["source_hash"], zlib.compress(encoded(payload).encode()), rid),
        )
        used[sid] += 1
    check(set(used) == set(editions), "Uncited or unknown replacement edition")
    return sum(used.values())


def references(db):
    # Give a book with an exhausted placeholder a source actually used by its readings.
    for (
        wid,
        sid,
    ) in db.execute("""SELECT b.work_id,b.source_id FROM book_catalog b JOIN reading_sources s
                                 USING(source_id,source_hash) WHERE s.kind='analysis_only'
                                 AND NOT EXISTS(SELECT 1 FROM narrative_arcs a WHERE a.source_id=b.source_id)""").fetchall():
        source = db.execute(
            """SELECT source_id,source_hash FROM narrative_arcs WHERE work_id=?
                               GROUP BY source_id,source_hash ORDER BY count(*) DESC,source_id LIMIT 1""",
            (wid,),
        ).fetchone()
        db.execute(
            "UPDATE book_catalog SET source_id=?,source_hash=? WHERE work_id=?",
            (*source, wid),
        )
    db.execute("""DELETE FROM reading_sources WHERE kind='analysis_only' AND source_id NOT IN
                  (SELECT source_id FROM book_catalog UNION SELECT source_id FROM narrative_arcs)""")
    bridges = []
    for a, b, raw in db.execute(
        "SELECT a,b,record FROM curated_links ORDER BY a,b"
    ).fetchall():
        bridge = json.loads(raw)
        missing = False
        for side, rid in (("a", a), ("b", b)):
            wid, sid, kind = db.execute(
                """SELECT a.work_id,a.source_id,s.kind FROM narrative_arcs a JOIN reading_sources s
                                       USING(source_id,source_hash) WHERE a.id=?""",
                (rid,),
            ).fetchone()
            check(wid == bridge["expected"][side]["work_id"], "Wrong curated link")
            missing |= kind == "analysis_only"
            bridge["expected"][side]["source_id"] = sid
        if missing:
            bridge["evidence_status"] = "one_or_more_endpoints_analysis_only"
        else:
            bridge.pop("evidence_status", None)
        db.execute(
            "UPDATE curated_links SET record=? WHERE a=? AND b=?",
            (encoded(bridge), a, b),
        )
        bridges.append(bridge)
    return bridges


def write_work_table(path, db, reviews):
    totals = Counter(r["work_id"] for r in reviews)
    matches = Counter(r["work_id"] for r in reviews if r["status"] == "matched")
    titles = [
        (title, wid)
        for wid, title in db.execute("SELECT work_id,title FROM book_catalog")
        if wid in totals
    ]
    check(len(titles) == len(totals), "Missing catalog title")
    lines = [
        "# Alternative evidence by work · v0.2.2",
        "",
        "The review covers every plot-turn reading that lacked public passages in v0.2.1. "
        "A restored reading has source passages for its setup, pivot and payoff in an independently identified edition. "
        "A reading stays open when the editions examined could not substantiate the full claim with publishable passages.",
        "",
        "| Work (catalog title) | Reviewed | Restored | Still open |",
        "| --- | ---: | ---: | ---: |",
    ]
    for title, wid in sorted(titles, key=lambda item: item[0].casefold()):
        title = title.replace("|", r"\|").replace("\n", " ")
        lines.append(
            f"| {title} | {totals[wid]} | {matches[wid]} | {totals[wid] - matches[wid]} |"
        )
    lines += [
        f"| **Total** | **{len(reviews)}** | **{sum(matches.values())}** | **{len(reviews) - sum(matches.values())}** |",
        "",
        "The archive contains the full reading-by-reading decisions in "
        "`data/alternative-evidence-review.jsonl` and the edition-level attribution in "
        "`data/alternative-editions.jsonl`. Both files are also available as separate "
        "[release downloads](https://github.com/davidgegiya/plot-mechanisms/releases/tag/v0.2.2).",
    ]
    lines.extend(
        [
            "",
            "## Confirmed plot turns",
            "",
            "Reading IDs correspond to the public SQLite database. The entries below give the edition comparison for each restored reading.",
        ]
    )
    for title, wid in sorted(titles, key=lambda item: item[0].casefold()):
        if not matches[wid]:
            continue
        lines.extend(
            [
                "",
                f"### {title}",
                "",
                "<details>",
                f"<summary>{matches[wid]} confirmed readings</summary>",
                "",
            ]
        )
        for r in reviews:
            if r["work_id"] == wid and r["status"] == "matched":
                lines.append(f"- **#{r['reading_id']}** — {r['reason']}")
        lines.extend(["", "</details>"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build(base, reviews_path, sources_path, text_dir, destination):
    check(sha(base) == BASE_SHA, "Expected the published v0.2.1 ZIP")
    reviews, sources = load(reviews_path), load(sources_path)
    destination.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=destination) as folder:
        root = Path(folder)
        with ZipFile(base) as archive:
            archive.extractall(root)
        data = root / "data"
        manifest = json.loads((root / "dataset-manifest.json").read_text())
        prior = {
            r["source_id"]: r
            for r in load(data / "evidence-rights-review.jsonl")
            if r["decision"] == "hold"
        }
        origins = Counter(
            (r["prior_source_id"], r["prior_source_hash"], r["work_id"])
            for r in reviews
        )
        check(
            origins
            == {
                (k, r["source_hash"], r["work_id"]): r["readings"]
                for k, r in prior.items()
            },
            "Incorrect cohort of held editions",
        )
        with closing(sqlite3.connect(data / "narrative-readings.sqlite3")) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                texts = add_sources(db, sources, text_dir)
                restored = update_readings(db, reviews, sources, texts)
                bridges = references(db)
                db.execute(
                    "UPDATE narrative_meta SET value=? WHERE key='public_evidence_policy'",
                    (
                        "v0.2.2: edition rights and alternative-evidence review; see DATASET.md",
                    ),
                )
            db.execute("VACUUM")
            check(
                db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                and not db.execute("PRAGMA foreign_key_check").fetchone(),
                "Invalid SQLite",
            )
            credits = [
                dict(json.loads(rec), source_sha256=digest)
                for digest, rec in db.execute(
                    "SELECT source_hash,record FROM source_attribution ORDER BY source_id"
                )
            ]
            write_work_table(root / "ALTERNATIVE-EVIDENCE.md", db, reviews)
        write_jsonl(data / "attribution.jsonl", credits)
        write_jsonl(data / "alternative-evidence-review.jsonl", reviews)
        write_jsonl(data / "alternative-editions.jsonl", sources)
        (data / "curated.json").write_text(encoded(bridges) + "\n")
        held = 1239 - restored
        counts = dict(
            works=10000,
            plot_turns=60284,
            turns_with_cited_sources=59045 + restored,
            analysis_only_turns=held,
            previously_cited_readings=59045,
            reviewed_analysis_only_readings=1239,
            alternative_evidence_readings=restored,
            alternative_editions=len(sources),
            works_with_alternative_evidence=len({s["work_id"] for s in sources}),
            attributed_sources=len(credits),
            editorial_links=len(bridges),
        )
        documentation = f"""# Plot Mechanisms v0.2.2 · alternative evidence

This edition retains 60,284 plot-turn readings across 10,000 works. It adds alternative public-domain evidence for {restored:,} of the 1,239 readings distributed without quotations in v0.2.1. In all, {59045 + restored:,} readings now have source passages and {held:,} remain analysis-only.

The new quotations corroborate existing interpretations. Each match preserves the original reading ID, setup, mechanism and stakes. Each of its three phases has one or more exact passages from the named alternative edition, in that edition’s language. The reading review identifies the withheld original source and the newly cited source separately. The original edition remains subject to the earlier rights decision.

- `data/alternative-evidence-review.jsonl` records all 1,239 decisions, sources sought, and reasons. Matched entries also give the three sets of passages and their character offsets. Unmatched means the sources examined did not establish all three phases under the edition and rights criteria used for this release.
- `data/alternative-editions.jsonl` gives the edition, language, credits, source locator, normalized-text digest and territorial rights basis for each newly cited source. Offset ranges are zero-based, start inclusive and end exclusive, in Unicode characters. The source text’s SHA-256 is computed over normalized UTF-8. Source files can be checked independently; the archive distributes selected passages.
- `data/attribution.jsonl` and SQLite table `source_attribution` contain the edition-level credit. Join with `narrative_arcs` on both `source_id` and `source_hash`. The new records identify their role as `corroborating_edition`. Existing CC BY-SA terms, note credits and the previous source review continue to apply to their own material. The repository MIT license covers code.
- Keyword-search entries, semantic vectors, authorship, and existing plot-turn analyses are retained from v0.2.1.
- `ALTERNATIVE-EVIDENCE.md` lists the number reviewed, restored and still open for each of the 21 works.
"""
        old = (root / "DATASET.md").read_text()
        (root / "DATASET.md").write_text(
            documentation + "\n## Previous edition’s source review\n\n" + old
        )
        files = sorted(
            x
            for x in root.rglob("*")
            if x.is_file() and x.name != "dataset-manifest.json"
        )
        manifest.update(
            release=TAG,
            edition="Alternative public-domain evidence",
            basis="Published v0.2.1",
            base_archive_sha256=BASE_SHA,
            counts=counts,
            files={f.relative_to(root).as_posix(): sha(f) for f in files},
        )
        (root / "dataset-manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n"
        )
        archive = root / f"plot-mechanisms-data-{TAG}.zip"
        with ZipFile(archive, "w", ZIP_DEFLATED) as z:
            for f in [*files, root / "dataset-manifest.json"]:
                info = ZipInfo(f.relative_to(root).as_posix(), (2026, 12, 8, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                with f.open("rb") as src, z.open(info, "w") as dest:
                    shutil.copyfileobj(src, dest, 1024 * 1024)
        assets = [
            archive,
            root / "ALTERNATIVE-EVIDENCE.md",
            data / "alternative-evidence-review.jsonl",
            data / "alternative-editions.jsonl",
            root / "dataset-manifest.json",
        ]
        sums = root / f"SHA256SUMS-{TAG}.txt"
        sums.write_text("".join(f"{sha(f)}  {f.name}\n" for f in assets))
        for f in [*assets, sums]:
            f.replace(destination / f.name)
        print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "reviews", "sources", "text-dir", "destination"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    build(args.base, args.reviews, args.sources, args.text_dir, args.destination)
