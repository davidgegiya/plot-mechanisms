"""Resolve textual evidence against release metadata or the local source registry."""
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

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


CHAPTER_NOTE_TERMS='Pereplet editorial factual notes; referenced edition rights reserved'
PRIMARY_PASSAGE_EDITIONS=('pg-passages:','se-chapters:')
PARTIAL_EDITIONS=('pereplet:chapter-notes:',*PRIMARY_PASSAGE_EDITIONS)


def standard_chapter_reference(rid,url):
    file=r'[A-Za-z0-9_-]+\.xhtml'
    match=re.fullmatch(r'se-chapters:([a-z0-9_-]+)@([a-f0-9]{40}):([a-f0-9]{64}):('+file+r'(?:,'+file+r')*):trl=([^:]{0,400})',rid or '')
    if not match:return None
    repo,revision,parent,files,translator=match.groups()
    base=f'https://github.com/standardebooks/{repo}/blob/{revision}/src/epub/'
    files=files.split(',')
    if url!=base+'content.opf' or len(files)!=len(set(files)):return None
    return dict(revision=revision,parent_text_sha256=parent,chapter_files=files,
                chapter_urls=[base+'text/'+file for file in files],translator_credit=unquote(translator))


def gutenberg_passage_reference(rid,url):
    m=re.fullmatch(r'pg-passages:(\d+)@([a-f0-9]{64}):([a-f0-9]{64}):p(\d+-\d+(?:,\d+-\d+)*):trl=([^:]{0,400})',rid or '')
    if not m or url!=f'https://www.gutenberg.org/ebooks/{m[1]}.txt.utf-8':return None
    bounds=[list(map(int,p.split('-'))) for p in m[4].split(',')]
    if any(end<start or (i and start<=bounds[i-1][1]) for i,(start,end) in enumerate(bounds)):return None
    return dict(publication=m[1],raw_sha256=m[2],parent_text_sha256=m[3],original_paragraphs=bounds,
                translator_credit=unquote(m[5]))

# Paragraph indices count the zero-based literal double-newline divisions of the delimited transcription.
GUTENBERG_COMMENTARIES = {
    '3005': ('Tom Swift and His Airship', 'Victor Appleton',
             '0c719bbe72c8097e17ff197fd7a730a419fa1faea1d26636fef136035d6684cd'),
    '60100': ('Anthony Trollope; His Work, Associates and Literary Originals', 'Thomas Hay Sweet Escott',
              '415f6a6d1fc3b4ee7f83b55e882b2ef7da15fe2d1cdaa2d51e848ca0d8b58055'),
}


def commentary_reference(rid,url):
    m=re.fullmatch(r'pg-commentary:(\d+)@([a-f0-9]{64}):p(\d+)-(\d+)',rid or '')
    if not m or url!=f'https://www.gutenberg.org/ebooks/{m[1]}.txt.utf-8':return None
    if m[1] not in GUTENBERG_COMMENTARIES or int(m[3])>int(m[4]):return None
    title,creator,sha=GUTENBERG_COMMENTARIES[m[1]]
    if sha!=m[2]:return None
    return dict(donor_title=title,creator=creator,donor_sha256=sha,publication=m[1],
                first_paragraph=int(m[3]),last_paragraph=int(m[4]))


def chapter_note_reference(rid,url):
    match=re.fullmatch(r'pereplet:chapter-notes:(Q\d+):([a-f0-9]{64}):((?:\d+|E)\.\d+-\d+(?:,(?:\d+|E)\.\d+-\d+)*)',rid or '')
    if not match or not source_hosts(url) or not urlsplit(url).path.lower().endswith('.pdf'):return None
    pages=[]
    for part in match[3].split(','):
        section,bounds=part.split('.');first,last=map(int,bounds.split('-'))
        if first<1 or last<first:return None
        pages.append(dict(section='Epilogue' if section=='E' else 'Chapter '+section,first_pdf_page=first,last_pdf_page=last,
                          url=url.split('#')[0]+'#page='+str(first)))
    if url!=pages[0]['url']:return None
    return dict(work_item=match[1],reference_pdf_sha256=match[2],references=pages)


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
    if rid.startswith('se-chapters:'):
        ref=standard_chapter_reference(rid,url)
        if not ref or label!='Standard Ebooks source text US public domain; SE contributions CC0-1.0':return None
        creators=author+('; translation by '+ref['translator_credit'] if ref['translator_credit'] else '')
        credit.update(creators=creators,collection='Selected chapters from Standard Ebooks',
                      collection_url='https://standardebooks.org/contribute/collections-policy',
                      license='Public domain in the United States; Standard Ebooks contributions CC0-1.0',
                      license_url='https://creativecommons.org/publicdomain/zero/1.0/',
                      excerpt_changes='Selected complete chapters of the pinned edition. Coordinates refer to their normalized transcription.',**ref)
        return credit
    if rid.startswith('pg-passages:'):
        ref=gutenberg_passage_reference(rid,url)
        if not ref or label!='Public domain in the USA.':return None
        creators=author+('; translation by '+ref['translator_credit'] if ref['translator_credit'] else '')
        credit.update(creators=creators,collection='Selected passages from the Project Gutenberg edition',
                      collection_url='https://www.gutenberg.org/ebooks/'+ref['publication'],license='Public domain in the United States',
                      license_url=None,excerpt_changes='Selected primary passages only. Zero-based paragraph ranges refer to literal double-newline divisions in the normalized, delimited transcription. Whitespace is normalized.',**ref)
        return credit
    if rid.startswith('pg-commentary:'):
        ref=commentary_reference(rid,url)
        if not ref or label!='Public domain in the USA.':return None
        credit.update(creators=ref['creator'],collection=ref['donor_title'],collection_url='https://www.gutenberg.org/ebooks/'+ref['publication'],
                      license='Public domain in the United States',license_url=None,excerpt_changes='Selected paragraphs about the target work in the named volume. Whitespace normalized.',**ref)
        return credit
    if label==CHAPTER_NOTE_TERMS and (reference:=chapter_note_reference(rid,url)):
        credit.update(creators='Pereplet (Codex editorial factual notes); cited work by '+author,
                      collection='Pereplet chapter evidence notes',collection_url=None,license=label,license_url=None,
                      excerpt_changes='Offsets locate independently written English descriptions. Page links identify the consulted edition; its prose is not reproduced.',**reference)
        return credit
    warner=re.fullmatch(r'warner:libraryofworldsb30newy:p(\d+):n(\d+)',rid)
    if warner and label=='Public domain in the United States' and url==f'https://archive.org/details/libraryofworldsb30newy/page/n{warner[2]}/mode/1up':
        credit.update(creators='Charles Dudley Warner (editor), Hamilton Wright Mabie, Lucia Gilbert Runkle and George Henry Warner (associate editors)',
                      collection='Library of the World’s Best Literature, volume XXX, Synopses of Noted Books (1898)',
                      collection_url='https://archive.org/details/libraryofworldsb30newy',license=label,license_url=None,
                      excerpt_changes='Selected passages from the OCR transcription. Line breaks, hyphenation and whitespace were normalized. Scan page linked.')
        return credit
    keller=re.fullmatch(r'keller:readersdigestofb00kell_0:p(\d+):n(\d+)',rid)
    if keller and label=='Public domain in the United States' and url==f'https://archive.org/details/readersdigestofb00kell_0/page/n{keller[2]}/mode/1up':
        credit.update(creators='Helen Rex Keller (editor)',collection='The Reader’s Digest of Books (Macmillan, January 1922)',
                      collection_url='https://archive.org/details/readersdigestofb00kell_0',license=label,license_url=None,
                      excerpt_changes='Selected excerpts from a bounded article in the printed edition. OCR whitespace and broken words were normalized. Scan page linked.')
        return credit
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
        if (revision and re.fullmatch(r'enwiki:\d+(?:@'+revision+'|:'+revision+':plot)',rid)
                and re.match(r'^CC[ -]BY-SA[ -]4\.0\b', label)):
            credit.update(collection='English Wikipedia', collection_url=WIKIMEDIA,
                          license='CC-BY-SA-4.0', license_url=CC4_URL)
            return credit
    languages = {'de': 'German', 'fr': 'French', 'es': 'Spanish', 'ru': 'Russian', 'it': 'Italian',
                 'pl':'Polish', 'pt':'Portuguese', 'nl':'Dutch', 'uk':'Ukrainian', 'sv':'Swedish',
                 'cs':'Czech','fi':'Finnish','hu':'Hungarian','ro':'Romanian','ca':'Catalan',
                 'no':'Norwegian Bokmål','el':'Greek','zh':'Chinese','ja':'Japanese',
                 'bg':'Bulgarian','sr':'Serbian','hr':'Croatian','sk':'Slovak','da':'Danish',
                 'tr':'Turkish','vi':'Vietnamese','he':'Hebrew','ml':'Malayalam','ta':'Tamil',
                 'bn':'Bengali','hi':'Hindi','ur':'Urdu','id':'Indonesian','fa':'Persian',
                 'ar':'Arabic','ko':'Korean','uz':'Uzbek','hy':'Armenian','mk':'Macedonian','ka':'Georgian',
                 'gl':'Galician','cy':'Welsh','az':'Azerbaijani','et':'Estonian',
                 'sq':'Albanian','eu':'Basque','ms':'Malay','bs':'Bosnian','be':'Belarusian'}
    lang = host.split('.')[0]
    if (lang in ('de','it','fr','es') and host==lang+'.wikipedia.org' and label=='CC-BY-SA-4.0'
            and re.fullmatch(r'tell-me-again:v1:Q\d+:original:'+lang,rid)
            and (re.fullmatch(r'\d+',query.get('curid',[''])[0]) or urlsplit(url).path.startswith('/wiki/'))):
        credit.update(creators=languages[lang]+' Wikipedia contributors',
                      collection='Tell Me Again! v1 (Hans Ole Hatzel and Chris Biemann)',collection_url=TMA,
                      license=label,license_url=CC4_URL)
        return credit
    if (host=='es.wikisource.org' and revision and label=='CC-BY-SA-4.0'
            and re.fullmatch(r'eswikisource:\d+@'+revision+r'\+[0-9a-f]{64}',rid)):
        credit.update(creators=author+'; Spanish Wikisource contributors',collection='Spanish Wikisource',
                      collection_url=WIKIMEDIA,license=label,license_url=CC4_URL,
                      excerpt_changes='Excerpts from a transcription. Each source unit identifies its page revision, credited writer and contributor history.')
        return credit
    if (lang in languages and host == lang + '.wikipedia.org' and revision
            and re.fullmatch(lang + r'wiki:\d+@' + revision, rid) and label == 'CC-BY-SA-4.0'):
        collection = languages[lang] + ' Wikipedia'
        credit.update(creators=collection+' contributors', collection=collection,
                      collection_url=WIKIMEDIA, license=label, license_url=CC4_URL)
        return credit
    eltec=re.fullmatch(r'eltec:([A-Za-z0-9_-]+)@([0-9a-f]{40})',rid)
    if (eltec and host=='raw.githubusercontent.com' and label=='CC BY 4.0'
            and re.fullmatch(r'/COST-ELTeC/ELTeC-[a-z0-9-]+/'+eltec[2]+r'/level[01]/'
                             +re.escape(eltec[1])+r'(?:_[A-Za-z0-9_.-]+)?\.xml',urlsplit(url).path)):
        credit.update(creators=author+'; COST Action Distant Reading for European Literary History / ELTeC',
                      collection='European Literary Text Collection',collection_url='https://distantreading.github.io/ELTeC/',
                      revision=eltec[2],license=label,license_url='https://creativecommons.org/licenses/by/4.0/',
                      excerpt_changes='Excerpts from the pinned TEI text, normalized for whitespace and textual divisions. The linked TEI header credits the edition contributors.')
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
                   for label, sid in sorted(matches)]
        if credits and all(credits[0] == credit for credit in credits):
            result[key] = credits[0]
        elif credits and all(credits):
            terms = [{k:v for k,v in credit.items() if k!='upstream_id'} for credit in credits]
            if all(term==terms[0] for term in terms):
                result[key] = dict(credits[0],upstream_aliases=sorted({c['upstream_id'] for c in credits}))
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
