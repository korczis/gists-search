/* Gist Mirror search UI.
 *
 * One interface, two backends:
 *   static  MiniSearch over a prebuilt metadata index -- what GitHub Pages serves
 *   meili   Meilisearch, with a second index of section-level chunks -- local only
 *
 * The static build carries no file content: 873 of the 965 gists are secret, so
 * the deployed payload is deliberately metadata about documents, not documents.
 */
(() => {
  const CFG = window.GISTS_CONFIG;
  const PAGE = 25;

  const $ = (id) => document.getElementById(id);
  const el = (html) => {
    const t = document.createElement('template');
    t.innerHTML = html.trim();
    return t.content.firstElementChild;
  };
  const escapeHtml = (s) => String(s ?? '').replace(/[&<>"]/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  const fold = (term) =>
    term.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();

  const FACETS = [
    { key: 'kind', label: 'Kind' },
    { key: 'language', label: 'Language' },
    { key: 'visibility', label: 'Visibility' },
    { key: 'extension', label: 'Extension', limit: 12 },
  ];

  const state = {
    q: '', mode: 'files', sort: '', limit: PAGE,
    filters: { kind: new Set(), language: new Set(), visibility: new Set(), extension: new Set() },
  };

  /* ---------- static backend (MiniSearch) ---------- */

  const staticBackend = {
    name: 'static',
    modes: ['files'],
    docs: [],
    index: null,

    async init() {
      const [docs, summary] = await Promise.all([
        fetch(CFG.dataUrl).then((r) => r.json()),
        fetch(CFG.summaryUrl).then((r) => r.json()).catch(() => null),
      ]);
      this.docs = docs;
      this.byId = new Map(docs.map((d) => [d.id, d]));
      this.summary = summary;
      this.index = new MiniSearch({
        fields: ['title', 'description', 'filename', 'outlineText', 'gist_id'],
        storeFields: ['id'],
        searchOptions: { prefix: true, fuzzy: 0.15, boost: { title: 3, description: 2, filename: 2 } },
        extractField: (doc, field) =>
          field === 'outlineText' ? (doc.outline || []).join(' › ') : doc[field],
        // Half this corpus is Czech: fold diacritics at index and query time so
        // "muchomurka" finds "Muchomůrka".
        processTerm: fold,
        tokenize: (text) => text.split(/[\s\-_/.,;:!?()[\]{}'"«»„“”…]+/u).filter(Boolean),
      });
      this.index.addAll(docs);
      return summary;
    },

    matches(doc) {
      for (const { key } of FACETS) {
        const chosen = state.filters[key];
        if (chosen.size && !chosen.has(doc[key])) return false;
      }
      return true;
    },

    async search() {
      const started = performance.now();
      let hits;
      let terms = [];
      if (state.q.trim()) {
        const raw = this.index.search(state.q, { combineWith: 'AND' });
        terms = [...new Set(raw.flatMap((r) => r.terms))];
        hits = raw.map((r) => this.byId.get(r.id)).filter((d) => d && this.matches(d));
      } else {
        hits = this.docs.filter((d) => this.matches(d));
        hits.sort((a, b) => (b.updated_iso || '').localeCompare(a.updated_iso || ''));
      }

      if (state.sort === 'updated_desc') hits = [...hits].sort((a, b) => b.updated_iso.localeCompare(a.updated_iso));
      if (state.sort === 'updated_asc') hits = [...hits].sort((a, b) => a.updated_iso.localeCompare(b.updated_iso));
      if (state.sort === 'words_desc') hits = [...hits].sort((a, b) => b.words - a.words);

      // Facet counts come from the set that survives every OTHER group's filters,
      // so a group never hides its own alternatives.
      const facets = {};
      for (const { key } of FACETS) {
        const others = FACETS.filter((f) => f.key !== key);
        const pool = (state.q.trim()
          ? this.index.search(state.q, { combineWith: 'AND' }).map((r) => this.byId.get(r.id)).filter(Boolean)
          : this.docs
        ).filter((doc) => others.every(({ key: k }) => !state.filters[k].size || state.filters[k].has(doc[k])));
        const counts = {};
        for (const doc of pool) counts[doc[key]] = (counts[doc[key]] || 0) + 1;
        facets[key] = counts;
      }

      return {
        total: hits.length,
        ms: Math.round(performance.now() - started),
        hits: hits.slice(0, state.limit),
        facets,
        terms,
      };
    },
  };

  /* ---------- meilisearch backend ---------- */

  const meiliBackend = {
    name: 'meilisearch',
    modes: ['files', 'chunks'],

    async init() {
      const response = await fetch(`${CFG.meiliUrl}/indexes/${CFG.meiliIndex}/stats`,
        { headers: { Authorization: `Bearer ${CFG.meiliKey}` } });
      if (!response.ok) throw new Error('meilisearch unreachable');
      const stats = await response.json();
      return { files: stats.numberOfDocuments, gists: null };
    },

    filterExpression() {
      return FACETS
        .filter(({ key }) => state.filters[key].size)
        .map(({ key }) => '(' + [...state.filters[key]].map((v) => `${key} = "${v}"`).join(' OR ') + ')')
        .join(' AND ');
    },

    async search() {
      const index = state.mode === 'chunks' ? `${CFG.meiliIndex}_chunks` : CFG.meiliIndex;
      const sortMap = {
        updated_desc: ['updated_at:desc'], updated_asc: ['updated_at:asc'], words_desc: null,
      };
      const body = {
        q: state.q,
        limit: state.limit,
        filter: this.filterExpression() || undefined,
        sort: sortMap[state.sort] || undefined,
        facets: FACETS.map((f) => f.key),
        attributesToHighlight: ['title', 'description', 'text', 'content', 'section'],
        attributesToCrop: state.mode === 'chunks' ? ['text'] : ['content'],
        cropLength: 60,
        highlightPreTag: '\uE000',
        highlightPostTag: '\uE001',
      };
      const response = await fetch(`${CFG.meiliUrl}/indexes/${index}/search`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${CFG.meiliKey}` },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error(await response.text());
      const result = await response.json();
      return {
        total: result.estimatedTotalHits,
        ms: result.processingTimeMs,
        hits: result.hits,
        facets: result.facetDistribution || {},
        terms: [],
      };
    },
  };

  /* ---------- rendering ---------- */

  let backend = staticBackend;

  // Meilisearch wraps matches in private-use sentinels; escape first, then mark,
  // so nothing in a gist can inject markup.
  const fromSentinels = (s) =>
    escapeHtml(s).split('\uE000').join('<mark>').split('\uE001').join('</mark>');

  const highlightTerms = (text, terms) => {
    let out = escapeHtml(text);
    if (!terms.length) return out;
    const pattern = new RegExp(`(${terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi');
    return out.replace(pattern, '<mark>$1</mark>');
  };

  const KIND_STYLE = {
    report: 'bg-purple-100 text-purple-800 dark:bg-purple-900/40 dark:text-purple-300',
    note: 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-300',
    code: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300',
    transcript: 'bg-blue-100 text-blue-800 dark:bg-blue-900/40 dark:text-blue-300',
    readme: 'bg-cyan-100 text-cyan-800 dark:bg-cyan-900/40 dark:text-cyan-300',
    data: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300',
    log: 'bg-orange-100 text-orange-800 dark:bg-orange-900/40 dark:text-orange-300',
    config: 'bg-teal-100 text-teal-800 dark:bg-teal-900/40 dark:text-teal-300',
  };
  const kindClass = (k) => KIND_STYLE[k] || 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-300';

  const badge = (text, cls) =>
    `<span class="inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium ${cls}">${escapeHtml(text)}</span>`;

  function card(hit, terms) {
    const f = hit._formatted || {};
    const title = f.title ? fromSentinels(f.title) : highlightTerms(hit.title || hit.filename, terms);
    const description = hit.description
      ? (f.description ? fromSentinels(f.description) : highlightTerms(hit.description, terms))
      : '';
    const snippet = f.text || f.content ? fromSentinels((f.text || f.content).trim()) : '';
    const outline = (hit.outline || []).slice(0, 6);
    const section = hit.section ? `<p class="mt-1 font-mono text-[11px] text-slate-500 dark:text-slate-400">${escapeHtml(hit.section)}</p>` : '';

    return `
      <article class="rounded-xl border border-slate-200 bg-white p-4 shadow-xs transition hover:border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:hover:border-slate-600">
        <div class="flex items-start justify-between gap-3">
          <h2 class="min-w-0 text-sm font-semibold leading-snug">
            <a href="${hit.url}" target="_blank" rel="noopener" class="text-blue-700 hover:underline dark:text-blue-400">${title}</a>
          </h2>
          <div class="flex shrink-0 gap-1">
            ${badge(hit.kind, kindClass(hit.kind))}
            ${hit.language && hit.language !== 'unknown' ? badge(hit.language, 'bg-slate-100 text-slate-600 dark:bg-slate-700 dark:text-slate-300') : ''}
          </div>
        </div>
        ${section}
        ${description ? `<p class="mt-1.5 text-sm text-slate-600 dark:text-slate-300">${description}</p>` : ''}
        ${snippet ? `<pre class="mt-2 max-h-32 overflow-hidden whitespace-pre-wrap rounded-lg bg-slate-50 p-2.5 font-mono text-[12px] leading-relaxed text-slate-600 dark:bg-slate-900/60 dark:text-slate-400">${snippet}</pre>` : ''}
        ${outline.length ? `<div class="mt-2 flex flex-wrap gap-1">${outline.map((h) =>
            `<span class="rounded border border-slate-200 px-1.5 py-0.5 text-[11px] text-slate-500 dark:border-slate-600 dark:text-slate-400">${escapeHtml(h)}</span>`).join('')}</div>` : ''}
        <div class="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-slate-500 tabular-nums dark:text-slate-400">
          <button class="copy hover:text-blue-600 dark:hover:text-blue-400" data-path="${escapeHtml(hit.gist_id + '/' + hit.filename)}" title="Copy local path">${escapeHtml(hit.gist_id)}/${escapeHtml(hit.filename)}</button>
          <span class="${hit.visibility === 'public' ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'}">${hit.visibility}</span>
          ${hit.words ? `<span>${hit.words.toLocaleString()} words</span>` : ''}
          ${hit.reading_minutes ? `<span>${hit.reading_minutes} min</span>` : ''}
          <span>${(hit.updated_iso || '').slice(0, 10)}</span>
        </div>
      </article>`;
  }

  function renderFacets(facets) {
    $('facets').innerHTML = FACETS.map(({ key, label, limit }) => {
      const entries = Object.entries(facets[key] || {})
        .sort((a, b) => b[1] - a[1])
        .slice(0, limit || 20);
      if (!entries.length) return '';
      return `
        <div>
          <h3 class="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">${label}</h3>
          <ul class="space-y-1">${entries.map(([value, count]) => {
            const on = state.filters[key].has(value);
            return `<li><button data-facet="${key}" data-value="${escapeHtml(value)}"
              class="flex w-full items-center justify-between rounded-md px-2 py-1 text-left text-[13px] ${
                on ? 'bg-blue-50 font-medium text-blue-700 dark:bg-blue-900/30 dark:text-blue-300'
                   : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-700'}">
              <span class="truncate">${escapeHtml(value)}</span>
              <span class="ms-2 shrink-0 font-mono text-[11px] text-slate-400">${count}</span>
            </button></li>`;
          }).join('')}</ul>
        </div>`;
    }).join('');
  }

  function renderActive() {
    const chips = FACETS.flatMap(({ key }) => [...state.filters[key]].map((value) =>
      `<button data-facet="${key}" data-value="${escapeHtml(value)}"
        class="inline-flex items-center gap-1 rounded-full bg-blue-100 px-2.5 py-1 text-xs font-medium text-blue-800 dark:bg-blue-900/40 dark:text-blue-300">
        ${escapeHtml(key)}: ${escapeHtml(value)} <span aria-hidden="true">&times;</span></button>`));
    $('active').innerHTML = chips.join('');
  }

  async function run() {
    try {
      const result = await backend.search();
      $('stats').textContent = `${result.total.toLocaleString()} hits · ${result.ms} ms`;
      $('results').innerHTML = result.hits.length
        ? result.hits.map((hit) => card(hit, result.terms)).join('')
        : `<p class="py-16 text-center text-sm text-slate-500 dark:text-slate-400">Nothing matched.</p>`;
      $('more').classList.toggle('hidden', result.hits.length >= result.total);
      renderFacets(result.facets);
      renderActive();
    } catch (err) {
      $('results').innerHTML =
        `<p class="py-16 text-center text-sm text-red-600">Search failed: ${escapeHtml(String(err))}</p>`;
    }
  }

  /* ---------- events ---------- */

  let timer;
  $('q').addEventListener('input', (e) => {
    state.q = e.target.value;
    clearTimeout(timer);
    timer = setTimeout(() => { state.limit = PAGE; run(); }, 130);
  });
  $('sort').addEventListener('change', (e) => { state.sort = e.target.value; state.limit = PAGE; run(); });
  $('more').addEventListener('click', () => { state.limit += PAGE; run(); });
  $('reset').addEventListener('click', () => {
    state.q = ''; $('q').value = ''; state.sort = ''; $('sort').value = '';
    state.limit = PAGE;
    for (const { key } of FACETS) state.filters[key].clear();
    run();
  });

  document.addEventListener('click', (e) => {
    const facet = e.target.closest('[data-facet]');
    if (facet) {
      const { facet: key, value } = facet.dataset;
      state.filters[key].has(value) ? state.filters[key].delete(value) : state.filters[key].add(value);
      state.limit = PAGE;
      run();
      return;
    }
    const copy = e.target.closest('.copy');
    if (copy) {
      navigator.clipboard.writeText(copy.dataset.path);
      const original = copy.textContent;
      copy.textContent = 'copied';
      setTimeout(() => { copy.textContent = original; }, 900);
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === '/' && document.activeElement !== $('q')) { e.preventDefault(); $('q').focus(); }
    if (e.key === 'Escape' && document.activeElement === $('q')) {
      $('q').value = ''; state.q = ''; state.limit = PAGE; run();
    }
  });

  const applyTheme = (dark) => {
    document.documentElement.classList.toggle('dark', dark);
    localStorage.setItem('gists-theme', dark ? 'dark' : 'light');
  };
  const stored = localStorage.getItem('gists-theme');
  applyTheme(stored ? stored === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches);
  $('theme').onclick = () => applyTheme(!document.documentElement.classList.contains('dark'));

  /* ---------- boot ---------- */

  (async () => {
    let summary = null;
    if (CFG.meiliUrl && CFG.meiliKey) {
      try {
        await meiliBackend.init();
        backend = meiliBackend;
      } catch { /* fall through to the static index */ }
    }
    if (backend === staticBackend) summary = await staticBackend.init();

    const live = backend === meiliBackend;
    $('backend-label').textContent = live ? 'Meilisearch (local, full text)' : 'Static index (metadata)';
    $('backend').querySelector('span').className =
      `h-1.5 w-1.5 rounded-full ${live ? 'bg-emerald-500' : 'bg-slate-400'}`;

    if (live) {
      const group = $('mode-group');
      group.classList.remove('hidden');
      group.classList.add('flex');
      const paint = () => group.querySelectorAll('button').forEach((button) => {
        const on = button.dataset.mode === state.mode;
        button.className = `rounded-md px-2.5 py-1 font-medium ${
          on ? 'bg-slate-900 text-white dark:bg-white dark:text-slate-900'
             : 'text-slate-600 dark:text-slate-300'}`;
      });
      group.addEventListener('click', (e) => {
        const button = e.target.closest('[data-mode]');
        if (!button) return;
        state.mode = button.dataset.mode;
        state.limit = PAGE;
        paint();
        run();
      });
      paint();
      $('q').placeholder = state.mode === 'chunks'
        ? 'Search inside every section…' : 'Search the full text of every file…';
    }

    const stats = summary
      ? `${summary.gists.toLocaleString()} gists · ${summary.files.toLocaleString()} files · ${summary.words.toLocaleString()} words`
      : '';
    $('footer').innerHTML = `${stats}${stats ? ' — ' : ''}${escapeHtml(CFG.note || '')}`;
    run();
  })();
})();
