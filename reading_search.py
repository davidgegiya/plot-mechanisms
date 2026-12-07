"""Search accepted plot-turn readings in the portable or live SQLite database."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from source_attribution import read_only, recorded_credits
from storage import DATA, norm, unpack

def serving_database(directory=DATA):
    selected=directory/'serving'/'narrative-readings.sqlite3'
    if selected.parent.is_dir():return selected
    ledger=directory/'literary-queue.sqlite3'
    if ledger.is_file():
        with closing(read_only(ledger)) as queue:
            if queue.execute("select 1 from sqlite_master where name='cohort_swaps'").fetchone():return selected
    return directory/'narrative-readings.sqlite3'


INDEX = serving_database()


def lexical_expression(query):
    # Quoted normalized words prevent FTS operator syntax in the user query.
    return ' OR '.join(f'"{token}"' for token in norm(query).split()[:64])


def _current_versions():
    return """version in (select value from json_each(coalesce(
        (select value from narrative_meta where key='compatible_reading_versions'),
        (select json_array(value) from narrative_meta where key='version'))))"""


def add_source_assessments(results,ledger):
    """Use the final decision for the exact publication, including accepted partial readings."""
    if not results or not ledger.is_file():
        return
    with closing(read_only(ledger)) as queue:
        for result in results:
            provenance=result['reading'].get('provenance',{})
            filename=provenance.get('review_batch') or ''
            batch=filename.partition('.')[0]
            if not batch.startswith('paired-') or not batch[7:].isdigit():
                continue
            hashes=provenance.get('batch_inputs',{})
            approved={h for name,h in hashes.items() if name.startswith(('single-','decision-','decisions-'))}
            receipt=queue.execute("""select decision_hash,adequacy,limitations from receipts
                where work_id=? and source_id=? and source_hash=? and batch=?""",
                (result['canonical_work_id'],result['source_id'],result['source_hash'],batch)).fetchone()
            if receipt and receipt[0] in approved:
                result['source_assessment']={'adequacy':receipt[1],'limitations':json.loads(receipt[2])}


def search_readings(query,*,index=INDEX,limit=10,lexical_only=False,hypotheses=False,encoder=None):
    import numpy as np
    if not 1<=limit<=100:raise ValueError('Bounded limit required')
    qvec=None
    if not lexical_only:
        from embeddings import Encoder
        qvec=(encoder or Encoder()).encode([query],query=True)[0]
    expression = lexical_expression(query)
    if not expression:
        raise ValueError('Search query must contain words')
    scores=Counter()
    with closing(read_only(index)) as db:
        db.row_factory = sqlite3.Row
        active=db.execute("select value from narrative_meta where key='version'").fetchone()
        if not active:return []
        criteria=("status='model_proposal' and "+_current_versions()) if hypotheses else "status in ('editorial_reading','single_reading')"
        if qvec is not None:
            cur=db.execute('select id,vector from narrative_arcs where '+criteria)
            while rows:=cur.fetchmany(512):
                matrix=np.frombuffer(b''.join(r['vector'] for r in rows),dtype='<f2').reshape(-1,384).astype('f')
                scores.update({r['id']:float(v) for r,v in zip(rows,matrix@qvec)})
        for rank,(eid,) in enumerate(db.execute("""select f.rowid from narrative_fts f cross join narrative_arcs a
              on a.id=f.rowid where narrative_fts match ? and ("""+criteria+""") order by rank limit ?""",
              (expression,max(100,limit))),1):
            scores[eid]+=.1/(1+.02*rank)
        result=[];seen_groups=set()
        for eid,score in scores.most_common():
            r=db.execute("""select a.*,s.title,s.author,s.url from narrative_arcs a join reading_sources s
                on s.source_id=a.source_id where a.id=?""",(eid,)).fetchone()
            arc=unpack(r['payload'])
            group=arc.get('equivalence_group')
            if group:
                key=(r['work_id'],group['id'])
                if key in seen_groups:continue
                seen_groups.add(key)
            result.append({'reading_id':eid,'canonical_work_id':r['work_id'],'source_id':r['source_id'],
               'source_hash':r['source_hash'],'title':r['title'],'author':r['author'],'source_url':r['url'],
               'status':r['status'],'result_kind':'narrative_reading','score':round(score,6),'reading':arc})
            if len(result)==limit:break
        credits = recorded_credits(db, result)
        if credits is not None:
            for row in result:
                row['source_attribution'] = credits.get((row['source_id'], row['source_hash']))
        if Path(index).resolve()==INDEX.resolve() and not hypotheses:
            add_source_assessments(result,INDEX.with_name('literary-queue.sqlite3'))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('query')
    parser.add_argument('--db', type=Path, default=INDEX)
    parser.add_argument('--limit', type=int, default=8)
    parser.add_argument('--semantic', action='store_true', help='Use locally downloaded multilingual E5 weights')
    args = parser.parse_args()
    try:
        results = search_readings(args.query, index=args.db, limit=args.limit,
                                  lexical_only=not args.semantic)
    except (ValueError, sqlite3.Error, OSError, ImportError) as error:
        parser.exit(2, f'Search error: {error}\n')
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
