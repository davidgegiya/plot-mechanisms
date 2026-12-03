"""Read-only queries for the plot atlas."""
import json
import re
import sqlite3
import threading
import zlib
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from source_attribution import read_registries, recorded_credits, resolve

from atlas_pivots import PivotIndex, reading_action


_STATUSES = "('editorial_reading', 'single_reading')"
_DIMENSION = 384
_PHASES = ('setup', 'pivot', 'payoff')
_PAGE_MAX = 100
_VECTOR_BLOCK = 512
_NEIGHBOR_BOOKS = 12
_READINGS_PER_NEIGHBOR = 2
_ALIGNMENTS_PER_READING = 2
_INDEXED_PER_READING = 6
_ROOT = Path(__file__).resolve().parent
_LIVE_DATABASE = _ROOT / 'data' / 'narrative-readings.sqlite3'
_WORD = re.compile(r"[A-Za-z]+")
_SHORT_STOP = {'and', 'but', 'for', 'him', 'his', 'her', 'not', 'out', 'the', 'was', 'who', 'you'}
_COMMON = frozenset("""
after again also another before both been comes could does down even from gets give
going have into just later left made makes means more most much must need only over
part place same said seen says show some such sure take than that their them then
there these they thing this those through time told turns very want were what when
where which while will with without would years your
""".split())


@dataclass(frozen=True)
class _Snapshot:
    version: str
    books: dict
    positions_by_work: dict
    ids: tuple
    positions: dict
    labels: tuple
    works: tuple
    sources: tuple
    vectors: np.ndarray


class AtlasData:
    """Search accepted readings using embeddings of their setups and mechanisms.

    A pair's score is cosine similarity. Only an explicitly supplied editorial
    bridge can give a pair a verified common mechanism (`via`).
    """

    def __init__(self, path, *, bridges_path=None, pivot_cache_path=None):
        self._path = Path(path).resolve()
        release_bridges = self._path.with_name('curated.json')
        self._bridges_path = Path(bridges_path) if bridges_path else release_bridges
        if not bridges_path and not release_bridges.is_file() and self._path == _LIVE_DATABASE:
            self._bridges_path = _ROOT / 'atlas' / 'curated.json'
        self._lock = threading.RLock()
        self._db = None
        self._identity = None
        self._generation = None
        self._snapshot = None
        if pivot_cache_path is None and self._path == _LIVE_DATABASE:
            pivot_cache_path = _ROOT / 'data' / 'atlas-pivots.sqlite3'
        self._pivots = (PivotIndex(self._path, pivot_cache_path)
                        if pivot_cache_path is not None else None)

    def close(self):
        if self._pivots is not None:
            self._pivots.close()
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None
                self._snapshot = None

    def _connection(self):
        stat = self._path.stat()
        identity = (stat.st_dev, stat.st_ino)
        if self._db is None or self._identity != identity:
            if self._db is not None:
                self._db.close()
                self._snapshot = None
            db = sqlite3.connect(
                self._path.as_uri() + '?mode=ro', uri=True, check_same_thread=False,
                timeout=5,
            )
            db.row_factory = sqlite3.Row
            self._db = db
            self._identity = identity
        return self._db

    def _load_snapshot(self, db, generation):
        db.execute('BEGIN')
        try:
            version = db.execute(
                "SELECT value FROM narrative_meta WHERE key = 'version'"
            ).fetchone()
            rows = db.execute(f"""
                SELECT a.id, a.work_id, a.mechanism, s.source_id, s.title
                FROM narrative_arcs AS a JOIN reading_sources AS s USING (source_id)
                WHERE a.status IN {_STATUSES}
                ORDER BY a.id
            """).fetchall()
            catalog = db.execute("""
                SELECT work_id, title, author FROM reading_sources
                ORDER BY CASE WHEN kind = 'original' THEN 0 ELSE 1 END,
                         priority, source_id
            """).fetchall()
            vectors = np.zeros((len(rows), _DIMENSION), dtype=np.float32)
            cursor = db.execute(f"""
                SELECT a.id, a.vector FROM narrative_arcs AS a
                JOIN reading_sources AS s USING (source_id)
                WHERE a.status IN {_STATUSES} ORDER BY a.id
            """)
            start = 0
            while batch := cursor.fetchmany(_VECTOR_BLOCK):
                for position, row in enumerate(batch, start):
                    blob = row['vector']
                    if len(blob) == _DIMENSION * 2:
                        vectors[position] = np.frombuffer(blob, dtype='<f2')
                start += len(batch)
        finally:
            db.rollback()
        np.nan_to_num(vectors, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
        norms = np.linalg.norm(vectors, axis=1)
        np.divide(vectors, norms[:, None], out=vectors, where=norms[:, None] > 0)
        vectors.setflags(write=False)

        positions_by_work = {}
        for position, row in enumerate(rows):
            work = row['work_id']
            positions_by_work.setdefault(work, []).append(position)
        books = {}
        for row in catalog:
            work = row['work_id']
            if work not in books:
                books[work] = dict(id=work, title=row['title'], author=row['author'],
                                   count=len(positions_by_work.get(work, ())))
        ids = tuple(row['id'] for row in rows)
        return _Snapshot(
            f"{version[0] if version else 'editorial'}:{generation}:{len(rows)}:{ids[-1] if ids else 0}",
            dict(sorted(books.items(), key=lambda item: (
                item[1]['title'].casefold(), item[1]['author'].casefold(), item[0],
            ))),
            positions_by_work, ids, {value: i for i, value in enumerate(ids)},
            tuple(row['mechanism'] for row in rows),
            tuple(row['work_id'] for row in rows),
            tuple((row['source_id'], row['title']) for row in rows), vectors,
        )

    def _current(self):
        if self._pivots is not None:
            self._pivots.start()
        with self._lock:
            db = self._connection()
            generation = db.execute('PRAGMA data_version').fetchone()[0]
            if self._snapshot is None or self._generation != generation:
                self._snapshot = self._load_snapshot(db, generation)
                self._generation = generation
            return self._snapshot

    def catalog(self):
        snapshot = self._current()
        return dict(version=snapshot.version,
                    books=[book.copy() for book in snapshot.books.values()],
                    readings=len(snapshot.ids))

    def _bridges(self, snapshot, source_positions):
        if self._bridges_path is None:
            return {}
        try:
            bridges = json.loads(self._bridges_path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return {}
        sources = set(source_positions)
        result = {}
        for bridge in bridges:
            a = snapshot.positions.get(bridge['a'])
            b = snapshot.positions.get(bridge['b'])
            if a is None or b is None or snapshot.works[a] == snapshot.works[b]:
                continue
            expected = bridge.get('expected', {})
            if not all(expected.get(key) == {
                'work_id': snapshot.works[i], 'source_id': snapshot.sources[i][0],
                'title': snapshot.sources[i][1],
            } for key, i in (('a', a), ('b', b))):
                continue
            if a in sources:
                result[(a, b)] = (bridge, bridge['left'], bridge['right'])
            if b in sources:
                result[(b, a)] = (bridge, bridge['right'], bridge['left'])
        return result

    @staticmethod
    def _shortlist(snapshot, book_id, source_positions):
        vectors = snapshot.vectors
        if not source_positions:
            return []
        valid = vectors.any(axis=1)
        valid_queries = [i for i in source_positions if valid[i]]
        shortlist = []
        for source in valid_queries:
            scores = vectors @ vectors[source]
            neighbors = {}
            for target in np.argsort(-scores, kind='stable'):
                work = snapshot.works[target]
                if work == book_id or work in neighbors or not valid[target]:
                    continue
                neighbors[work] = None
                if len(neighbors) == _NEIGHBOR_BOOKS:
                    break
            for work in neighbors:
                targets = sorted(
                    (i for i in snapshot.positions_by_work[work] if valid[i]),
                    key=lambda i: (-scores[i], i),
                )
                for target in targets[:_READINGS_PER_NEIGHBOR]:
                    shortlist.append((float(np.clip(scores[target], -1, 1)), source, target))
        return shortlist

    @staticmethod
    @lru_cache(maxsize=4096)
    def _explain(left, right):
        try:
            from atlas_alignment import explain_pair
        except ModuleNotFoundError as e:
            if e.name != 'atlas_alignment':
                raise
            return {'kind': 'candidate', 'label': '', 'basis': ''}
        return explain_pair(json.loads(left), json.loads(right))

    @staticmethod
    def _phase_terms(detail, phase):
        return {
            word[:4]
            for unit in detail['evidence'] if unit['phase'] == phase
            for word in _WORD.findall(unit['text'].lower())
            if len(word) >= 3 and word not in _COMMON
            and word not in _SHORT_STOP
        }

    def _alignment_targets(self, shortlist, snapshot, terms):
        potentials = defaultdict(list)
        for score, source, target in shortlist:
            left = terms.get(snapshot.ids[source])
            right = terms.get(snapshot.ids[target])
            if left is None or right is None:
                continue
            pivot_size = len(left[0] & right[0])
            if pivot_size < 2:
                continue
            payoff_size = len(left[1] & right[1])
            potentials[source].append(
                (payoff_size < 2, -min(pivot_size, 5), -min(payoff_size, 5), -score, target)
            )
        return {
            (source, candidate[-1])
            for source, candidates in potentials.items()
            for candidate in sorted(candidates)[:_ALIGNMENTS_PER_READING]
        }

    def _indexed_candidates(self, snapshot, book_id, source_positions):
        if self._pivots is None:
            return [], set()
        result = []
        indexed_sources = set()
        for source in source_positions:
            keys = self._pivots.candidates(snapshot.ids[source])
            if keys is None:
                continue
            indexed_sources.add(source)
            neighbors = defaultdict(float)
            for members in keys.values():
                weight = 1.0 / max(1, len(members) - 1)
                for reading_id in members:
                    target = snapshot.positions.get(reading_id)
                    if target is not None and snapshot.works[target] != book_id:
                        neighbors[target] += weight
            ranked = sorted(
                ((weight, float(np.clip(snapshot.vectors[source] @ snapshot.vectors[target],
                                        -1, 1)), target) for target, weight in neighbors.items()),
                key=lambda item: (-item[0], -item[1], item[2]),
            )
            distinct = {}
            for _, score, target in ranked:
                distinct.setdefault(snapshot.works[target], (score, source, target))
                if len(distinct) == _INDEXED_PER_READING:
                    break
            result.extend(distinct.values())
        return result, indexed_sources

    def _rank(self, snapshot, book_id, source_positions, bridges):
        shortlist = self._shortlist(snapshot, book_id, source_positions)
        indexed, indexed_sources = self._indexed_candidates(snapshot, book_id, source_positions)
        exact = {(source, target) for _, source, target in indexed}
        shortlist = [pair for pair in shortlist if pair[1:] not in exact] + indexed
        details = self._details({
            snapshot.ids[i] for _, l, r in shortlist for i in (l, r)
        }, compact=True, complete_pivots={snapshot.ids[i] for pair in exact for i in pair})
        terms = {reading_id: tuple(self._phase_terms(d, phase) for phase in ('pivot', 'payoff'))
                 for reading_id, d in details.items()}
        # During backfill, compare a small lexical shortlist for uncovered
        # readings. Once indexed, the corpus-wide action keys select that work.
        alignment_targets = self._alignment_targets(
            [pair for pair in shortlist if pair[1] not in indexed_sources], snapshot, terms
        ) | exact
        features = {
            reading_id: json.dumps({key: details[reading_id][key]
                                    for key in ('mechanism', 'action', 'evidence')}, ensure_ascii=False)
            for reading_id in {
                snapshot.ids[position] for pair in alignment_targets for position in pair
            }
        }
        candidates = {}
        for score, source, target in shortlist:
            left_id, right_id = snapshot.ids[source], snapshot.ids[target]
            if left_id not in details or right_id not in details:
                continue
            if (source, target) in alignment_targets:
                explanation = self._explain(features[left_id], features[right_id])
            else:
                explanation = {
                    'kind': 'candidate', 'label': 'Векторный кандидат',
                    'basis': 'Записи близки по формулировкам хода. По опорным фрагментам общий поворот и исход не подтверждены.',
                    'matches': [], 'method': 'vector_neighbor',
                }
            kind = explanation.get('kind')
            tier = {'shared_move': 1, 'shared_action': 2}.get(kind, 3)
            if tier == 3 and not explanation.get('matches'):
                tier = 4
            key = (source, snapshot.works[target])
            pair = (tier, -score, source, target, '', explanation)
            if key not in candidates or pair[:4] < candidates[key][:4]:
                candidates[key] = pair
        reviewed = []
        for (source, target), (bridge, left, right) in bridges.items():
            work = snapshot.works[target]
            score = float(np.clip(snapshot.vectors[source] @ snapshot.vectors[target], -1, 1))
            candidates.pop((source, work), None)
            reviewed.append((0, -score, source, target, bridge['label'],
                             self._curated_explanation((bridge, left, right))))
        per_source = defaultdict(int)
        ranked = reviewed[:]
        for pair in sorted(candidates.values(), key=lambda pair: pair[:4]):
            source = pair[2]
            if per_source[source] < _NEIGHBOR_BOOKS:
                ranked.append(pair)
                per_source[source] += 1
        return sorted(ranked, key=lambda pair: pair[:4])

    def _details(self, ids, *, compact=False, complete_pivots=()):
        if not ids:
            return {}
        with self._lock:
            db = self._connection()
            rows = []
            ids = sorted(ids)
            for start in range(0, len(ids), _VECTOR_BLOCK):
                batch = ids[start:start + _VECTOR_BLOCK]
                placeholders = ','.join('?' for _ in batch)
                rows.extend(db.execute(f"""
                    SELECT a.id, a.work_id, a.source_id, a.mechanism, a.payload, s.title,
                           s.author, s.url, s.kind, a.source_hash
                    FROM narrative_arcs AS a JOIN reading_sources AS s USING (source_id)
                    WHERE a.id IN ({placeholders}) AND a.status IN {_STATUSES}
                """, batch))
            credits = recorded_credits(db, rows) if not compact else {}
        if credits is None:
            registry = read_registries(self._path.parent, (row['source_hash'] for row in rows))
            credits = resolve(rows, registry)
        details = {}
        phases = ('pivot', 'payoff') if compact else _PHASES
        for row in rows:
            payload = json.loads(zlib.decompress(row['payload']))
            evidence = [
                dict(phase=phase, text=unit['text'][:600] if compact else unit['text'],
                     unit=unit['id'])
                for phase in phases
                for unit in payload.get('source_evidence', {}).get(phase, ())[
                    :3 if compact and (phase != 'pivot' or row['id'] not in complete_pivots) else None
                ]
            ]
            details[row['id']] = dict(
                id=row['id'], work_id=row['work_id'], source_id=row['source_id'], title=row['title'],
                author=row['author'], mechanism=row['mechanism'],
                action=reading_action(payload, row['mechanism']),
                provenance={} if compact else payload.get('provenance', {}),
                before=payload.get('before_en', ''), stake=payload.get('stake_en', ''),
                source=dict(url=row['url'], kind=row['kind'],
                            attribution=credits.get((row['source_id'], row['source_hash']))),
                evidence=evidence,
            )
        return details

    @staticmethod
    def _curated_explanation(curated):
        bridge, left, right = curated
        return {
            'kind': 'curated', 'label': bridge['label'],
            'basis': bridge['why'], 'matches': [], 'method': 'editorial_bridge',
            'left_detail': left['detail'], 'right_detail': right['detail'],
        }

    def pair(self, left_id, right_id):
        """Return the two anchored readings for a specific cross-work comparison."""
        if type(left_id) is not int or type(right_id) is not int:
            raise ValueError('Reading identifiers must be integers')
        snapshot = self._current()
        left_position = snapshot.positions[left_id]
        right_position = snapshot.positions[right_id]
        if snapshot.works[left_position] == snapshot.works[right_position]:
            raise ValueError('Comparison must cross works')
        details = self._details({left_id, right_id})
        left, right = details[left_id], details[right_id]
        curated = self._bridges(snapshot, [left_position]).get((left_position, right_position))
        if curated:
            explanation = self._curated_explanation(curated)
        else:
            explanation = self._explain(*(
                json.dumps({key: record[key] for key in ('mechanism', 'action', 'before', 'stake',
                                                         'evidence')}, ensure_ascii=False)
                for record in (left, right)
            ))
        score = float(np.clip(snapshot.vectors[left_position] @ snapshot.vectors[right_position],
                              -1, 1))
        return dict(left=left, right=right, score=round(score, 6),
                    via=explanation['label'] if curated else '', explanation=deepcopy(explanation))

    def overview_seed(self):
        """Read the action index once and return one representative per work/key."""
        snapshot = self._current()
        revision, index = self._pivots.groups() if self._pivots is not None else (0, [])
        groups = []
        for key, readings in index:
            members = {}
            for reading in readings:
                position = snapshot.positions.get(reading)
                if position is not None:
                    work = snapshot.works[position]
                    members.setdefault(work, reading)
            if len(members) > 1:
                groups.append((key, [(reading, work) for work, reading in members.items()]))
        curated = [
            (snapshot.works[left], snapshot.works[right],
             snapshot.ids[left], snapshot.ids[right])
            for left, right in self._bridges(snapshot, range(len(snapshot.ids)))
            if left < right
        ]
        return dict(
            version=f'{snapshot.version}:{revision}',
            nodes=[{key: book[key] for key in ('id', 'title', 'count')}
                   for book in snapshot.books.values() if book['count']],
            groups=groups, curated=curated,
        )

    def explore(self, book_id, reading_id=None, offset=0, limit=16, *, scope='all'):
        if type(offset) is not int or offset < 0:
            raise ValueError('Offset must be a nonnegative integer')
        if type(limit) is not int or not 1 <= limit <= _PAGE_MAX:
            raise ValueError(f'Limit must be an integer from 1 to {_PAGE_MAX}')
        if scope not in ('all', 'matches'):
            raise ValueError("Scope must be 'all' or 'matches'")
        snapshot = self._current()
        book = snapshot.books[book_id]
        positions = snapshot.positions_by_work.get(book_id, [])
        source_positions = positions
        if reading_id is not None:
            if type(reading_id) is not int or reading_id not in snapshot.positions:
                raise ValueError('Unknown reading')
            position = snapshot.positions[reading_id]
            if snapshot.works[position] != book_id:
                raise ValueError('Reading does not belong to selected book')
            source_positions = [position]

        ranked = self._rank(snapshot, book_id, source_positions,
                            self._bridges(snapshot, source_positions))
        matches = sum(pair[0] <= 2 for pair in ranked)
        counts = dict(matches=matches, candidates=len(ranked) - matches)
        if scope == 'matches':
            ranked = ranked[:matches]
        page = ranked[offset:offset + limit]
        details = self._details({snapshot.ids[i] for _, _, l, r, _, _ in page for i in (l, r)})
        pairs = [
            dict(left=details[snapshot.ids[l]], right=details[snapshot.ids[r]],
                 score=round(-negative_score, 6), via=via, explanation=deepcopy(explanation))
            for _, negative_score, l, r, via, explanation in page
            if snapshot.ids[l] in details and snapshot.ids[r] in details
        ]
        return dict(
            book=book.copy(),
            readings=[dict(id=snapshot.ids[i], label=snapshot.labels[i]) for i in positions],
            pairs=pairs, total=len(ranked), offset=offset, counts=counts,
        )
