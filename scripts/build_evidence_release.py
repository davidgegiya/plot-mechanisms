"""Build the v0.2.1 evidence addendum from v0.2.0, a verified working snapshot and the edition review."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import zlib


TAG = "v0.2.1"
BASE_HASH = "740f48a8ce5d039846108e117c06abaee4a80ec2363c912268df1dc0aabcf3b4"
NOTE_URL = "https://github.com/davidgegiya/plot-mechanisms/releases/download/v0.2.1/project-note-excerpts.jsonl"
PHASES = ("setup", "pivot", "payoff")


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def write_jsonl(path, records):
    with path.open("w", encoding="utf-8") as out:
        for record in records:
            out.write(encoded(record) + "\n")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def copy_evidence(public, private, omitted):
    current = json.loads(zlib.decompress(public))
    original = json.loads(zlib.decompress(private))
    check(
        current.get("evidence_status") == "not_distributed",
        "Expected an analysis-only reading",
    )
    evidence = {}
    for phase in PHASES:
        units = original["source_evidence"][phase]
        removed = {u for group, u in omitted if group == phase}
        check(
            removed <= {item["id"] for item in units},
            "No matching source unit for exclusion",
        )
        evidence[phase] = [item for item in units if item["id"] not in removed]
        check(
            not current["source_evidence"][phase] and evidence[phase],
            "Invalid evidence transition",
        )
    current["source_evidence"] = evidence
    current["source_unit_ids"] = {
        phase: [u["id"] for u in evidence[phase]] for phase in PHASES
    }
    current.pop("evidence_status")
    current["reading_scope"] = original.get(
        "reading_scope", "Interpretive reading of this edition."
    )
    current["provenance"] = {
        k: v
        for k, v in original["provenance"].items()
        if k
        in (
            "method",
            "review_mode",
            "primary_edition_read",
            "primary_edition_verified",
            "professional_human_review",
            "independent_human_verification",
        )
    }
    return zlib.compress(encoded(current).encode()), evidence


def apply(db, report):
    by_source = defaultdict(list)
    rows = db.execute("""SELECT a.id, p.source_id, p.source_hash FROM narrative_arcs a
        JOIN reading_sources s ON s.source_id=a.source_id
        JOIN working.narrative_arcs p ON p.id=a.id AND p.work_id=a.work_id
        WHERE s.kind='analysis_only'""")
    for rid, sid, digest in rows:
        by_source[sid, digest].append(rid)
    check(
        sum(map(len, by_source.values())) == 9050 and len(by_source) == 139,
        "Wrong snapshot or release basis",
    )
    reviews = {(r["source_id"], r["source_hash"]): r for r in report}
    check(
        reviews.keys() == by_source.keys() and len(reviews) == len(report),
        "Incomplete or duplicate edition review",
    )
    counts = Counter()
    notes = {}
    original_keys = dict(
        db.execute("SELECT work_id,source_id FROM working.book_catalog")
    )
    for key, review in reviews.items():
        sid, digest = key
        ids = set(by_source[key])
        decision = review["decision"]
        check(
            decision in ("restore", "hold", "partial")
            and review["basis"]
            and review["urls"],
            "Missing review basis",
        )
        selected = (
            set(review.get("restored_ids", ()))
            if decision == "partial"
            else (ids if decision == "restore" else set())
        )
        check(
            selected <= ids and (decision != "partial" or 0 < len(selected) < len(ids)),
            "Wrong partial review IDs",
        )
        omissions = defaultdict(set)
        for item in review.get("omitted_evidence_units", []):
            check(
                item["reading_id"] in selected and item["phase"] in PHASES,
                "Invalid evidence exclusion",
            )
            omissions[item["reading_id"]].add((item["phase"], item["unit_id"]))
        review.update(
            readings=len(ids),
            restored_readings=len(selected),
            analysis_only_readings=len(ids - selected),
        )
        counts["restored_readings"] += len(selected)
        if not selected:
            continue
        source = dict(
            db.execute(
                "SELECT * FROM working.reading_sources WHERE source_id=? AND source_hash=?",
                key,
            ).fetchone()
        )
        check(
            source["work_id"] == review["work_id"] and review["display_credit"],
            "Missing bibliographic identity",
        )
        credit = json.loads(
            db.execute(
                "SELECT record FROM working.source_attribution WHERE source_id=? AND source_hash=?",
                key,
            ).fetchone()[0]
        )
        credit["creators"] = review["display_credit"]
        if sections := review.get("reading_credits"):
            check(
                {int(rid) for rid in sections} <= selected,
                "Section credit outside edition",
            )
            credit["reading_credits"] = sections
        credit["release_rights_basis"] = review["basis"]
        credit["rights_evidence_urls"] = review["urls"]
        if review.get("revision"):
            credit["revision"] = review["revision"]
        is_note = credit["collection"] == "Pereplet chapter evidence notes"
        if is_note:
            credit["reference_edition_url"] = source["url"]
            credit["source_url"] = source["url"] = NOTE_URL
            credit["source_title"] = (
                "Pereplet editorial chapter notes on The Master and Margarita"
            )
            credit["license"] = (
                "Project-authored factual notes published by the maintainer. No additional reuse license specified."
            )
            credit["license_url"] = None
            credit["excerpt_changes"] = (
                "Exact excerpts from the project’s English notes on the referenced Russian edition."
            )
        elif review.get("source_title"):
            credit["source_title"] = review["source_title"]
        check(
            credit["source_url"].startswith("https://")
            or credit["source_url"].startswith("http://"),
            "Missing source URL",
        )
        columns = ",".join(source)
        db.execute(
            f"INSERT INTO reading_sources({columns}) VALUES({','.join('?' for _ in source)})",
            tuple(source.values()),
        )
        db.execute(
            "INSERT INTO source_attribution VALUES (?,?,?)",
            (sid, digest, encoded(credit)),
        )
        counts["restored_sources"] += 1
        for rid in sorted(selected):
            row = db.execute(
                """SELECT a.payload, p.payload FROM narrative_arcs a
                 JOIN working.narrative_arcs p USING(id, work_id) WHERE a.id=?""",
                (rid,),
            ).fetchone()
            blob, evidence = copy_evidence(row[0], row[1], omissions.get(rid, ()))
            db.execute(
                "UPDATE narrative_arcs SET source_id=?,source_hash=?,payload=? WHERE id=?",
                (sid, digest, blob, rid),
            )
            if is_note:
                for phase in PHASES:
                    for unit in evidence[phase]:
                        notes[sid, unit["start"], unit["end"]] = dict(
                            source_id=sid,
                            source_sha256=digest,
                            start=unit["start"],
                            end=unit["end"],
                            text=unit["text"],
                        )
        if original_keys.get(source["work_id"]) == sid:
            db.execute(
                "UPDATE book_catalog SET source_id=?,source_hash=? WHERE work_id=?",
                (sid, digest, source["work_id"]),
            )

    # A placeholder may still support another, withheld edition of the same work.
    db.execute("""DELETE FROM reading_sources WHERE kind='analysis_only'
        AND source_id NOT IN (SELECT source_id FROM narrative_arcs)
        AND source_id NOT IN (SELECT source_id FROM book_catalog)""")
    bridges = []
    for row in db.execute(
        "SELECT a,b,record FROM curated_links ORDER BY a,b"
    ).fetchall():
        record = json.loads(row["record"])
        missing_evidence = False
        for side in ("a", "b"):
            edition = db.execute(
                """SELECT a.work_id,s.title,s.kind,a.source_id FROM narrative_arcs a
                                    JOIN reading_sources s USING (source_id,source_hash) WHERE id=?""",
                (row[side],),
            ).fetchone()
            expected = record["expected"][side]
            check(
                edition["work_id"] == expected["work_id"]
                and edition["title"] == expected["title"],
                "Bridge ownership changed",
            )
            expected["source_id"] = edition["source_id"]
            missing_evidence |= edition["kind"] == "analysis_only"
        if missing_evidence:
            record["evidence_status"] = "one_or_more_endpoints_analysis_only"
        else:
            record.pop("evidence_status", None)
        db.execute(
            "UPDATE curated_links SET record=? WHERE a=? AND b=?",
            (encoded(record), row["a"], row["b"]),
        )
        bridges.append(record)
    db.execute(
        "UPDATE narrative_meta SET value=? WHERE key='public_evidence_policy'",
        (
            "Edition-specific evidence rights review v0.2.1; see evidence-rights-review.jsonl",
        ),
    )
    check(not db.execute("PRAGMA foreign_key_check").fetchone(), "Foreign key error")
    check(
        not db.execute("""SELECT 1 FROM book_catalog b LEFT JOIN reading_sources s USING(work_id,source_id,source_hash)
                           WHERE s.source_id IS NULL LIMIT 1""").fetchone(),
        "Dangling catalogue reference",
    )
    return counts, [notes[k] for k in sorted(notes)], bridges


def build(base, private, decisions, destination):
    check(sha(base) == BASE_HASH, "Expected the published v0.2.0 r3 ZIP")
    reviews = [
        json.loads(line) for line in decisions.read_text().splitlines() if line.strip()
    ]
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        tmp = Path(tmp)
        with ZipFile(base) as previous:
            previous.extractall(tmp)
        data = tmp / "data"
        sql = data / "narrative-readings.sqlite3"
        previous_manifest = json.loads((tmp / "dataset-manifest.json").read_text())
        check(
            sha(sql) == previous_manifest["files"]["data/narrative-readings.sqlite3"],
            "Baseline DB digest mismatch",
        )
        with closing(sqlite3.connect(sql)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute(
                "ATTACH DATABASE ? AS working",
                (private.resolve().as_uri() + "?mode=ro",),
            )
            with db:
                counts, notes, bridges = apply(db, reviews)
            db.execute("VACUUM")
            check(
                db.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "SQLite integrity failure",
            )
            credits = (
                dict(json.loads(r["record"]), source_sha256=r["source_hash"])
                for r in db.execute(
                    "SELECT record,source_hash FROM source_attribution ORDER BY source_id"
                )
            )
            write_jsonl(data / "attribution.jsonl", credits)
            works, turns = (
                db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in ("book_catalog", "narrative_arcs")
            )
            credited_sources = db.execute(
                "SELECT count(*) FROM source_attribution"
            ).fetchone()[0]
            left = db.execute("""SELECT count(*) FROM narrative_arcs JOIN reading_sources USING(source_id,source_hash)
                               WHERE kind='analysis_only'""").fetchone()[0]
        restored = counts["restored_readings"]
        check(
            (works, turns, left + restored) == (10000, 60284, 9050),
            "Record totals changed",
        )
        write_jsonl(data / "evidence-rights-review.jsonl", reviews)
        write_jsonl(data / "project-note-excerpts.jsonl", notes)
        (data / "curated.json").write_text(encoded(bridges) + "\n")
        doc = f"""# Plot Mechanisms v0.2.1 — evidence and rights

This dataset contains {works:,} works and {turns:,} plot-turn readings. This edition restores source excerpts for {restored:,} readings from {counts["restored_sources"]} reviewed source versions. {turns - left:,} readings have cited evidence; {left:,} remain analysis-only. Reading IDs, previously distributed interpretations, embeddings and keyword-search entries are retained from v0.2.0. Source-dependent whole-work coverage records withheld in v0.2.0 remain outside this update.

## Using the credits

Join `narrative_arcs` to `source_attribution` on both `source_id` and `source_hash`. Each restored reading refers to its own edition. `data/attribution.jsonl` provides the credits separately. `data/evidence-rights-review.jsonl` identifies all 139 reviewed source versions and records the disposition, counts, bibliographic evidence and rationale for each. A rights-review entry about an excluded source is bibliographic metadata only. Where an edition lists omitted evidence units, those units contained illustration captions or unattributed editorial matter and were omitted while narrative evidence remains for all three phases.

- The 51,234 readings already carrying CC BY-SA source extracts keep their original credits, license links and modification notices. Consult the applicable license in each record.
- For restored historical editions, rights in the original words, translations and modern editorial contributions are considered separately. A US public-domain determination has territorial scope. Source links and modification notices identify the edition and the selected, whitespace-normalized text. Consult the item-level basis and applicable law where you reuse it. Standard Ebooks dedicates its contributions to the public domain under CC0; the dedication applies to its contributions. Older US public-domain editions and historical summaries retain distinct author, translator, editor or compiler credits as applicable.
- `data/project-note-excerpts.jsonl` carries the distributed evidence from Pereplet’s own English factual notes, with the offsets and hash of the source note layer. Mikhail Bulgakov wrote the underlying Russian novel. The notes are project-authored and published here by the maintainer, with no additional reuse license specified. The reference edition and PDF remain separately identified. The archive contains no text from the Russian PDF in these note excerpts.
- Remaining analysis-only rows have empty evidence lists and a catalogue placeholder. The included analysis stays searchable without a substitute citation.

The repository MIT license covers its code. Dataset evidence has the item-level terms above.

[Project Gutenberg permissions](https://www.gutenberg.org/policy/permission.html) · [Standard Ebooks public domain](https://standardebooks.org/about/standard-ebooks-and-the-public-domain) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)
"""
        (tmp / "DATASET.md").write_text(doc)
        files = [
            f
            for f in sorted(tmp.rglob("*"))
            if f.is_file() and f.name != "dataset-manifest.json"
        ]
        manifest = dict(
            schema_version=2,
            release=TAG,
            edition="edition-reviewed evidence",
            basis="v0.2.0 source-filtered r3",
            base_archive_sha256=BASE_HASH,
            counts=dict(
                works=works,
                plot_turns=turns,
                turns_with_cited_sources=turns - left,
                analysis_only_turns=left,
                reviewed_source_versions=len(reviews),
                **counts,
                attributed_sources=credited_sources,
                editorial_links=len(bridges),
            ),
            embedding_provenance=dict(
                previous_manifest["embedding_provenance"],
                basis="Unchanged v0.2.0 r3 vectors. The 9,050 readings originally exported as analysis-only use before_en and mechanism.",
            ),
            files={str(f.relative_to(tmp)): sha(f) for f in files},
        )
        (tmp / "dataset-manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n"
        )
        archive = tmp / "plot-mechanisms-data-v0.2.1.zip"
        with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=5) as output:
            for f in [*files, tmp / "dataset-manifest.json"]:
                info = ZipInfo(
                    f.relative_to(tmp).as_posix(), date_time=(2026, 12, 8, 0, 0, 0)
                )
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                with f.open("rb") as src, output.open(info, "w") as dest:
                    while chunk := src.read(1024 * 1024):
                        dest.write(chunk)
        names = [
            archive,
            tmp / "data" / "evidence-rights-review.jsonl",
            tmp / "data" / "project-note-excerpts.jsonl",
            tmp / "dataset-manifest.json",
        ]
        sums = tmp / "SHA256SUMS-v0.2.1.txt"
        sums.write_text("".join(f"{sha(f)}  {f.name}\n" for f in names))
        for f in [*names, sums]:
            f.replace(destination / f.name)
        print(json.dumps(manifest["counts"], indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "private", "decisions", "destination"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    build(args.base, args.private, args.decisions, args.destination)
