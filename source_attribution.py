"""Resolve textual evidence against release metadata or the local source registry."""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

CMU = 'https://www.cs.cmu.edu/~dbamman/booksummaries.html'
TMA = 'https://github.com/uhh-lt/tell-me-again'
WIKIMEDIA = 'https://foundation.wikimedia.org/wiki/Terms_of_Use#7._Licensing_of_Content'
CMU_LICENSE = 'CC-BY-SA-3.0-US'
CMU_LICENSE_URL = 'https://creativecommons.org/licenses/by-sa/3.0/us/'
CC4_URL = 'https://creativecommons.org/licenses/by-sa/4.0/'
PHASES = ('setup', 'pivot', 'payoff')
LIBRARY_QUERIES = (
    ('library.sqlite3', '''SELECT source_hash, source_url, license, source_id
                           FROM works WHERE source_hash IN ({})'''),
    ('enriched-sources.sqlite3', '''SELECT source_hash, source_url, license, source_id
                                   FROM external_sources WHERE source_hash IN ({})'''),
)


def read_only(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)


def source_hosts(url):
    parsed = urlsplit(url)
    return parsed.hostname if parsed.scheme == 'https' and not parsed.username and not parsed.password else ''


def attribution(source_id, title, author, url, license_label, registry_id):
    """The registry ID disambiguates similarly labelled licenses and collections."""
    host = source_hosts(url)
    query = parse_qs(urlsplit(url).query)
    revision = next(iter(query.get('oldid', [])), '')
    if not revision.isdigit():
        revision = ''
    label = license_label or ''
    rid = registry_id or ''
    credit = {'source_id': source_id, 'source_title': title, 'source_url': url,
              'upstream_id': rid, 'revision': revision or None,
              'excerpt_changes': 'Selected excerpts from the plot summary; source whitespace may be normalized. Plot-turn readings are separate editorial interpretations.'}
    if host == 'en.wikipedia.org':
        credit['creators'] = 'English Wikipedia contributors'
        if rid.startswith('cmu:wikipedia:') and label in ('CC-BY-SA-3.0', CMU_LICENSE):
            credit.update(collection='CMU Book Summary Dataset (David Bamman and Noah A. Smith)',
                          collection_url=CMU, license=CMU_LICENSE, license_url=CMU_LICENSE_URL)
            return credit
        if label == 'CC-BY-SA-4.0' and rid.startswith('tell-me-again:'):
            credit.update(collection='Tell Me Again! v1 (Hans Ole Hatzel and Chris Biemann)',
                          collection_url=TMA, license='CC-BY-SA-4.0', license_url=CC4_URL)
            return credit
        if rid.startswith('enwiki:') and re.match(r'^CC[ -]BY-SA[ -]4\.0\b', label):
            credit.update(collection='English Wikipedia', collection_url=WIKIMEDIA,
                          license='CC-BY-SA-4.0', license_url=CC4_URL)
            return credit
    if 'Standard Ebooks' in label and host == 'github.com':
        credit.update(creators=author, collection='Standard Ebooks',
                      collection_url='https://standardebooks.org/contribute/collections-policy',
                      license='Public domain in the United States; Standard Ebooks contributions CC0-1.0',
                      license_url='https://creativecommons.org/publicdomain/zero/1.0/',
                      excerpt_changes='Selected excerpts from the identified edition; source whitespace may be normalized.')
        return credit
    if 'public domain in the usa' in label.lower() and host in ('www.gutenberg.org', 'github.com'):
        credit.update(creators=('Arthur Mee and J. A. Hammerton (editors)' if rid.startswith('pg-digest:') else author),
                      collection='Project Gutenberg', collection_url='https://www.gutenberg.org/policy/permission',
                      license='Public domain in the United States', license_url=None,
                      excerpt_changes='Selected excerpts from the identified edition; source whitespace may be normalized.')
        return credit
    return None


def read_registries(directory, hashes):
    hashes = sorted(set(hashes))
    result = {}
    for filename, sql in LIBRARY_QUERIES:
        path = directory / filename
        if not path.is_file() or not hashes:
            continue
        with closing(read_only(path)) as db:
            if len(hashes) > 400:
                wanted = set(hashes)
                query = sql.replace(' WHERE source_hash IN ({})', '')
                rows = (r for r in db.execute(query) if r[0] in wanted)
            else:
                rows = db.execute(sql.format(','.join('?' for _ in hashes)), hashes)
            for h, url, label, sid in rows:
                result.setdefault((h, url), set()).add((label, sid))
    return result


def resolve(rows, registry):
    result = {}
    for row in rows:
        key = (row['source_id'], row['source_hash'])
        matches = registry.get((row['source_hash'], row['url']), ())
        credits = [attribution(row['source_id'], row['title'], row['author'], row['url'], label, sid)
                   for label, sid in matches]
        if credits and all(credits[0] == credit for credit in credits):
            result[key] = credits[0]
    return result


def recorded_credits(db, rows):
    """Return None if the portable DB's attribution table is absent."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='source_attribution' AND type='table'").fetchone():
        return None
    ids = sorted({row['source_id'] for row in rows})
    credits = {}
    for start in range(0, len(ids), 400):
        batch = ids[start:start + 400]
        placeholders = ','.join('?' for _ in batch)
        for sid, h, record in db.execute(
            f'SELECT source_id, source_hash, record FROM source_attribution WHERE source_id IN ({placeholders})',
            batch,
        ):
            credits[sid, h] = json.loads(record)
    return credits
