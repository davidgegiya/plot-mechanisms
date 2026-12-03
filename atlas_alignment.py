"""Conservative, inspectable alignment of two atlas records; no network or scores.

This is lexical/dependency evidence, not an inferred causal template. A shared
move needs two distinct grounded predicate/argument matches, in pivot and payoff.
A single grounded action is shared_action; thematic matches remain candidates.
"""
from functools import lru_cache
import re

# Small linguistic normalization, independent of titles, IDs, authors and pairs.
_VERBS = {'murder':'kill', 'slay':'kill', 'wed':'marry', 'purchase':'buy',
          'liberate':'free', 'imprison':'jail', 'disclose':'reveal', 'reject':'refuse'}
_OBJECTS = {'cash':'money', 'fund':'money', 'funds':'money'}
_RU = {'propose':'Предложение', 'kill':'Убийство', 'marry':'Брак', 'buy':'Покупка', 'sell':'Продажа',
       'free':'Освобождение', 'jail':'Заключение', 'steal':'Кража',
       'reveal':'Раскрытие', 'refuse':'Отказ', 'rescue':'Спасение',
       'save':'Спасение', 'lose':'Потеря', 'pay':'Платёж', 'return':'Возвращение',
       'leave':'Уход', 'destroy':'Уничтожение', 'burn':'Сожжение',
       'find':'Обнаружение', 'inherit':'Наследование', 'escape':'Побег'}
_GENERIC = {'person','man','woman','people','thing','something','someone','one',
            'other','it','he','she','they','him','her','them','this','that',
            'way','time','life','day','year','hand','part','step','head','eye','face','door','voice','look','foot','spinning','whirling','credit','hour','minute','second','month','moment','week'}
_LIGHT = {'be','have','do','get','make','take','say','tell','seem','know','think',
          'believe','want','try','hope','plan','intend','appear','feel','spend','put','set','come','go','turn','stand','sit','move','hold','pass','reach','follow','remain','continue','use','let','keep','become'}
_UNCERTAIN = {'may','might','could','would','should','must','can'}
_OBJECT_RU = {'proposal':'предложение', 'inheritance':'наследство', 'letter':'письмо', 'secret':'тайна', 'debt':'долг', 'money':'деньги', 'marriage':'брак', 'evidence':'улики', 'will':'завещание', 'house':'дом'}

def _label_object(event):
    words=event['object'].split()
    if words==['marriage','proposal']:return 'предложение брака'
    if len(words)==1 and words[0] in _OBJECT_RU:return _OBJECT_RU[words[0]]
    return '«'+event['object']+'»'


def _label_action(event):
    verb,prep,obj,_=event['key']
    if verb=='refuse' and event['object'] in {'marriage proposal','marriage'}:
        return 'Отказ от предложения брака'
    if verb=='propose' and obj=='marriage':return 'Предложение руки и сердца'
    if verb in _RU and not prep:return _RU[verb]+': '+_label_object(event)
    # Unknown verbs remain visible, rather than disappearing behind a noun.
    return 'Действие: «'+' '.join(x for x in (verb,prep,event['object']) if x)+'»'


_TOKEN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")


@lru_cache(maxsize=1)
def _nlp():
    import spacy
    return spacy.load('en_core_web_sm', exclude=['ner', 'textcat'])


@lru_cache(maxsize=2048)
def _parse(text):
    return _nlp()(text)


_NOMINAL = {'refusal':'refuse','rejection':'refuse','payment':'pay','repayment':'pay',
            'murder':'kill','marriage':'marry','proposal':'propose','disclosure':'reveal',
            'sale':'sell','purchase':'buy','rescue':'rescue','escape':'escape'}


def _core_terms(doc):
    return {_VERBS.get(_NOMINAL.get(t.lemma_.lower(),t.lemma_.lower()),
                       _NOMINAL.get(t.lemma_.lower(),t.lemma_.lower()))
            for t in doc if t.pos_ in {'VERB','NOUN'}}


def _central(event, terms):
    # Broad source excerpts contain incidental motion: require an anchor in the
    # actual nominated mechanism/action, not merely somewhere in its evidence.
    obj=event['key'][2]
    return event['verb'] in terms or _NOMINAL.get(obj,obj) in terms


def _segments(record):
    result=[]
    for key in ('mechanism','action','before','stake'):
        text=record.get(key)
        if isinstance(text,str) and text.strip():
            result.append(dict(text=text,field=key,phase=None,unit=None))
    for e in record.get('evidence') or ():
        if isinstance(e,dict) and isinstance(e.get('text'),str) and e['text'].strip():
            result.append(dict(text=e['text'],field='evidence',phase=e.get('phase'),unit=e.get('unit')))
    return result


def _uncertain(verb):
    # Embedded propositions, negation, and modals do not establish an event.
    if verb.dep_ in {'xcomp','ccomp','advcl','relcl'}:
        return True
    if any(t.lemma_.lower() in {'promise','plan','intention','hope','wish','attempt','threat','rumor','rumour','pretend','imagine','believe','suspect'} for t in verb.ancestors):
        return True
    scope=list(verb.children)
    if verb.dep_=='conj':scope+=list(verb.head.children)
    return any(t.dep_=='neg' or t.lower_ in _UNCERTAIN for t in scope)


def _events(seg, doc=None):
    if doc is None:doc=_parse(seg['text'])
    events=[]
    for v in doc:
        if v.pos_!='VERB' or v.lemma_.lower() in _LIGHT or _uncertain(v):continue
        verb=_VERBS.get(v.lemma_.lower(),v.lemma_.lower())
        targets=[t for t in v.children if t.dep_ in {'dobj','obj','attr','nsubjpass'}]
        if v.lemma_.lower() in {'die','resign','disappear','survive','escape'}:
            targets += [t for t in v.children if t.dep_=='nsubj']
        # Prepositional targets retain the preposition: pay for != pay to.
        for prep in v.children:
            if prep.dep_=='prep':
                targets += [t for t in prep.children if t.dep_=='pobj']
        for target in targets:
            if target.pos_ not in {'NOUN'}:continue
            obj=_OBJECTS.get(target.lemma_.lower(),target.lemma_.lower())
            if obj in _GENERIC:continue
            modifiers=tuple(sorted(t.lemma_.lower() for t in target.children
                             if t.dep_ in {'compound','amod'} and t.pos_ in {'NOUN','ADJ'}))
            prep=target.head.lower_ if target.dep_=='pobj' else ''
            # Keep argument restrictions (e.g. false evidence vs evidence).
            key=(verb,prep,obj,modifiers)
            sent=v.sent
            events.append(dict(key=key,verb=verb,object=' '.join((*modifiers,obj)),
                               quote=seg['text'][sent.start_char:sent.end_char],**seg))
    return events


def _match(a,b,phase):
    return dict(left=a['quote'],right=b['quote'],left_field=a['field'],
                right_field=b['field'],left_unit=a['unit'],right_unit=b['unit'],
                phase=phase,action=a['verb'],object=a['object'],preposition=a['key'][1],
                basis='same_predicate_and_argument')


def _phase_matches(left,right,phase):
    matches=[]
    for a in left:
        if a['phase']!=phase:continue
        for b in right:
            if b['phase']==phase and a['key']==b['key']:
                matches.append((a,b))
    return matches


def _anchors(left,right):
    """Quote real noun anchors, prioritizing mechanisms; never call them moves."""
    found=[];seen=set()
    for a in left:
        da=_parse(a['text'])
        words={t.lemma_.lower():t for t in da if t.pos_=='NOUN'
               and t.lemma_.lower() not in _GENERIC and not t.is_stop}
        for b in right:
            for t in _parse(b['text']):
                word=t.lemma_.lower()
                if t.pos_!='NOUN' or word not in words or word in seen:continue
                seen.add(word);s=words[word]
                found.append(dict(left=s.sent.text,right=t.sent.text,
                                  left_field=a['field'],right_field=b['field'],
                                  left_unit=a['unit'],right_unit=b['unit'],
                                  anchor=word,basis='shared_noun_only'))
                if len(found)==3:return found
    return found


@lru_cache(maxsize=4096)
def _prepared(segments):
    ss=[dict(text=t,field=f,phase=p,unit=u) for t,f,p,u in segments]
    terms=set().union(*(_core_terms(_parse(s['text'])) for s in ss if s['field'] in {'mechanism','action'}))
    events=[e for s in ss for e in _events(s) if _central(e,terms)]
    return dict(segments=ss,events=events,
                pivot_keys=frozenset(e['key'] for e in events if e['phase']=='pivot'),
                payoff_keys=frozenset(e['key'] for e in events if e['phase']=='payoff'))


def prepare_record(record):
    """Cached features for cheap set-intersection ranking; treat as read-only.

    Call once per distinct reading, then intersect pivot_keys to screen pairs.
    No parser work is repeated by explain_pair for a prepared record.
    """
    return _prepared(tuple((s['text'],s['field'],s['phase'],s['unit']) for s in _segments(record)))


def prepare_pivots(records):
    """Bulk pivot-key index, aligned to input order, no persistent Doc cache.

    nlp.pipe runs bounded batches in this process only. The identical _events
    extractor is shared with prepare_record, so prefilter keys cannot drift.
    Caller owns record storage and resulting frozensets; this helper does not
    retain them. Missing local parser errors propagate to the indexer.
    """
    keys=[set() for _ in records]
    core=[set() for _ in records]
    def inputs():
        for i, record in enumerate(records):
            for seg in _segments(record):
                if seg['phase']=='pivot' or seg['field'] in {'mechanism','action'}:
                    yield seg['text'], (i,seg)
    for doc, (i,seg) in _nlp().pipe(inputs(), as_tuples=True, batch_size=32, n_process=1):
        if seg['field'] in {'mechanism','action'}:
            core[i].update(_core_terms(doc))
        else:
            keys[i].update(event['key'] for event in _events(seg,doc) if _central(event,core[i]))
    return [frozenset(k) for k in keys]


def explain_pair(left, right):
    """Explain two backend records without mutating them or trusting cosine.

    Returns kind, Russian label/basis, exact source matches, method. No confidence
    probability is supplied: this deterministic rule has not been calibrated.
    ``shared_action`` means one grounded predicate/argument match.
    ``shared_move`` means matched textual actions in two phases, not equivalent
    motivations, roles, agency, morality, or causality. English fields/evidence
    are expected; unsupported languages safely yield only literal anchors.
    """
    ls,rs=_segments(left),_segments(right)
    try:
        le=prepare_record(left)['events']
        revents=prepare_record(right)['events']
        pivots=_phase_matches(le,revents,'pivot')
        payoffs=_phase_matches(le,revents,'payoff')
        for a,b in pivots:
            for c,d in payoffs:
                # Repetition of the same event across annotated phases isn't a turn.
                if a['key']==c['key'] or a['quote']==c['quote'] or b['quote']==d['quote']:continue
                return dict(kind='shared_move',
                    label=_label_action(a)+'; исход: '+_label_action(c),
                    basis='В обеих записях совпали действие с объектом в повороте и другое действие с объектом в исходе. Цитаты ниже показывают эти два звена; мотивы, роли участников и причинная связь этим не установлены.',
                    matches=[_match(a,b,'pivot'),_match(c,d,'payoff')],
                    method='dependency_predicate_argument_two_phases_v1')
        for a,b in pivots:
            return dict(kind='shared_action',label=_label_action(a),
                basis='В повороте обеих записей прямо названы одно действие и его объект. Общий исход и одинаковые мотивы не установлены; сопоставлено только это действие.',
                matches=[_match(a,b,'pivot')],method='dependency_partial_v1')
        anchors=_anchors(ls,rs)
        names=', '.join('«'+m['anchor']+'»' for m in anchors)
        return dict(kind='candidate',label=('Общие опоры: '+names if anchors else 'Сходство хода не установлено'),
            basis=('В текстах найдены общие предметы или темы. Совпадение действия и изменения по фазам не подтверждено.' if anchors else 'В этих полях не найдены сопоставимые действия с объектами или содержательные словесные опоры. Основание сближения пары по этим данным объяснить нельзя.'),
            matches=anchors,method='literal_anchors_v1')
    except (ImportError,OSError) as exc:
        # Missing local parser is a visible reduction in capability, no download.
        return dict(kind='candidate',label='Разбор действий недоступен',
                    basis='Локальный синтаксический анализатор не загружен; общий ход не установлен.',
                    matches=[],method='unavailable',reason=type(exc).__name__)
