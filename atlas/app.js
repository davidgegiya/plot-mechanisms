'use strict';

const $ = id => document.getElementById(id);
const nf = new Intl.NumberFormat('ru-RU');
const plurals = new Intl.PluralRules('ru');
function quantity(n, one, few, many) {
  return nf.format(n) + ' ' + ({one, few, many}[plurals.select(n)] || many);
}
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function button(text, className, onClick) {
  const b = element('button', text, className);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}
const titles = new Map(Object.entries({
  'The Master and Margarita':'Мастер и Маргарита','The Princess and the Goblin':'Принцесса и гоблин',
  'Pride and Prejudice':'Гордость и предубеждение','Heart of a Dog':'Собачье сердце','Emma':'Эмма',
  'Rebecca':'Ребекка','Jane Eyre':'Джейн Эйр','Hard Times':'Тяжёлые времена','The Count of Monte Cristo':'Граф Монте-Кристо',
  'Crime and Punishment':'Преступление и наказание','The Idiot':'Идиот','The Brothers Karamazov':'Братья Карамазовы',
  'War and Peace':'Война и мир','Anna Karenina':'Анна Каренина','The Invisible Man':'Человек-невидимка',
  'Les Misérables':'Отверженные','The Prisoner of Zenda':'Пленник Зенды','The Call of the Wild':'Зов предков',
  'White Fang':'Белый Клык','Great Expectations':'Большие надежды','Mansfield Park':'Мэнсфилд-парк',
  'Sense and Sensibility':'Разум и чувства','Persuasion':'Доводы рассудка','Northanger Abbey':'Нортенгерское аббатство',
  'Oliver Twist':'Оливер Твист','David Copperfield':'Дэвид Копперфильд','Nicholas Nickleby':'Николас Никльби',
  'A Tale of Two Cities':'Повесть о двух городах','The Adventures of Tom Sawyer':'Приключения Тома Сойера',
  'Adventures of Huckleberry Finn':'Приключения Гекльберри Финна',"Alice's Adventures in Wonderland":'Алиса в Стране чудес',
  'The Picture of Dorian Gray':'Портрет Дориана Грея','The Scarlet Letter':'Алая буква','Treasure Island':'Остров сокровищ',
  'The War of the Worlds':'Война миров','The Time Machine':'Машина времени','The Old Man and the Sea':'Старик и море',
  'Gone with the Wind':'Унесённые ветром','The History of Tom Jones, a Foundling':'История Тома Джонса, найдёныша','Hunger':'Голод','The Hill of Dreams':'Холм грёз','Wuthering Heights':'Грозовой перевал','The Three Musketeers':'Три мушкетёра','The Woman in White':'Женщина в белом',
  'The Moonstone':'Лунный камень','Little Women':'Маленькие женщины','The Secret Garden':'Таинственный сад',
  'Dracula':'Дракула','Moby Dick':'Моби Дик','Moby-Dick':'Моби Дик','Don Quixote':'Дон Кихот','The Great Gatsby':'Великий Гэтсби'
}));
const authors = new Map(Object.entries({
  'Mikhail Bulgakov':'Михаил Булгаков','George MacDonald':'Джордж Макдональд','Charlotte Brontë':'Шарлотта Бронте',
  'Knut Hamsun':'Кнут Гамсун','Daphne du Maurier':'Дафна дю Морье','Jane Austen':'Джейн Остин','Alexandre Dumas':'Александр Дюма',
  'Auguste Maquet':'Огюст Маке','Charles Dickens':'Чарльз Диккенс','Mark Twain':'Марк Твен','Lewis Carroll':'Льюис Кэрролл',
  'Fyodor Dostoyevsky':'Фёдор Достоевский','Fyodor Dostoevsky':'Фёдор Достоевский','Leo Tolstoy':'Лев Толстой','Victor Hugo':'Виктор Гюго','Jack London':'Джек Лондон',
  'H. G. Wells':'Герберт Уэллс','Anthony Hope':'Энтони Хоуп','Oscar Wilde':'Оскар Уайльд','Robert Louis Stevenson':'Роберт Льюис Стивенсон',
  'Jules Verne':'Жюль Верн','Arthur Conan Doyle':'Артур Конан Дойл','Agatha Christie':'Агата Кристи','Emily Brontë':'Эмили Бронте',
  'Wilkie Collins':'Уилки Коллинз','Bram Stoker':'Брэм Стокер','Herman Melville':'Герман Мелвилл',
  'Stephen King':'Стивен Кинг','P. G. Wodehouse':'Пелам Гренвилл Вудхаус','Georges Simenon':'Жорж Сименон',
  'Terry Pratchett':'Терри Пратчетт','Bernard Cornwell':'Бернард Корнуэлл','Dean Koontz':'Дин Кунц',
  'Edgar Rice Burroughs':'Эдгар Райс Берроуз','John Grisham':'Джон Гришэм','L. Frank Baum':'Лаймен Фрэнк Баум',
  'Philip K. Dick':'Филип К. Дик','Enid Blyton':'Энид Блайтон','Jacqueline Wilson':'Жаклин Уилсон',
  'Honoré de Balzac':'Оноре де Бальзак','Robert A. Heinlein':'Роберт Хайнлайн','Henry James':'Генри Джеймс',
  'James Patterson':'Джеймс Паттерсон','Anton Chekhov':'Антон Чехов','Anonymous':'Аноним'
}));
const titleOf = b => titles.get(b.title) || b.title;
const authorOf = b => (b.author || '').split(';').map(s => authors.get(s.trim()) || s.trim()).join(', ');
const fold = value => String(value || '').toLowerCase().replace(/ё/g,'е').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[’‘]/g,"'").trim();
const pageSize = 10;
const baseCaption = 'Нажмите на линию, чтобы сравнить ходы, или на книгу, чтобы перейти к её связям.';
const state = {book:'', reading:'', offset:0, selected:0, scope:'all'};
let catalog = [], bookMap = new Map(), catalogTag = '', catalogReady = null;
let directoryCatalog = null, authorMap = new Map();
let graph, overviewGraph, mapData, mapLoading, activeView='map', activeBook = null, request = null, generation = 0, catalogMode = 'read', shown = 45;
let pendingRefresh = false;
const phaseNames = {setup:'Исходная ситуация',pivot:'Поворот',payoff:'Последствие'};
const classNames = {curated:'Сопоставление по источникам',shared_move:'Сходная последовательность',shared_action:'Совпадающее действие',candidate:'Кандидат по сходству'};
function ellipsis(text,n) { return text.length <= n ? text : (text.slice(0,n-1).replace(/\s+\S*$/,'') || text.slice(0,n-1))+'…'; }
function explanation(p) {
  const e = p.explanation || {};
  return {...e,kind:p.via ? 'curated' : (e.kind || 'candidate')};
}
function isGeneric(e) {
  return !e.label || /^(Векторный кандидат|Сходство хода не установлено|Разбор действий недоступен|Сходство формулировок|Семантическ)/i.test(e.label);
}
function searchKeys(b) {
  const credits=(b.author_ids || []).map(id=>authorMap.get(id)).filter(Boolean);
  return fold([titleOf(b),b.title,authorOf(b),b.author,
    ...credits.flatMap(a=>[a.name,authors.get(a.name),...(a.aliases || [])])].join(' '));
}
function route() {
  const u = new URL(location.href);
  return {book:u.searchParams.get('book') || '',reading:u.searchParams.get('turn') || '',
    offset:Math.max(0,parseInt(u.searchParams.get('offset'),10) || 0),
    view:u.searchParams.get('view') || '',compare:u.searchParams.get('compare')||'',scope:u.searchParams.get('scope')==='matches'?'matches':'all',pair:u.searchParams.get('pair') || '',
    author:u.searchParams.get('author') || '', credit:u.searchParams.get('credit') || '',
    q:u.searchParams.get('q') || '', sort:u.searchParams.get('sort') || '',
    page:Math.max(1, Number.parseInt(u.searchParams.get('page'),10) || 1)};
}
function showView(view) {
  activeView=view;
  $('overview').hidden=view!=='map';
  $('workspace').hidden=view!=='book';
  $('directory').hidden=view!=='authors' && view!=='works';
  $('startup').hidden=true;
  for(const link of document.querySelectorAll('.main-nav [data-view-link]')) {
    if(link.dataset.viewLink===view) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
}
function isNormalClick(event) {
  return event.button===0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey;
}
function navigateAtlas(next, mode='push') {
  if(next.book) return loadBook(next,mode);
  if(next.view==='map') return openMap(mode);
  return openDirectory(next,mode);
}
async function openDirectory(next,mode) {
  const seq=++generation;
  if(request) request.abort();
  request=null;
  const previousView=activeView;
  showView(next.view);
  if(mode) {
    const url=new URL(location.pathname,location.origin);
    url.searchParams.set('view',next.view);
    for(const field of ['author','credit','q','sort']) {
      if(next[field]) url.searchParams.set(field,next[field]);
    }
    if(next.page>1) url.searchParams.set('page',next.page);
    if(url.href!==location.href) history[mode==='push'?'pushState':'replaceState'](null,'',url);
  }
  document.title=(next.view==='authors'?'Авторы':'Произведения')+' — Переплёт';
  if(mode==='push' || (mode==='replace' && previousView!==next.view)) window.scrollTo({top:0,behavior:'instant'});
  try {
    if(!directoryCatalog) await refreshCatalog();
    if(seq!==generation) return;
    renderDirectory(directoryCatalog,route(),navigateAtlas);
  } catch(error) {
    if(seq===generation) showProblem('Не удалось открыть каталог библиотеки.',()=>openDirectory(next,'replace'));
  }
}
function writeRoute(mode='replace') {
  if (!activeBook || state.book !== activeBook.book.id) return;
  const u = new URL(location.pathname, location.origin);
  u.searchParams.set('book',state.book);
  if (state.reading) u.searchParams.set('turn',state.reading);
  if (state.compare) u.searchParams.set('compare',state.compare);
  if (state.scope==='matches') u.searchParams.set('scope','matches');
  if (state.offset) u.searchParams.set('offset',state.offset);
  const p = activeBook.pairs[state.selected];
  if (p) u.searchParams.set('pair',p.left.id+'-'+p.right.id);
  if (mode==='push' && u.href!==location.href) history.pushState(null,'',u);
  else history.replaceState(null,'',u);
}
async function refreshCatalog() {
  if (catalogReady) return catalogReady;
  catalogReady = (async()=>{
    const headers = catalogTag ? {'If-None-Match':catalogTag} : {};
    const response = await fetch('/api/catalog',{headers,cache:'no-store'});
    if (response.status === 304) return false;
    if (!response.ok) throw Error('Не удалось открыть каталог');
    const d = await response.json();
    catalogTag = response.headers.get('ETag') || '';
    authorMap=new Map(d.authors.map(a=>[a.id,a]));
    catalog = d.books.map(b=>({...b,key:searchKeys(b)}));
    catalog.sort((a,b)=>titleOf(a).localeCompare(titleOf(b),'ru') || a.id.localeCompare(b.id));
    bookMap = new Map(catalog.map(b=>[b.id,b]));
    directoryCatalog={...d,books:catalog};
    const withReadings = catalog.filter(b=>b.count>0).length;
    $('coverage').textContent = quantity(catalog.length,'книга','книги','книг')+' в каталоге · с разборами '+nf.format(withReadings)+' · '+quantity(d.readings,'сюжетный ход','сюжетных хода','сюжетных ходов');
    if ($('catalog').open) listCatalog();
    return true;
  })();
  try{return await catalogReady}finally{catalogReady=null}
}
function listCatalog() {
  const terms = fold($('query').value).split(/\s+/).filter(Boolean);
  const bks = catalog.filter(b=>(catalogMode==='all'||b.count>0)&&terms.every(t=>b.key.includes(t)));
  const fragment = document.createDocumentFragment();
  for (const b of bks.slice(0,shown)) {
    const item = button(null,'catalog-item',()=>{ $('catalog').close(); loadBook({book:b.id},'push'); });
    const group = element('span',null,'row-text');
    group.append(element('span',titleOf(b),'row-title'),element('span',authorOf(b) || 'Автор не указан','row-sub'));
    item.append(group,element('span',b.count ? quantity(b.count,'ход','хода','ходов'):'Ожидает разбора','count'));
    fragment.append(item);
  }
  if (!bks.length) fragment.append(element('p','По этому запросу книг не найдено.','dialog-message'));
  $('catalog-items').replaceChildren(fragment);
  $('found').textContent = 'Найдено '+nf.format(bks.length);
  $('more-books').hidden = bks.length<=shown;
  $('catalog-read').setAttribute('aria-pressed',String(catalogMode==='read'));
  $('catalog-all').setAttribute('aria-pressed',String(catalogMode==='all'));
}
function openCatalog() {
  $('query').value=''; shown=45; listCatalog();
  if (!$('catalog').open) $('catalog').showModal();
  $('catalog-scroll').scrollTop=0; $('query').focus();
}
function searchReset() { shown=45; $('catalog-scroll').scrollTop=0; listCatalog(); }
function selectPair(index, {write=true,scroll=false}={}) {
  if (!activeBook?.pairs[index]) return;
  state.selected=index; graph.select(index); renderDetail();
  for (const row of $('pair-list').children) {
    if (row.dataset.index!=null) row.setAttribute('aria-pressed',String(Number(row.dataset.index)===index));
  }
  if (write) writeRoute();
  if (scroll && matchMedia('(max-width:690px)').matches) $('inspector').scrollIntoView({block:'start',behavior:'instant'});
}
function showProblem(msg, retry) {
  const start=$('startup');start.hidden=false;start.removeAttribute('aria-busy');
  start.replaceChildren(element('p',msg),button('Повторить','ghost',retry));
  $('workspace').hidden=true;$('overview').hidden=true;$('directory').hidden=true;
}
function externalLink(url, label, className) {
  let parsed;
  try { parsed = new URL(url); } catch { return null; }
  if (!['https:', 'http:'].includes(parsed.protocol)) return null;
  const a = element('a', label, className);
  a.href = parsed.href;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}
function attributionFor(rec) {
  const box = element('div', null, 'source-credit');
  const source = rec.source || {};
  const credit = source.attribution;
  const origin = externalLink(credit?.source_url || source.url, credit?.source_title ||
    (source.kind === 'original' ? 'Открыть оригинал' : 'Открыть пересказ'));
  if (origin) box.append(origin);
  if (!credit) {
    box.append(element('p', 'Лицензия на этот источник не указана.'));
    return box;
  }
  box.append(element('p', credit.creators));
  const sectionCredit = credit.reading_credits?.[rec.id];
  if (sectionCredit) box.append(element('p', sectionCredit));
  const collection = externalLink(credit.collection_url, credit.collection);
  const license = externalLink(credit.license_url, credit.license);
  if (collection) box.append(collection, document.createTextNode(' · '));
  box.append(license || document.createTextNode(credit.license));
  if (credit.revision) box.append(element('p', 'Редакция ' + credit.revision));
  if (credit.reference_edition_url) {
    const reference = externalLink(credit.reference_edition_url, 'Русское издание, по которому составлены заметки');
    if (reference) {
      const line = element('p');
      line.append(reference);
      box.append(line);
    }
  }
  if (credit.excerpt_changes) box.append(element('p', credit.excerpt_changes));
  if (credit.release_rights_basis) {
    const details = element('details');
    details.append(element('summary', 'Основание для публикации цитат'), element('p', credit.release_rights_basis));
    box.append(details);
  }
  return box;
}
function field(label,value){
  const p=element('p',null,'subfield');p.append(element('b',label),document.createTextNode(value));return p;
}
function evidence(rec) {
  const corroborated = rec.provenance?.evidence_role === 'corroborating_edition';
  const label = corroborated ? 'Ход подтверждён по другому изданию' : 'Разбор и источник';
  const d=element('details',null,'evidence'); d.append(element('summary',label));
  const body=element('div',null,'evidence-body');
  if (corroborated && rec.provenance.comparison) body.append(element('p', rec.provenance.comparison));
  if(rec.before) body.append(field('До поворота',rec.before));
  if(rec.action && rec.mechanism!==rec.action) body.append(field('Действие в разборе',rec.action));
  if(rec.stake) body.append(field('Что меняется',rec.stake));
  body.append(attributionFor(rec));
  for (const [k,name] of Object.entries(phaseNames)) {
    const refs=(rec.evidence || []).filter(e=>e.phase===k && e.text);
    if(!refs.length)continue;
    const sec=element('div',null,'source-phase');sec.append(element('strong',name+' · '+refs.map(r=>'№ '+r.unit).join(', ')));
    for(const r of refs){const quote=element('blockquote',r.text);sec.append(quote)}
    body.append(sec);
  }
  d.append(body);return d;
}
function endpoint(rec,side,description,match) {
  const sec=element('section',null,'endpoint'+(side==='right'?' second':''));
  const book=bookMap.get(rec.work_id) || rec;
  sec.append(element('div',(side==='left'?'В исходной книге':'В другой книге')+' · ход № '+rec.id,'excerpt-tag'));
  if(side==='left'){
    sec.append(element('h4',titleOf(book),'book-link'));
  }else{
    const b=button(null,'book-link',()=>loadBook({book:rec.work_id},'push'));
    b.setAttribute('aria-label','Открыть карту книги «'+titleOf(book)+'»');b.append(document.createTextNode(titleOf(book)+' '),element('span','↗','arrow'));sec.append(b);
  }
  const grounded=match.kind==='shared_action'||match.kind==='shared_move'
    ? match.matches?.find(m=>m.phase==='pivot'&&m[side])?.[side] : '';
  const pivot=rec.evidence?.find(unit=>unit.phase==='pivot'&&unit.text)?.text;
  const concrete=description||grounded||(rec.action!==rec.mechanism&&rec.action)||pivot||rec.action||rec.mechanism;
  sec.append(element('p',concrete,'action'));
  if (rec.source?.attribution) sec.append(attributionFor(rec));
  if(!description&&rec.mechanism&&fold(rec.mechanism)!==fold(concrete)){
    const reading=field('Ход в библиотеке',rec.mechanism);
    reading.classList.add('mechanism');sec.append(reading);
  }
  sec.append(evidence(rec));
  return sec;
}
function renderDetail() {
  const box=$('detail');box.replaceChildren(); const p=activeBook.pairs[state.selected];
  $('pair-ref').textContent=p?String(state.offset+state.selected+1).padStart(2,'0')+' / '+nf.format(activeBook.total):'';
  if(!p){
    box.append(element('h3',activeBook.readings.length?'Пара пока не найдена':'Книга ожидает разбора','pair-title'),
      element('p',activeBook.readings.length?'Для этого выбора в библиотеке пока нет подходящей пары.':'Книга есть в каталоге. Когда появится первый опубликованный сюжетный ход, здесь станут доступны сопоставления.','empty'));
    if(state.scope==='matches'&&activeBook.counts?.candidates)box.append(button('Посмотреть кандидатов','ghost',()=>loadBook({...state,scope:'all',offset:0,compare:''},'push')));
    if(activeBook.readings.length&&state.reading)box.append(button('Показать все ходы книги','ghost',()=>loadBook({book:state.book},'push')));
    return;
  }
  const e=explanation(p);
  const badge=element('span',classNames[e.kind]||classNames.candidate,'match-type '+e.kind);
  const heading=isGeneric(e)?'Два хода для сравнения':e.label;
  box.append(badge,element('h3',heading,'pair-title'));
  if(e.basis)box.append(element('p',e.basis,'pair-basis'));
  box.append(endpoint(p.left,'left',e.left_detail,e),endpoint(p.right,'right',e.right_detail,e));
  const d=element('details',null,'alignment');d.append(element('summary','Как найдена связь'));
  const dl=element('dl');dl.append(element('dt','Метод'),element('dd',classNames[e.kind]||classNames.candidate),
    element('dt','Близость описаний'),element('dd',Number(p.score).toLocaleString('ru-RU',{minimumFractionDigits:3,maximumFractionDigits:3})+' · косинус'));
  d.append(dl);
  for(const m of e.matches || []){
    if(m.left && m.right){d.append(field('В исходной книге',m.left),field('В другой книге',m.right))}
  }
  if (e.matches?.length) {
    d.append(attributionFor(p.left), attributionFor(p.right));
  }
  box.append(d);
}
function renderBook(pairId, animate=true) {
  const d=activeBook, b={...(bookMap.get(d.book.id) || {}), ...d.book};
  showView('book');
  $('all-neighbors').hidden=!state.compare;$('results-title').textContent=state.compare?'Пара с общей карты':'Связи книги';
  document.title=titleOf(b)+' — Переплёт';
  $('book-name').textContent=titleOf(b);
  const meta=$('book-meta');meta.replaceChildren();
  $('scope-all').setAttribute('aria-pressed',String(state.scope==='all'));
  $('scope-matches').setAttribute('aria-pressed',String(state.scope==='matches'));
  if(d.counts) $('scope-matches').textContent='Совпадения · '+nf.format(d.counts.matches);
  const credits=(b.author_ids || bookMap.get(b.id)?.author_ids || []).map(id=>authorMap.get(id)).filter(Boolean);
  if(credits.length) {
    const names=element('span');
    for(const author of credits) {
      if(names.childNodes.length) names.append(', ');
      const link=element('a',authors.get(author.name) || author.name);
      link.href='?'+new URLSearchParams({view:'works',author:author.id});
      link.onclick=e=>{if(isNormalClick(e)){e.preventDefault();navigateAtlas({view:'works',author:author.id})}};
      names.append(link);
    }
    meta.append(names,element('i'));
  } else meta.append(element('span',b.authorship_status === 'anonymous' ? 'Опубликовано анонимно' : b.authorship_status === 'unresolved' ? 'Авторство не установлено/спорно' : (authorOf(b) || 'Автор не указан')),element('i'));
  meta.append(element('span',quantity(b.count,'сюжетный ход','сюжетных хода','сюжетных ходов')));
  if(Number.isInteger(b.source_count)) meta.append(element('i'),element('span',quantity(b.source_count,'источник','источника','источников')));
  if(b.title!==titleOf(b)){meta.append(element('i'),element('span',b.title))}
  let bibliography=$('book-bibliography');
  if(!bibliography){bibliography=element('details',null,'book-bibliography');bibliography.id='book-bibliography';meta.after(bibliography)}
  bibliography.replaceChildren();
  const sources=(b.authorship_evidence || []).map(item=>({item, link:externalLink(item.url, 'Открыть источник')})).filter(x=>x.link);
  bibliography.hidden=!sources.length && !b.authorship_note;
  if(sources.length || b.authorship_note){
    bibliography.append(element('summary','Об авторстве'));
    if(b.authorship_note) bibliography.append(element('p', b.authorship_note));
    const list=element('ul');
    for(const {item,link} of sources){const li=element('li');li.append(link);if(item.note)li.append(document.createTextNode(' — '+item.note));list.append(li)}
    bibliography.append(list);
  }
  const turns=$('turn');turns.replaceChildren(new Option('Все ходы книги',''));
  for(const r of d.readings)turns.add(new Option('№ '+r.id+' · '+r.label,String(r.id)));
  turns.value=state.reading;turns.disabled=!d.readings.length;
  const curr=d.pairs.findIndex(p=>p.left.id+'-'+p.right.id===pairId);state.selected=Math.max(0,curr);
  const rows=document.createDocumentFragment();
  d.pairs.forEach((p,i)=>{
    const e=explanation(p);const row=button(null,'pair-row',()=>selectPair(i,{scroll:true}));row.dataset.index=i;
    const group=element('span',null,'row-text');const title=element('span',titleOf(bookMap.get(p.right.work_id)||p.right),'row-title');title.append(element('small',e.kind==='candidate'?'кандидат':'совпадение','row-kind'));group.append(title,
      element('span',isGeneric(e)?ellipsis(p.right.action||p.right.mechanism,112):e.label,'row-sub'));
    row.append(element('span',String(d.offset+i+1).padStart(2,'0'),'row-num'),group,element('span','↗','row-arrow'));
    row.setAttribute('aria-pressed',String(i===state.selected));rows.append(row);
  });
  if(!d.pairs.length)rows.append(element('p','Пока нет связей для выбранных ходов.','empty'));
  $('pair-list').replaceChildren(rows);
  $('total').textContent=quantity(d.total,'сопоставление','сопоставления','сопоставлений');
  $('map-count').textContent=d.pairs.length?'На карте '+quantity(new Set(d.pairs.map(p=>p.right.work_id)).size,'сосед','соседа','соседей'):'';
  $('map-caption').textContent=baseCaption;
  $('prev').disabled=state.offset===0;$('next').disabled=state.offset+d.pairs.length>=d.total;
  $('pages').hidden=d.total<=pageSize;
  $('page-label').textContent=(d.offset+1)+'–'+(d.offset+d.pairs.length)+' из '+nf.format(d.total);
  const mapPairs=d.pairs.map(p=>({...p,label:!isGeneric(explanation(p))?explanation(p).label:'Сравнить ходы № '+p.left.id+' и № '+p.right.id,right:{...p.right,title:titleOf(bookMap.get(p.right.work_id)||p.right)}}));
  graph.show({book:{...b,title:titleOf(b)},pairs:mapPairs,selected:state.selected},{animate});
  renderDetail();
}
async function loadBook(input,historyMode='replace',quiet=false) {
  const id=input.book||'';
  if(!id)return;
  const seq=++generation;
  if(request)request.abort();
  request=new AbortController();
  const reading=String(input.reading||''),offset=Math.max(0,Number(input.offset)||0);
  const scope=input.scope==='matches'?'matches':'all', compare=String(input.compare||'');
  const params=new URLSearchParams({id,offset,limit:pageSize,scope});
  if(reading)params.set('reading',reading);
  const previousBook=activeBook?.book.id;
  if(!quiet){
    if(activeView==='map') $('world-caption').textContent='Открываем выбранную книгу…';
    if(activeView==='authors' || activeView==='works'){
      $('directory').hidden=true;$('startup').hidden=false;$('startup').textContent='Открываем книгу…';
    }
    $('workspace').setAttribute('aria-busy','true');
    if(!activeBook&&activeView!=='map'){$('startup').hidden=false;$('startup').textContent='Открываем книгу…'}
    else {$('map-caption').textContent='Открываем связи книги…'}
  }
  try{
    const options={signal:request.signal,cache:'no-store'};
    const [response,pinned]=await Promise.all([fetch('/api/book?'+params,options),compare&&reading?fetch('/api/pair?'+new URLSearchParams({left:reading,right:compare}),options):null]);
    const d=await response.json();
    if(pinned){
      const p=await pinned.json();
      if(!pinned.ok||p.left?.work_id!==id)throw Error('Эта пара ходов больше не доступна.');
      d.pairs=[p];d.offset=0;d.total=1;
    }
    if(seq!==generation)return;
    if(!response.ok)throw Error(d.error||'Не удалось открыть книгу');
    if(offset && !d.pairs.length) return loadBook({...input,offset:Math.max(0,Math.floor((d.total-1)/pageSize)*pageSize)},historyMode,quiet);
    Object.assign(state,{book:id,reading,offset:d.offset,scope,compare,selected:0});activeBook=d;
    renderBook(input.pair,!quiet);writeRoute(historyMode);
    if(historyMode==='push' && previousBook!==id)window.scrollTo({top:0,behavior:'instant'});
  }catch(error){
    if(seq!==generation||error.name==='AbortError')return;
    showProblem(error.message,()=>loadBook(input,historyMode));
  }finally{
    if(seq===generation){$('workspace').removeAttribute('aria-busy');request=null;}
  }
}
async function poll() {
  if(document.hidden||request||mapLoading)return;
  try{
    if(await refreshCatalog())pendingRefresh=true;
    if(activeView==='map'){
      await refreshMap();pendingRefresh=false;return;
    }
    if(activeView==='authors' || activeView==='works'){
      if(pendingRefresh) renderDirectory(directoryCatalog,route(),navigateAtlas);
      pendingRefresh=false;return;
    }
    if(pendingRefresh&&activeBook&&!$('catalog').open&&!document.querySelector('#detail details[open]')){
      pendingRefresh=false;await loadBook(route(),'replace',true);
    }
  }catch{/* Retain the current reading while the local database is busy. */}
}
async function start() {
  if(location.protocol==='file:'){
    const startup=$('startup');const a=element('a','Открыть библиотеку в браузере');a.href='http://127.0.0.1:8743/';
    startup.replaceChildren(a,element('p','Для запуска откройте «Открыть библиотеку.command» в папке проекта.','empty'));
    const ping=new Image();ping.onload=()=>location.replace(a.href);ping.src=a.href+'favicon.svg';
    return;
  }
  const [{AtlasGraph},{OverviewGraph}]=await Promise.all([import('./graph.js'),import('./overview.js')]);
  overviewGraph=new OverviewGraph($('world'),{onBook:id=>loadBook({book:id},'push'),
    onPair:e=>loadBook({book:e.a,reading:String(e.left),compare:String(e.right)},'push'),
    onHover:text=>{$('world-caption').textContent=text||worldHint}});
  $('world-minus').onclick=()=>overviewGraph.zoom(.82);$('world-plus').onclick=()=>overviewGraph.zoom(1.24);$('world-fit').onclick=()=>overviewGraph.fit();
  $('world-query').oninput=renderWorldList;
  $('world-query').onkeydown=e=>{if(e.key==='Enter')$('world-list').querySelector('button')?.click()};
  document.querySelectorAll('[data-view-link], .brand').forEach(link=>{
    link.onclick=e=>{if(isNormalClick(e)){e.preventDefault();navigateAtlas({view:link.dataset.viewLink || 'map'})}};
  });
  $('all-neighbors').onclick=()=>loadBook({book:state.book,reading:state.reading},'push');
  graph=new AtlasGraph($('network'),{
    onSelectBook:id=>{if(id!==state.book)loadBook({book:id},'push')},
    onSelectPair:i=>selectPair(i,{scroll:true}),
    onHover:text=>{$('map-caption').textContent=text||baseCaption;}
  });
  $('catalog-open').onclick=openCatalog;$('change-book').onclick=openCatalog;
  $('catalog-close').onclick=()=>$('catalog').close();
  $('catalog').addEventListener('click',e=>{const r=$('catalog').getBoundingClientRect();if(e.target===$('catalog')&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))$('catalog').close()});
  $('query').oninput=searchReset;
  $('catalog-read').onclick=()=>{catalogMode='read';searchReset()};
  $('catalog-all').onclick=()=>{catalogMode='all';searchReset()};
  $('more-books').onclick=()=>{shown+=70;listCatalog()};
  $('query').onkeydown=e=>{if(e.key==='Enter')$('catalog-items').querySelector('button')?.click()};
  document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();if($('catalog').open)$('catalog').close();else openCatalog()}});
  $('minus').onclick=()=>graph.zoom(.83);$('plus').onclick=()=>graph.zoom(1.22);$('fit').onclick=()=>graph.fit();
  $('turn').onchange=()=>loadBook({book:state.book,reading:$('turn').value,scope:state.scope},'push');
  $('scope-all').onclick=()=>loadBook({...state,scope:'all',offset:0,compare:''},'push');
  $('scope-matches').onclick=()=>loadBook({...state,scope:'matches',offset:0,compare:''},'push');
  $('prev').onclick=()=>loadBook({...state,offset:Math.max(0,state.offset-pageSize)},'push');
  $('next').onclick=()=>loadBook({...state,offset:state.offset+pageSize},'push');
  await refreshCatalog();
  const openRoute=()=>{
    const r=route();
    if(r.view==='authors' || r.view==='works') return openDirectory(r);
    return r.book&&r.view!=='map'?loadBook(r):openMap('replace');
  };
  await openRoute();
  window.addEventListener('popstate',openRoute);
  window.addEventListener('focus',poll);
  setInterval(poll,45000);
}
const worldHint='Точка открывает книгу, линия — два конкретных хода. На внешнем кольце расположены книги без показанной связи.';
function renderWorldList() {
  const q=fold($('world-query').value), words=q.split(/\s+/).filter(Boolean);
  const rows=(mapData?.nodes||[]).filter(n=>words.every(w=>(bookMap.get(n.id)?.key||fold(n.title)).includes(w)))
    .sort((a,b)=>q?titleOf(a).localeCompare(titleOf(b),'ru'):b.degree-a.degree||b.count-a.count||a.id.localeCompare(b.id));
  const list=$('world-list');list.replaceChildren();
  rows.slice(0,8).forEach(n=>{
    const b=bookMap.get(n.id)||n, row=button(null,'catalog-item',()=>loadBook({book:n.id},'push'));
    const text=element('span',null,'row-text');text.append(element('span',titleOf(b),'row-title'),element('span',authorOf(b),'row-sub'));
    row.append(text,element('span',quantity(n.count,'ход','хода','ходов'),'count'));
    row.onpointerenter=row.onfocus=()=>overviewGraph.select(n.id);
    row.onpointerleave=row.onblur=()=>overviewGraph.select(rows[0]?.id||null);
    list.append(row);
  });
  if(!rows.length)list.append(element('p','Среди книг с разборами совпадений нет.','empty'));
  overviewGraph.select(rows[0]?.id||null);
}
async function refreshMap(){
  if(mapLoading)return mapLoading;
  mapLoading=(async()=>{
    const res=await fetch('/api/overview',{cache:'no-store'});
    if(!res.ok)throw Error('Не удалось открыть карту библиотеки');
    const data=await res.json();
    if(mapData?.version===data.version)return;
    mapData=data;
    $('overview-figures').textContent=quantity(data.nodes.length,'книга с разборами','книги с разборами','книг с разборами')+' · на карте '+quantity(data.edges.length,'связь','связи','связей')+' по общим действиям и редакторским сопоставлениям';
    overviewGraph.show({nodes:data.nodes.map(n=>({...n,title:titleOf(bookMap.get(n.id)||n)})),edges:data.edges});
    renderWorldList();
  })();
  try{await mapLoading}finally{mapLoading=null}
}
async function openMap(mode){
  const seq=++generation;if(request)request.abort();request=null;
  showView('map');
  document.title='Карта библиотеки — Переплёт';$('world-caption').textContent=worldHint;
  if(mode==='push'&&location.search!=='?view=map')history.pushState(null,'','?view=map');
  window.scrollTo({top:0,behavior:'instant'});
  try{
    await refreshMap();
    if(seq!==generation)return;
    if((mapData?.nodes.length||0)>50&&(mapData?.edges.length||0)<10)setTimeout(()=>{if(activeView==='map')refreshMap().catch(()=>{})},1200);
  }catch(error){if(seq===generation)showProblem(error.message,()=>openMap('replace'))}
}
start().catch(()=>showProblem('Не удалось открыть локальную библиотеку.',()=>location.reload()));
