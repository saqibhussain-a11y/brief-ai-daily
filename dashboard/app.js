(() => {
  'use strict';

  const TZ = 'Asia/Karachi';
  const DATA_BASES = ['data/', '../data/']; // deployed layout first, then local repo layout
  const SEV_ORDER = ['critical', 'high', 'medium', 'low'];
  const $ = (id) => document.getElementById(id);
  const state = { dates: [], date: null, day: null, tab: 'ai', q: '', cat: '', sev: '', kev: false, sort: 'relevance', base: DATA_BASES[0] };

  // ---------- helpers
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === 'class') node.className = v;
      else if (k === 'text') node.textContent = v;
      else node.setAttribute(k, v === true ? '' : v);
    }
    for (const c of children.flat()) if (c != null) node.append(c);
    return node;
  }
  const safeUrl = (u) => { try { const p = new URL(u); return /^https?:$/.test(p.protocol) ? p.href : null; } catch { return null; } };
  const link = (href, text, props = {}) => { const h = safeUrl(href); return h ? el('a', { href: h, target: '_blank', rel: 'noopener noreferrer', ...props }, text) : el('span', props, text); };
  const pretty = (s) => s.replace(/-/g, ' ').replace(/^./, (c) => c.toUpperCase());
  const fmtTime = (iso, withTime = true) => {
    const d = new Date(iso);
    if (isNaN(d)) return '';
    const dateOnly = /T00:00:00Z$/.test(iso);
    const opts = { timeZone: TZ, month: 'short', day: 'numeric' };
    if (withTime && !dateOnly) Object.assign(opts, { hour: '2-digit', minute: '2-digit', hour12: false });
    return new Intl.DateTimeFormat('en-GB', opts).format(d) + (withTime && !dateOnly ? ' PKT' : '');
  };
  const fmtDay = (ymd) => new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(ymd + 'T12:00:00Z'));

  async function getJson(path) {
    let lastErr;
    for (const base of state.base ? [state.base, ...DATA_BASES.filter((b) => b !== state.base)] : DATA_BASES) {
      try {
        const r = await fetch(base + path, { cache: 'no-cache' });
        if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
        state.base = base;
        return await r.json();
      } catch (e) { lastErr = e; }
    }
    throw lastErr;
  }

  // ---------- header / navigation
  function renderDates() {
    const sel = $('date');
    sel.replaceChildren(...state.dates.map((d) => el('option', { value: d, text: fmtDay(d) })));
    sel.value = state.date;
    sel.disabled = false;
    const i = state.dates.indexOf(state.date);
    $('prev').disabled = i >= state.dates.length - 1;
    $('next').disabled = i <= 0;
  }

  function renderGenerated() {
    const d = state.day;
    const when = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(d.generated_at));
    const how = d.model ? `${d.provider} · ${d.model}` : 'no AI summaries (heuristic ranking)';
    $('generated').textContent = `Generated ${when} PKT · ${how}`;
  }

  function renderBanner() {
    const box = $('banner');
    const failed = Object.entries(state.day.source_status || {}).filter(([, s]) => !s.ok);
    if (!failed.length) return box.replaceChildren();
    const hard = failed.filter(([, s]) => !s.optional);
    const list = el('ul', {}, failed.map(([k, s]) => el('li', {}, el('strong', { text: s.name || k }), s.optional ? ' (optional)' : '', ': ', el('code', { text: (s.error || 'failed').slice(0, 160) }))));
    box.replaceChildren(el('div', { class: `banner ${hard.length ? 'warn' : 'info'}` },
      el('strong', { text: hard.length ? 'Some sources failed today.' : 'An optional source was unavailable today.' }),
      ' Coverage may be incomplete.', list));
  }

  function renderPicks() {
    const day = state.day, items = [];
    for (const sec of ['ai', 'security']) {
      const byId = new Map(day[sec].items.map((i) => [i.id, i]));
      for (const id of day[sec].top_picks || []) if (byId.has(id)) items.push([sec, byId.get(id)]);
    }
    $('picks-section').hidden = !items.length;
    $('picks').replaceChildren(...items.map(([sec, i]) => el('li', { class: 'pick' },
      el('div', { class: 'kicker' }, sec === 'ai' ? 'AI' : 'Security', i.kev ? el('span', { class: 'badge kev', text: 'KEV' }) : (i.severity ? el('span', { class: `badge ${i.severity}`, text: i.severity }) : null)),
      link(i.url, i.title),
      el('div', { class: 'src', text: (i.sources || []).map((s) => s.name).slice(0, 3).join(' · ') }))));
  }

  // ---------- filters
  const sectionItems = () => state.day[state.tab].items;

  function chip(label, value, key, count) {
    const pressed = state[key] === value;
    const b = el('button', { type: 'button', class: 'chip', 'aria-pressed': String(pressed), 'data-key': key, 'data-value': value }, label, count != null ? el('span', { class: 'count', text: count }) : null);
    return b;
  }

  function renderFilters() {
    const items = sectionItems();
    const cats = [...new Set(items.map((i) => i.category).filter(Boolean))].sort();
    if (state.cat && !cats.includes(state.cat)) state.cat = '';
    $('chips-cat').replaceChildren(chip('All', '', 'cat'), ...cats.map((c) => chip(pretty(c), c, 'cat')));
    const isSec = state.tab === 'security';
    $('chips-sev').hidden = !isSec;
    $('kev-wrap').hidden = !isSec;
    if (isSec) {
      const present = SEV_ORDER.filter((s) => items.some((i) => i.severity === s));
      if (state.sev && !present.includes(state.sev)) state.sev = '';
      $('chips-sev').replaceChildren(chip('Any severity', '', 'sev'), ...present.map((s) => chip(pretty(s), s, 'sev')));
    } else { state.sev = ''; state.kev = false; $('kev').checked = false; }
  }

  function applyFilters() {
    const q = state.q.trim().toLowerCase();
    let items = sectionItems().filter((i) => {
      if (state.cat && i.category !== state.cat) return false;
      if (state.sev && i.severity !== state.sev) return false;
      if (state.kev && !i.kev) return false;
      if (!q) return true;
      return [i.title, i.summary, i.snippet, i.cve_id, i.why_it_matters, ...(i.sources || []).map((s) => s.name)].some((t) => t && t.toLowerCase().includes(q));
    });
    if (state.sort === 'newest') items = [...items].sort((a, b) => b.published_at.localeCompare(a.published_at));
    return items;
  }

  // ---------- items
  function renderItem(i) {
    const meta = el('div', { class: 'meta' });
    if (i.kev) meta.append(el('span', { class: 'badge kev', title: 'Listed in CISA Known Exploited Vulnerabilities', text: 'Exploited · KEV' }));
    if (i.severity) meta.append(el('span', { class: `badge ${i.severity}`, text: i.severity }));
    if (i.category) meta.append(el('span', { class: 'cat', text: pretty(i.category) }));
    if (i.cve_id) meta.append(link(`https://nvd.nist.gov/vuln/detail/${encodeURIComponent(i.cve_id)}`, i.cve_id, { class: 'cve' }));
    if (i.cvss != null) meta.append(el('span', { text: `CVSS ${i.cvss}` }));
    if (i.score != null && state.tab === 'ai') meta.append(el('span', { text: `▲ ${i.score}`, title: 'Community score (HN points / Reddit score / HF upvotes)' }));
    if (i.relevance_score != null) meta.append(el('span', { class: 'score', title: 'Relevance score assigned by the model', text: `${i.relevance_score}/10` }));

    const body = i.summary
      ? el('p', { class: 'summary', text: i.summary })
      : el('p', { class: 'summary fallback', text: i.snippet ? `${i.snippet.slice(0, 280)}${i.snippet.length > 280 ? '…' : ''}` : 'No summary available.' });

    const sources = (i.sources || []).map((s) => link(s.url, s.name));
    const foot = el('div', { class: 'foot-row' }, el('span', { class: 'when' }, el('time', { datetime: i.published_at, text: fmtTime(i.published_at), title: i.published_at })));
    if (sources.length) foot.append(el('span', {}, 'Sources: ', sources.flatMap((a, n) => (n ? [', ', a] : [a]))));

    return el('li', { class: `card${i.kev ? ' kev' : ''}` },
      meta,
      el('h3', {}, link(i.url, i.title)),
      body,
      i.why_it_matters ? el('p', { class: 'why' }, el('b', { text: 'Why it matters: ' }), i.why_it_matters) : null,
      foot);
  }

  function renderList() {
    const items = applyFilters(), total = sectionItems().length;
    $('results').textContent = items.length === total ? `${total} items` : `${items.length} of ${total} items`;
    $('list').replaceChildren(...(items.length ? items.map(renderItem) : [el('li', { class: 'empty', text: total ? 'No items match your filters.' : 'No items for this section on this day.' })]));
  }

  function renderOverview() {
    const sec = state.day[state.tab], box = $('overview');
    box.hidden = !sec.overview;
    box.replaceChildren(el('h3', { text: state.tab === 'ai' ? 'AI today' : 'Security today' }), el('p', { text: sec.overview }));
  }

  function renderTabs() {
    for (const b of document.querySelectorAll('[role=tab]')) {
      const on = b.dataset.tab === state.tab;
      b.setAttribute('aria-selected', String(on));
      b.tabIndex = on ? 0 : -1;
    }
    $('panel').setAttribute('aria-labelledby', `tab-${state.tab}`);
    $('n-ai').textContent = state.day.ai.items.length;
    $('n-security').textContent = state.day.security.items.length;
  }

  function renderAll() {
    renderTabs(); renderFilters(); renderOverview(); renderList();
  }

  // ---------- data flow
  function syncUrl() {
    const p = new URLSearchParams({ date: state.date, tab: state.tab });
    history.replaceState(null, '', `?${p}`);
  }

  async function loadDay(date) {
    try {
      state.day = await getJson(`${date}.json`);
      state.date = date;
    } catch (e) {
      $('banner').replaceChildren(el('div', { class: 'banner warn' }, el('strong', { text: `Could not load ${date}. ` }), String(e.message || e)));
      return;
    }
    renderDates(); renderGenerated(); renderBanner(); renderPicks(); renderAll(); syncUrl();
  }

  function setTab(tab, focus) {
    state.tab = tab; state.cat = ''; state.sev = ''; state.kev = false;
    renderAll(); syncUrl();
    if (focus) $(`tab-${tab}`).focus();
  }

  function bind() {
    $('date').addEventListener('change', (e) => loadDay(e.target.value));
    $('prev').addEventListener('click', () => loadDay(state.dates[state.dates.indexOf(state.date) + 1]));
    $('next').addEventListener('click', () => loadDay(state.dates[state.dates.indexOf(state.date) - 1]));
    $('q').addEventListener('input', (e) => { state.q = e.target.value; renderList(); });
    $('sort').addEventListener('change', (e) => { state.sort = e.target.value; renderList(); });
    $('kev').addEventListener('change', (e) => { state.kev = e.target.checked; renderList(); });
    for (const id of ['chips-cat', 'chips-sev']) {
      $(id).addEventListener('click', (e) => {
        const b = e.target.closest('button.chip'); if (!b) return;
        state[b.dataset.key] = b.dataset.value;
        renderFilters(); renderList();
      });
    }
    const tabs = [...document.querySelectorAll('[role=tab]')];
    tabs.forEach((b, n) => {
      b.addEventListener('click', () => setTab(b.dataset.tab));
      b.addEventListener('keydown', (e) => {
        const move = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (move) { e.preventDefault(); setTab(tabs[(n + move + tabs.length) % tabs.length].dataset.tab, true); }
        if (e.key === 'Home') { e.preventDefault(); setTab(tabs[0].dataset.tab, true); }
        if (e.key === 'End') { e.preventDefault(); setTab(tabs[tabs.length - 1].dataset.tab, true); }
      });
    });
  }

  async function init() {
    bind();
    let index;
    try { index = await getJson('index.json'); }
    catch (e) {
      $('date').replaceChildren(el('option', { text: 'No data' }));
      $('banner').replaceChildren(el('div', { class: 'banner warn' }, el('strong', { text: 'No briefs found. ' }), 'Run ', el('code', { text: 'python -m brief.main' }), ' (or the GitHub workflow) to generate data/index.json.'));
      return;
    }
    state.dates = index.dates || [];
    if (!state.dates.length) { $('banner').replaceChildren(el('div', { class: 'banner info' }, 'No briefs have been generated yet.')); return; }
    const params = new URLSearchParams(location.search);
    if (['ai', 'security'].includes(params.get('tab'))) state.tab = params.get('tab');
    const wanted = params.get('date');
    await loadDay(state.dates.includes(wanted) ? wanted : state.dates[0]);
  }

  init();
})();
