"""SQLite with atomic publication, full-source hashes and rebuildable prefix indexes."""
import hashlib
import json
from pathlib import Path
import sqlite3
import unicodedata
import re
import zlib

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
DB = DATA / 'library.sqlite3'
TARGET = 10000


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def packed(value):
    return zlib.compress(dump(value).encode(), 3)


def unpack(value):
    return json.loads(zlib.decompress(value))


def norm(value):
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', value or '').casefold()))


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def work_identity(rec):
    """Named works share title/author identity; unknown authors need a stable ID.

    An absent author is missing evidence, not evidence that two same-title
    stories are the same work. Source importers separately reconcile proven
    aliases through original Wikipedia/Wikidata/Freebase identities.
    """
    author=norm(rec.get('author') or '')
    if author:return norm(rec['title'])+'|'+author
    stable=str(rec.get('id') or rec.get('source_id') or rec.get('work_url') or '').strip()
    if not stable:raise ValueError('Unknown-author works require a stable literary ID')
    return norm(rec['title'])+'|@'+stable


def migrate_unknown_identities(conn):
    """Upgrade only legacy empty-author keys without changing row ownership."""
    changed=0
    for wid,title,author,identity in conn.execute("select id,title,author,identity from works where author=''").fetchall():
        if identity!=norm(title)+'|':continue
        updated=work_identity({'id':wid,'title':title,'author':author})
        changed+=conn.execute('update works set identity=? where id=? and identity=?',
                             (updated,wid,identity)).rowcount
    return changed


def connect(readonly=False):
    if readonly:
        conn = sqlite3.connect(DB.as_uri()+'?mode=ro', uri=True, timeout=20)
    else:
        DATA.mkdir(exist_ok=True)
        conn = sqlite3.connect(DB, timeout=20)
        conn.execute('pragma journal_mode=WAL')
        conn.execute('pragma synchronous=NORMAL')
        conn.execute('pragma foreign_keys=ON')
    conn.row_factory = sqlite3.Row
    return conn


def bibliographic_unit(rec):
    genres={norm(v) for v in rec.get('genres',[]) if v}
    if rec.get('collection') or (rec.get('source_kind')=='original' and str(rec.get('id','')).startswith('se:')):
        return 'collection_component'
    volumes={'novel','novella','children s book','picture book','graphic novel','epistolary novel','book'}
    if any('collection' in g or 'anthology' in g for g in genres):return 'collection_scope_unconfirmed'
    if genres & volumes or any(g.endswith(' novel') for g in genres):return 'book'
    if genres & {'short story','fable','poem','play','fairy tale','folktale','tragedy','comedy'}:
        return 'individual_work'
    # Dedicated book catalogues can include single poems, tales and series.
    # A page-ID-based bibliographic pass can later resolve an unspecified form.
    return 'form_unconfirmed'


def initialize(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS works(
      id TEXT PRIMARY KEY, identity TEXT NOT NULL UNIQUE, title TEXT NOT NULL, author TEXT NOT NULL,
      year INTEGER, genres TEXT NOT NULL, language TEXT NOT NULL, source_kind TEXT NOT NULL,
      source_url TEXT NOT NULL, work_url TEXT NOT NULL, source_id TEXT NOT NULL,
      license TEXT NOT NULL, source_hash TEXT NOT NULL UNIQUE, source_text BLOB NOT NULL,
      source_json BLOB, priority INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
      reason TEXT, graph BLOB, coverage BLOB, provenance TEXT, episodes INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS queue ON works(status,priority);
    CREATE TABLE IF NOT EXISTS episodes(
      id INTEGER PRIMARY KEY, work_id TEXT NOT NULL REFERENCES works(id), seq INTEGER NOT NULL,
      prefix TEXT NOT NULL, embedding BLOB NOT NULL, payload BLOB NOT NULL, UNIQUE(work_id,seq)
    );
    CREATE INDEX IF NOT EXISTS ep_work ON episodes(work_id);
    CREATE VIRTUAL TABLE IF NOT EXISTS prefix_fts USING fts5(prefix, tokenize='porter unicode61');
    CREATE TABLE IF NOT EXISTS roles(episode INTEGER NOT NULL REFERENCES episodes(id),
      subject TEXT NOT NULL,predicate TEXT NOT NULL,object TEXT NOT NULL, phase TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS role_lookup ON roles(phase,predicate,episode);
    CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    """)
    with conn:
        conn.execute('begin immediate')
        if 'unit' not in {r[1] for r in conn.execute('pragma table_info(works)')}:
            conn.execute("alter table works add column unit text not null default 'form_unconfirmed'")
            conn.executemany('update works set unit=? where id=?',[(bibliographic_unit(unpack(r[1])),r[0])
                for r in conn.execute('select id,source_json from works')])
        conn.execute('drop trigger if exists cap_completed')
        conn.execute('create index if not exists book_queue on works(status,unit,priority)')
        conn.execute("""CREATE TRIGGER IF NOT EXISTS cap_books BEFORE UPDATE OF status,unit ON works
            WHEN NEW.status='complete' AND NEW.unit='book' AND (OLD.status!='complete' OR OLD.unit!='book')
            AND (SELECT count(*) FROM works WHERE status='complete' AND unit='book')>=10000
            BEGIN SELECT RAISE(ABORT,'10,000-book cap reached'); END""")
    migrate_unknown_identities(conn)
    conn.commit()


def add_work(conn, rec, priority):
    title, author = rec['title'].strip(), (rec.get('author') or '').strip()
    identity = work_identity(rec)
    # Migrate only the same existing unknown-author row. Preserve its ID,
    # source/analysis and all catalog/alternative-source mappings.
    if not author:
        conn.execute("update works set identity=? where id=? and author='' and identity=?",
                     (identity,rec['id'],norm(title)+'|'))
    text = rec['text'].strip()
    metadata = {k:v for k,v in rec.items() if k!='text'}
    cur = conn.execute("""INSERT OR IGNORE INTO works
      (id,identity,title,author,year,genres,language,source_kind,source_url,work_url,source_id,
      license,source_hash,source_text,source_json,priority,unit) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (rec['id'],identity,title,author,rec.get('year'),dump(rec.get('genres') or []),rec['language'],
       rec['source_kind'],rec['source_url'],rec.get('work_url',''),str(rec['source_id']),
       rec['license'],digest(text),zlib.compress(text.encode(),3),packed(metadata),priority,bibliographic_unit(rec)))
    return cur.rowcount


def record(row):
    rec=unpack(row['source_json'])
    rec['text']=zlib.decompress(row['source_text']).decode()
    return rec


def prefix_for(ep):
    # Allowlist. Book title, action, outcome, later names and graph never enter retrieval text.
    before = ep['before'].strip()
    terms = ep.get('before_types') or ep.get('before_terms') or []
    if isinstance(terms,str): terms=[terms]
    terms = ' '.join(str(term).replace('_',' ') for term in terms if isinstance(term,str))
    return (before+' '+terms).strip()


def save_work(conn, wid, result, vectors):
    current=conn.execute('select status from works where id=?',(wid,)).fetchone()
    if not current or current[0] not in ('parsed','reading'):return False
    episodes=result['episodes']
    if len(episodes)!=len(vectors) or not episodes:
        raise ValueError('Episodes and vectors must be nonempty and aligned')
    for i,(ep,vec) in enumerate(zip(episodes,vectors)):
        if len(vec)!=384: raise ValueError('Invalid embedding shape')
        prefix=prefix_for(ep)
        cursor=conn.execute('insert into episodes(work_id,seq,prefix,embedding,payload) values(?,?,?,?,?)',
            (wid,i,prefix,vec.astype('<f2').tobytes(),packed(ep)))
        eid=cursor.lastrowid
        conn.execute('insert into prefix_fts(rowid,prefix) values(?,?)',(eid,prefix))
        for phase,relations in [('before',ep.get('before_relations') or []),('event',ep.get('relations') or [])]:
            entries=[(eid, str(r.get('subject','')), str(r.get('predicate','')),
                      str(r.get('object','')), phase) for r in relations if isinstance(r,dict) and r.get('predicate')]
            conn.executemany('insert into roles values(?,?,?,?,?)', entries)
    conn.execute("""UPDATE works SET status='complete',reason=NULL,episodes=?,graph=?,coverage=?,provenance=?
      WHERE id=? AND status IN ('parsed','reading')""",(len(episodes),packed(result.get('structural_graph',{})),
       packed(result.get('coverage',{})),dump(result.get('provenance',result.get('analysis_status',''))),wid))
    return True
