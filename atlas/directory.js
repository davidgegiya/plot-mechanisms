'use strict';

const renderDirectory = (() => {
  const pageSize = 25;
  const collator = new Intl.Collator('ru', {numeric: true, sensitivity: 'base'});
  let cachedCatalog;
  let authorsById;
  let authorRows;
  let workRows;
  let current;
  let navigate;
  const returnTargets = new Map();
  let authorOrigin;

  function personName(person) {
    return authorOf({author: person.name}) || person.name;
  }

  function prepare(catalog) {
    if (cachedCatalog === catalog) return;
    authorsById = new Map(catalog.authors.map(person => [person.id, person]));
    authorRows = catalog.authors.map(person => ({
      item: person, label: personName(person),
      key: fold([personName(person), person.name, ...(person.aliases || [])].join(' ')),
      books: person.book_count, moves: person.reading_count, sources: person.source_count,
    }));
    workRows = catalog.books.map(book => {
      const names = book.author_ids.map(id => authorsById.get(id)).filter(Boolean);
      return {
        item: book, label: titleOf(book), key: fold([
          titleOf(book), book.title, book.author, authorOf(book),
          ...names.flatMap(person => [personName(person), person.name, ...(person.aliases || [])]),
        ].join(' ')),
        moves: book.count, sources: book.source_count,
      };
    });
    cachedCatalog = catalog;
  }

  function address(route) {
    const params = new URLSearchParams();
    if (route.book) {
      params.set('book', route.book);
    } else {
      params.set('view', route.view);
      for (const key of ['author', 'credit', 'q', 'sort']) {
        if (route[key]) params.set(key, route[key]);
      }
      if (route.page > 1) params.set('page', route.page);
    }
    return '?' + params;
  }

  function link(text, route, className) {
    const a = element('a', text, className);
    a.href = address(route);
    a.addEventListener('click', event => {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (a.dataset.entry) {
        returnTargets.set(current.view, {url: address(current), entry: a.dataset.entry});
        if (current.view === 'authors') authorOrigin = {id: a.dataset.entry, route: current};
      }
      navigate(route, 'push');
    });
    return a;
  }

  function mount(root) {
    root.innerHTML = `
      <header class="dir-header">
        <div id="dir-parent"></div>
        <h1 id="dir-title"></h1>
        <p class="dir-original" id="dir-original" hidden></p>
      </header>
      <dl id="dir-stats" class="dir-stats"></dl>
      <div class="dir-tools">
        <label class="search-box dir-search">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="m15 15 5 5"/></svg>
          <input id="dir-query" type="search" autocomplete="off" spellcheck="false">
        </label>
        <label class="dir-sort-label">Сортировка <select id="dir-sort"></select></label>
      </div>
      <div class="dir-summary">
        <span id="dir-results" role="status"></span>
        <span id="dir-uncredited"></span>
      </div>
      <table class="dir-table" aria-labelledby="dir-title">
        <thead><tr id="dir-columns"></tr></thead><tbody id="dir-body"></tbody>
      </table>
      <div id="dir-empty" class="dir-empty" hidden></div>
      <nav id="dir-pages" class="dir-pages" aria-label="Страницы каталога"></nav>`;
    const input = $('dir-query');
    input.addEventListener('input', event => {
      if (!event.isComposing) navigate({...current, q: input.value, page: 1}, 'replace');
    });
    input.addEventListener('compositionend', () => {
      if (input.value !== current.q) navigate({...current, q: input.value, page: 1}, 'replace');
    });
    $('dir-sort').addEventListener('change', event => {
      navigate({...current, sort: event.target.value, page: 1}, 'push');
    });
  }

  function metric(label, value) {
    const start = element('div', null, 'dir-stat');
    start.append(element('dt', label), element('dd', nf.format(value)));
    return start;
  }

  function sortOptions(isAuthors) {
    const options = isAuthors ? [['books', 'Больше произведений'], ['books-asc', 'Меньше произведений']] : [];
    options.push(['name', 'По алфавиту'], ['name-desc', 'В обратном алфавитном порядке'],
      ['moves', 'Больше сюжетных ходов'], ['moves-asc', 'Меньше сюжетных ходов'],
      ['sources', 'Больше источников'], ['sources-asc', 'Меньше источников']);
    return options;
  }

  function ordered(rows, sort) {
    const [column, direction] = sort.split('-');
    return rows.sort((a, b) => {
      const names = collator.compare(a.label, b.label) || collator.compare(a.item.id, b.item.id);
      if (column === 'name') return direction === 'desc' ? -names : names;
      const diff = direction === 'asc' ? a[column] - b[column] : b[column] - a[column];
      return diff || names;
    });
  }

  function titleCell(row, isAuthors) {
    const cell = element('th', null, 'dir-title-cell');
    cell.scope = 'row';
    const dest = isAuthors ? {view: 'works', author: row.item.id} : {book: row.item.id};
    const name = link(row.label, dest, 'dir-title-link');
    name.dataset.entry = row.item.id;
    cell.append(name);
    const original = isAuthors ? row.item.name : row.item.title;
    if (original !== row.label) cell.append(element('span', original, 'dir-source-name'));
    return cell;
  }

  function authorLinks(book) {
    const cell = element('td', null, 'dir-credit-cell');
    const people = book.author_ids.map(id => authorsById.get(id)).filter(Boolean);
    if (!people.length) {
      const credit = book.authorship_status === 'anonymous' ? 'Опубликовано анонимно' : book.authorship_status === 'unresolved' ? 'Авторство не установлено/спорно' : (authorOf(book) || 'Автор не указан');
      cell.append(element('span', credit, 'dir-no-credit'));
      return cell;
    }
    people.forEach((person, i) => {
      if (i) cell.append(document.createTextNode(', '));
      cell.append(link(personName(person), {view: 'works', author: person.id}, 'dir-credit-link'));
    });
    return cell;
  }

  function numberCell(value, className) {
    return element('td', nf.format(value), 'dir-num ' + className);
  }

  function renderRows(rows, isAuthors, maxBooks) {
    const fragment = document.createDocumentFragment();
    for (const row of rows) {
      const tr = element('tr');
      tr.append(titleCell(row, isAuthors));
      if (isAuthors) {
        const count = numberCell(row.books, 'dir-book-count');
        const bar = element('span', null, 'dir-bar');
        bar.setAttribute('aria-hidden', 'true');
        bar.style.setProperty('--share', (100 * row.books / Math.max(1, maxBooks)) + '%');
        count.prepend(bar);
        tr.append(count);
      } else {
        tr.append(authorLinks(row.item));
      }
      tr.append(numberCell(row.moves, 'dir-move-count'), numberCell(row.sources, 'dir-source-count'));
      fragment.append(tr);
    }
    $('dir-body').replaceChildren(fragment);
  }

  function renderPages(page, total) {
    const nav = $('dir-pages');
    nav.replaceChildren();
    nav.hidden = total < 2;
    if (nav.hidden) return;
    const jump = (label, next, cls) => link(label, {...current, page: next}, cls);
    const previous = page > 1 ? jump('← Назад', page - 1, 'ghost') : element('span', '← Назад', 'ghost dir-inactive');
    const following = page < total ? jump('Далее →', page + 1, 'ghost') : element('span', 'Далее →', 'ghost dir-inactive');
    const numbers = element('div', null, 'dir-page-numbers');
    const list = [...new Set([1, page - 1, page, page + 1, total])].filter(n => n > 0 && n <= total).sort((a, b) => a - b);
    list.forEach((n, i) => {
      if (i && n > list[i - 1] + 1) numbers.append(element('span', '…', 'dir-dots'));
      const item = n === page ? element('span', nf.format(n), 'dir-page-current') : jump(nf.format(n), n, 'dir-page-link');
      item.setAttribute('aria-label', 'Страница ' + nf.format(n));
      if (n === page) item.setAttribute('aria-current', 'page');
      numbers.append(item);
    });
    nav.append(previous, numbers, following);
  }

  return function renderDirectory(catalog, route, onNavigate) {
    prepare(catalog);
    const root = $('directory');
    if (!$('dir-query')) mount(root);
    current = route;
    navigate = onNavigate;
    const isAuthors = route.view === 'authors';
    const creditFilter = !isAuthors && ['missing', 'reviewed', 'anonymous', 'unresolved'].includes(route.credit) ? route.credit : '';
    const missing = creditFilter === 'missing';
    const specified = !isAuthors && !creditFilter && !!route.author;
    const author = specified ? authorsById.get(route.author) : null;
    const scoped = specified || !!creditFilter;
    const filterTitles = {missing: 'Без указанного автора', reviewed: 'Проверенные произведения', anonymous: 'Опубликовано анонимно', unresolved: 'Авторство не установлено/спорно'};
    const title = isAuthors ? 'Авторы' : creditFilter ? filterTitles[creditFilter] : specified ? (author ? personName(author) : 'Автор не найден') : 'Произведения';
    const parent = $('dir-parent');
    parent.replaceChildren();
    parent.hidden = !scoped;
    if (scoped) {
      const list = creditFilter ? {view: 'works'} : authorOrigin?.id === route.author ? authorOrigin.route : {view: 'authors'};
      parent.append(link(creditFilter ? '← Все произведения' : '← Все авторы', list, 'dir-parent-link'));
    }
    $('dir-title').textContent = title;
    const original = $('dir-original');
    original.hidden = !author || title === author.name;
    original.textContent = original.hidden ? '' : author.name;

    let base = isAuthors ? authorRows : workRows;
    if (specified) base = author ? workRows.filter(row => row.item.author_ids.includes(author.id)) : [];
    if (missing) base = workRows.filter(row => row.item.author_ids.length === 0);
    if (creditFilter === 'reviewed') base = workRows.filter(row => ['identified', 'anonymous', 'unresolved'].includes(row.item.authorship_status));
    if (creditFilter === 'anonymous' || creditFilter === 'unresolved') base = workRows.filter(row => row.item.authorship_status === creditFilter);
    const totals = scoped
      ? author || {book_count: base.length, reading_count: base.reduce((n, r) => n + r.moves, 0), source_count: base.reduce((n, r) => n + r.sources, 0)}
      : catalog.stats;
    const stats = $('dir-stats');
    stats.replaceChildren();
    if (!scoped) stats.append(metric('Авторов', totals.author_count));
    stats.append(metric('Произведений', totals.book_count), metric('Сюжетных ходов', totals.reading_count), metric('Источников', totals.source_count));

    const input = $('dir-query');
    const q = route.q || '';
    if (input.value !== q) input.value = q;
    input.placeholder = isAuthors ? 'Поиск по имени автора' : scoped ? 'Поиск по названию' : 'Название или имя автора';
    input.setAttribute('aria-label', input.placeholder);
    const sortSelect = $('dir-sort');
    const options = sortOptions(isAuthors);
    if (sortSelect.dataset.view !== route.view) {
      sortSelect.replaceChildren(...options.map(([value, label]) => new Option(label, value)));
      sortSelect.dataset.view = route.view;
    }
    const sort = options.some(([value]) => value === route.sort) ? route.sort : options[0][0];
    sortSelect.value = sort;
    const terms = fold(q).split(/\s+/).filter(Boolean);
    const filtered = ordered(base.filter(row => terms.every(term => row.key.includes(term))), sort);
    const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
    const page = Math.min(pages, Math.max(1, Math.floor(Number(route.page) || 1)));
    const start = (page - 1) * pageSize;

    $('dir-results').textContent = filtered.length
      ? nf.format(start + 1) + '–' + nf.format(Math.min(start + pageSize, filtered.length)) + ' из ' +
        quantity(filtered.length, ...(isAuthors ? ['автора', 'авторов', 'авторов'] : ['произведения', 'произведений', 'произведений']))
      : 'Совпадений нет';
    const credits = $('dir-uncredited');
    credits.replaceChildren();
    if (!scoped) {
      for (const [filter, label, count] of [
        ['reviewed', 'Проверено', catalog.stats.reviewed_books],
        ['anonymous', 'Опубликовано анонимно', catalog.stats.anonymous_books],
        ['unresolved', 'Авторство не установлено/спорно', catalog.stats.unresolved_books],
        ['missing', 'Без указанного автора', catalog.stats.uncredited_books],
      ]) {
        if (count) credits.append(link(label + ' · ' + nf.format(count), {view: 'works', credit: filter}, 'dir-unknown-link'));
      }
    }

    const columns = isAuthors ? ['Автор', 'Произведения', 'Ходы', 'Источники'] : ['Произведение', 'Автор', 'Ходы', 'Источники'];
    const sortKeys = isAuthors ? ['name', 'books', 'moves', 'sources'] : ['name', '', 'moves', 'sources'];
    const headers = columns.map((name, i) => {
      const th = element('th', name);
      th.scope = 'col';
      if (i >= (isAuthors ? 1 : 2)) th.className = 'dir-num';
      if (sortKeys[i] === sort.split('-')[0]) th.setAttribute('aria-sort', sort === 'name' || sort.endsWith('-asc') ? 'ascending' : 'descending');
      return th;
    });
    $('dir-columns').replaceChildren(...headers);
    root.dataset.list = isAuthors ? 'authors' : 'works';
    const top = isAuthors ? base.reduce((n, r) => Math.max(n, r.books), 0) : 0;
    renderRows(filtered.slice(start, start + pageSize), isAuthors, top);
    const empty = $('dir-empty');
    empty.hidden = filtered.length > 0;
    empty.replaceChildren();
    if (!empty.hidden) {
      empty.append(element('p', specified && !author ? 'В текущем каталоге нет записи для этого автора.' : q ? 'По вашему запросу ничего не найдено.' : 'В этом списке пока нет произведений.'));
      if (q) empty.append(link('Сбросить поиск', {...current, q: '', page: 1}, 'dir-parent-link'));
    }
    renderPages(page, pages);
    const returnTarget = returnTargets.get(route.view);
    if (returnTarget?.url === address(route)) {
      const match = [...$('dir-body').querySelectorAll('a[data-entry]')].find(a => a.dataset.entry === returnTarget.entry);
      returnTargets.delete(route.view);
      if (match) requestAnimationFrame(() => {
        if (match.isConnected && !root.hidden) {
          match.focus({preventScroll: true});
          match.scrollIntoView({block: 'nearest', behavior: 'instant'});
        }
      });
    }
  };
})();
