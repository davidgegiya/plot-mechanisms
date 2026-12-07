"""Incremental, local inverted index of grounded pivot actions."""
import hashlib
import json
import sqlite3
import subprocess
import threading
import zlib
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from limits import GIB, available_disk_bytes, available_memory_bytes


_EXTRACTOR = Path(__file__).with_name('atlas_alignment.py')
_VERSION = 'pivot-central-' + hashlib.sha256(_EXTRACTOR.read_bytes()).hexdigest()[:16]
_BATCH = 32
_STATUSES = "('editorial_reading', 'single_reading')"


def _keys_as_json(keys):
    return json.dumps(sorted(keys), separators=(',', ':'))


def _keys_from_json(value):
    return frozenset((verb, prep, obj, tuple(modifiers))
                     for verb, prep, obj, modifiers in json.loads(value))


def _pivot_record(blob):
    payload = json.loads(zlib.decompress(blob))
    mechanism = payload['mechanism']
    return {'mechanism': mechanism, 'action': reading_action(payload, mechanism), 'evidence': [
        {'phase': 'pivot', 'text': unit['text'], 'unit': unit['id']}
        for unit in payload['source_evidence']['pivot']
    ]}


def reading_action(payload, mechanism):
    link = payload.get('link_status', '')
    if isinstance(link, str) and link.endswith(('.', '!', '?')):
        return link
    return mechanism


class PivotIndex:
    """Keep lexical action keys in memory and persist work across restarts."""

    def __init__(self, source, cache):
        self.source = Path(source).resolve()
        self.cache = Path(cache)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._worker = None
        self._by_reading = {}
        self._by_key = defaultdict(set)
        self._revision = 0
        self.error = None

    def start(self):
        with self._lock:
            if self._worker is not None:
                return
            self._worker = threading.Thread(target=self._serve, name='atlas-pivots', daemon=True)
            self._worker.start()

    def close(self):
        self._stop.set()
        with self._lock:
            worker = self._worker
        if worker is not None and worker is not threading.current_thread():
            worker.join()

    def _replace(self, reading, keys):
        with self._lock:
            if self._by_reading.get(reading) == keys:
                return
            self._revision += 1
            for key in self._by_reading.pop(reading, ()):
                members = self._by_key[key]
                members.discard(reading)
                if not members:
                    del self._by_key[key]
            if keys is not None:
                self._by_reading[reading] = keys
                for key in keys:
                    self._by_key[key].add(reading)

    def candidates(self, reading):
        with self._lock:
            keys = self._by_reading.get(reading)
            if keys is None:
                return None
            return dict(
                (key, tuple(sorted(self._by_key[key])))
                for key in keys
            )

    def coverage(self):
        with self._lock:
            return dict(indexed=len(self._by_reading),
                        with_actions=sum(bool(keys) for keys in self._by_reading.values()),
                        action_keys=len(self._by_key),
                        error=self.error)

    def groups(self):
        with self._lock:
            return self._revision, [
                (key, tuple(sorted(members)))
                for key, members in sorted(self._by_key.items())
                if len(members) > 1
            ]

    def _serve(self):
        try:
            self.run()
        except (sqlite3.Error, ImportError, OSError, ValueError, KeyError) as error:
            with self._lock:
                self.error = str(error)

    def _resources_available(self):
        error = None
        try:
            if min(available_memory_bytes(), available_disk_bytes(self.cache.parent)) < GIB:
                error = 'Indexing paused: less than 1 GiB of RAM or disk space is available'
        except (OSError, ValueError, subprocess.SubprocessError):
            error = 'Indexing paused: RAM or disk space could not be verified'
        with self._lock:
            self.error = error
        return error is None

    def _load_cache(self):
        existing = {}
        if not self.cache.exists():
            return existing
        with closing(sqlite3.connect(self.cache.resolve().as_uri() + '?mode=ro', uri=True,
                                     timeout=15)) as cache:
            if not cache.execute("SELECT 1 FROM sqlite_master WHERE name='atlas_pivots'").fetchone():
                return existing
            for reading, digest, entries in cache.execute(
                'SELECT reading, digest, keys FROM atlas_pivots WHERE version=?', (_VERSION,)
            ):
                existing[reading] = digest
                self._replace(reading, _keys_from_json(entries))
        return existing

    def run(self, *, once=False):
        from atlas_alignment import prepare_pivots

        existing = self._load_cache()
        while not self._stop.is_set() and not self._resources_available():
            if once or self._stop.wait(25):
                return
        if self._stop.is_set():
            return
        with closing(sqlite3.connect(self.cache, timeout=15)) as cache:
            cache.execute('PRAGMA journal_mode=WAL')
            cache.execute("""
                CREATE TABLE IF NOT EXISTS atlas_pivots (
                    version TEXT NOT NULL, reading INTEGER NOT NULL,
                    digest TEXT NOT NULL, keys TEXT NOT NULL,
                    PRIMARY KEY (version, reading)
                )
            """)
            generation = None
            while not self._stop.is_set():
                stat=self.source.stat()
                with closing(sqlite3.connect(self.source.as_uri()+'?mode=ro',uri=True)) as source:
                    wal=self.source.with_name(self.source.name+'-wal')
                    try:wal_mtime=wal.stat().st_mtime_ns
                    except FileNotFoundError:wal_mtime=0
                    current=(stat.st_dev,stat.st_ino,stat.st_mtime_ns,wal_mtime)
                    if generation!=current and self._refresh(source,cache,existing,prepare_pivots):
                        generation=current
                if once or self._stop.wait(25):
                    break

    def _refresh(self, source, cache, existing, prepare_pivots):
        after = 0
        seen = set()
        while not self._stop.is_set():
            rows = source.execute(f"""
                SELECT id, payload FROM narrative_arcs
                WHERE status IN {_STATUSES} AND id > ? ORDER BY id LIMIT ?
            """, (after, _BATCH)).fetchall()
            if not rows:
                break
            after = rows[-1][0]
            pending = []
            for reading, blob in rows:
                seen.add(reading)
                digest = hashlib.blake2b(blob, digest_size=16).hexdigest()
                if existing.get(reading) != digest:
                    pending.append((reading, digest, _pivot_record(blob)))
            if not pending:
                continue
            if not self._resources_available():
                return False
            keys_by_reading = prepare_pivots([record for _, _, record in pending])
            if not self._resources_available():
                return False
            with cache:
                cache.executemany("""
                    INSERT INTO atlas_pivots (version, reading, digest, keys) VALUES (?, ?, ?, ?)
                    ON CONFLICT (version, reading) DO UPDATE SET
                    digest=excluded.digest, keys=excluded.keys
                """, [
                    (_VERSION, reading, digest, _keys_as_json(keys))
                    for (reading, digest, _), keys in zip(pending, keys_by_reading)
                ])
            for (reading, digest, _), keys in zip(pending, keys_by_reading):
                existing[reading] = digest
                self._replace(reading, keys)
        if self._stop.is_set():
            return False
        retired = existing.keys() - seen
        if retired:
            if not self._resources_available():
                return False
            with cache:
                cache.executemany('DELETE FROM atlas_pivots WHERE version=? AND reading=?',
                                  ((_VERSION, reading) for reading in retired))
            for reading in retired:
                del existing[reading]
                self._replace(reading, None)
        return True


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('cache', type=Path)
    args = parser.parse_args()
    index = PivotIndex(args.source, args.cache)
    index.run(once=True)
    print(json.dumps(index.coverage()))
