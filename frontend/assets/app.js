'use strict';
const byId = id => document.getElementById(id);
const $key = byId('key');
let activeKey = '';
let sessions = [];
let recent = [];
let selected = null;
let poll = null;
let offset = 0;
let total = 0;
let connectionEpoch = 0;
const pageSize = 20;
const pages = {overview:'Overview', new:'New research', history:'Research history', session:'Session explorer', settings:'Connection'};
const message = (text, error = false) => {
  const box = byId('feedback');
  box.textContent = text; box.hidden = !text;
  box.classList.toggle('error', error);
};
function navigate(view) {
  if (location.hash !== '#' + view) location.hash = view;
  else renderPage();
}
function renderPage() {
  const view = Object.hasOwn(pages, location.hash.slice(1)) ? location.hash.slice(1) : 'overview';
  for (const page of document.querySelectorAll('[data-page]')) page.hidden = page.dataset.page !== view;
  for (const link of document.querySelectorAll('[data-view]')) {
    const current = link.dataset.view === view;
    link.classList.toggle('active', current);
    if (current) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  }
  byId('breadcrumb').textContent = pages[view];
  document.title = pages[view] + ' | MedGuard AI';
  if (view === 'settings') checkHealth();
}
window.addEventListener('hashchange', () => { if (location.hash !== '#session') message(''); renderPage(); });
async function checkHealth() {
  try {
    const health = await fetch('/health', {cache:'no-store'});
    if (!health.ok) throw new Error('API unavailable');
    const data = await health.json();
    byId('health-dot').className = 'status-dot ok';
    byId('health-label').textContent = 'API online';
    byId('settings-health').textContent = 'Online · ' + data.version;
    const ready = await fetch('/ready', {cache:'no-store'});
    byId('settings-ready').textContent = ready.ok ? 'Ready' : 'Not ready';
  } catch {
    byId('health-dot').className = 'status-dot bad';
    byId('health-label').textContent = 'API unavailable';
    byId('settings-health').textContent = 'Unavailable';
    byId('settings-ready').textContent = 'Unknown';
  }
}

function el(tag, text = '', className = '') {
  const item = document.createElement(tag);
  item.textContent = text;
  if (className) item.className = className;
  return item;
}

function button(text, fn, className = 'secondary') {
  const item = el('button', text, className);
  item.type = 'button';
  item.addEventListener('click', async () => {
    try { await fn(); } catch (error) { message(error.message, true); }
  });
  return item;
}

async function api(path, method = 'GET', data = null) {
  if (!activeKey) throw new Error('Connect to your workspace first.');
  const epoch = connectionEpoch;
  const response = await fetch('/api/v2' + path, {
    method, headers: {'X-API-Key': activeKey, 'Content-Type': 'application/json'},
    body: data === null ? undefined : JSON.stringify(data)
  });
  if (epoch !== connectionEpoch) throw new Error('Workspace connection changed.');
  if (!response.ok) {
    let detail = {};
    try { detail = await response.json(); } catch {}
    throw new Error(typeof detail.detail === 'string' ? detail.detail : Array.isArray(detail.detail) ? detail.detail.map(x => x.msg).join('; ') : 'Request rejected (' + response.status + ').');
  }
  return response.status === 204 ? null : response.json();
}

function pill(status) { return el('span', status.replaceAll('_', ' '), 'pill ' + status); }
function panel(title) { const result = el('section', '', 'card'); result.append(el('h2', title)); return result; }

async function refresh() {
  const epoch = connectionEpoch;
  const [status, list, latest] = await Promise.all([
    api('/status'), api('/sessions?limit=' + pageSize + '&offset=' + offset), api('/sessions?limit=5&offset=0')
  ]);
  if (epoch !== connectionEpoch) return;
  sessions = list; recent = latest; total = Object.values(status.jobs).reduce((a,b) => a+b, 0);
  if (!sessions.length && offset > 0) { offset = Math.max(0, offset - pageSize); return refresh(); }
  for (const name of ['completed', 'running', 'queued', 'failed']) byId(name + '-count').textContent = status.jobs[name];
  const mode = status.mode === 'demo' ? 'Synthetic demo' : 'Live-source research';
  byId('mode').textContent = mode;
  byId('mode').className = 'pill connected';
  byId('service-status').textContent = 'Graph: ' + status.neo4j.replaceAll('_',' ');
  byId('settings-mode').textContent = mode;
  byId('settings-graph').textContent = status.neo4j.replaceAll('_',' ');
  byId('demo-action').hidden = status.mode !== 'demo';
  byId('submit').disabled = false; byId('refresh').disabled = false;
  byId('connect-banner').hidden = true; byId('disconnect').hidden = false;
  renderHistory(); renderRecent();
}
function historyRow(item) {
  const row = button('', async () => { await openSession(item.id); navigate('session'); }, 'history-item');
  const label = el('div', item.id.slice(0, 8) + ' · ' + (item.mode === 'demo' ? 'Synthetic demo' : 'Live research'));
  label.append(el('small', new Date(item.created_at).toLocaleString()));
  row.append(label, pill(item.status)); return row;
}
function renderHistory() {
  const filter = byId('status-filter').value;
  const query = byId('history-search').value.trim().toLowerCase();
  const container = byId('history'); container.replaceChildren();
  const filtered = sessions.filter(x => (!filter || x.status === filter) && (!query || [x.id,x.mode,x.status].join(' ').toLowerCase().includes(query)));
  for (const item of filtered) container.append(historyRow(item));
  if (!filtered.length) container.append(el('p', activeKey ? 'No matching sessions on this page.' : 'Connect to view research sessions.', 'empty'));
  byId('prev').disabled = !activeKey || offset === 0;
  byId('next').disabled = !activeKey || offset + pageSize >= total;
  byId('page-info').textContent = 'Page ' + (Math.floor(offset / pageSize) + 1) + ' of ' + Math.max(1, Math.ceil(total / pageSize));
}
function renderRecent() {
  const container = byId('recent'); container.replaceChildren();
  for (const item of recent) container.append(historyRow(item));
  if (!recent.length) container.append(el('p', activeKey ? 'No research sessions yet. Create a new query to get started.' : 'Connect to view research sessions.', 'empty'));
}
function disconnect() {
  connectionEpoch++; activeKey = ''; selected = null; sessions = []; recent = []; offset = 0; total = 0;
  clearTimeout(poll); poll = null;
  for (const name of ['completed','running','queued','failed']) byId(name + '-count').textContent = '—';
  byId('mode').textContent = 'Not connected'; byId('mode').className = 'pill';
  byId('service-status').textContent = 'Graph: not connected';
  byId('settings-mode').textContent = 'Not connected'; byId('settings-graph').textContent = 'Not connected';
  byId('connect-banner').hidden = false; byId('disconnect').hidden = true;
  byId('submit').disabled = true; byId('refresh').disabled = true; byId('demo-action').hidden = true;
  $key.value = ''; byId('details').replaceChildren(el('div','Select a session from research history to begin.','card empty'));
  renderHistory(); renderRecent(); message('Workspace disconnected.');
}

function sourceLink(ref) {
  if (!ref.url) return el('span', 'Synthetic record — no external source', 'muted');
  try {
    const url = new URL(ref.url);
    if (url.protocol === 'https:' && ['pubmed.ncbi.nlm.nih.gov', 'dailymed.nlm.nih.gov'].includes(url.hostname)) {
      const link = el('a', 'View source record');
      link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
      return link;
    }
  } catch {}
  return el('span', 'Source URL unavailable', 'muted');
}

function referenceCard(ref, session, onReview) {
  const card = el('article', '', 'reference');
  card.append(el('div', ref.title, 'reference-title'));
  card.append(el('p', [ref.source, ref.date || 'Date unavailable', ref.current_result ? 'Current' : 'Previously indexed'].join(' · '), 'ref-meta'));
  if (ref.journal) card.append(el('p', ref.journal, 'ref-meta'));
  if (ref.metadata_relevance !== undefined) card.append(el('p', 'Metadata relevance: ' + ref.metadata_relevance, 'ref-meta'));
  card.append(sourceLink(ref), el('p', 'SHA-256: ' + ref.metadata_sha256, 'fingerprint'));
  const label = el('label', 'Bibliographic review');
  const select = el('select');
  for (const option of ['unreviewed', 'include', 'exclude']) {
    const item = el('option', option); item.value = option; select.append(item);
  }
  select.value = session.reviews[ref.key]?.decision || 'unreviewed';
  select.setAttribute('aria-label', 'Review ' + ref.title);
  select.addEventListener('change', async () => {
    try {
      await api('/sessions/' + session.id + '/review', 'PUT', {
        reference_key: ref.key, decision: select.value
      });
      session.reviews[ref.key] = {decision: select.value};
      message('Reference selection saved.');
      onReview?.();
    } catch (error) {
      message(error.message, true); select.value = session.reviews[ref.key]?.decision || 'unreviewed';
    }
  });
  label.append(select); card.append(label); return card;
}

async function exportFile(id, format) {
  const result = await fetch('/api/v2/sessions/' + id + '/export/' + format,
    {headers: {'X-API-Key': activeKey}});
  if (!result.ok) throw new Error('Export failed.');
  const url = URL.createObjectURL(await result.blob());
  const a = el('a'); a.href = url; a.download = 'medguard-' + id + '.' + format; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const graphColors = {Ingredient:'#0c876e', Topic:'#3876b8', Reference:'#9072be'};

function drawGraph(canvas, graph, focus) {
  const bounds = canvas.getBoundingClientRect();
  const scale = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, bounds.width * scale);
  canvas.height = Math.max(1, bounds.height * scale);
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  const width = bounds.width, height = bounds.height;
  const groups = ['Ingredient', 'Topic', 'Reference'];
  const coords = new Map();
  const focusedNeighbors = new Set([focus]);
  if (focus) for (const e of graph.edges) {
    if (e.source === focus) focusedNeighbors.add(e.target);
    if (e.target === focus) focusedNeighbors.add(e.source);
  }
  const visible = graph.nodes.filter(n => !focus || focusedNeighbors.has(n.id));
  groups.forEach((type, i) => {
    const group = visible.filter(x => x.type === type);
    const x = width * (0.18 + i * 0.32);
    ctx.font = '12px system-ui'; ctx.textAlign = 'center'; ctx.fillStyle = '#64788a';
    ctx.fillText(type, x, 20);
    group.forEach((n, k) => {
      const y = 40 + (height - 65) * (k + 0.5) / Math.max(1, group.length);
      coords.set(n.id, {x, y, n});
    });
  });
  for (const e of graph.edges) {
    const from = coords.get(e.source), to = coords.get(e.target);
    if (!from || !to) continue;
    ctx.strokeStyle = focus ? '#5d8ca6' : '#c3d4df';
    ctx.lineWidth = focus ? 1.5 : 0.7;
    ctx.beginPath(); ctx.moveTo(from.x, from.y); ctx.lineTo(to.x, to.y); ctx.stroke();
  }
  for (const {x, y, n} of coords.values()) {
    ctx.fillStyle = graphColors[n.type] || '#909aaa';
    ctx.beginPath(); ctx.arc(x, y, n.id === focus ? 7 : 4.5, 0, Math.PI * 2); ctx.fill();
    if (focus || n.type !== 'Reference' || visible.length < 20) {
      let text = n.label;
      const max = width < 500 ? 14 : 22;
      if (text.length > max) text = text.slice(0, max - 1) + '…';
      ctx.fillStyle = '#294356'; ctx.font = '10px system-ui'; ctx.textAlign = 'center';
      ctx.fillText(text, x, y + 15);
    }
  }
}

async function showGraph(id, container) {
  const graph = await api('/sessions/' + id + '/graph');
  container.replaceChildren();
  container.append(el('p', graph.nodes.length + ' nodes · ' + graph.edges.length + ' relationships', 'muted'));
  const selector = el('select');
  selector.setAttribute('aria-label','Focus graph node');
  const all = el('option', 'All nodes'); all.value = ''; selector.append(all);
  for (const n of graph.nodes) {
    const option = el('option', n.type + ' — ' + n.label); option.value = n.id; selector.append(option);
  }
  const canvas = el('canvas', '', 'graph-canvas'); canvas.setAttribute('role','img');
  canvas.setAttribute('aria-label','Graph of bibliographic topic relationships');
  const list = el('div');
  const legend = el('div', '', 'graph-legend');
  for (const [type, name] of [['ingredient','Ingredient'], ['topic','Topic'], ['reference','Reference']]) {
    const item = el('span'); item.append(el('i','','legend-dot legend-' + type), document.createTextNode(name)); legend.append(item);
  }
  container.append(selector, legend, canvas, list);
  function render() {
    drawGraph(canvas, graph, selector.value);
    list.replaceChildren();
    const nodes = new Map(graph.nodes.map(n => [n.id, n.label]));
    const relevant = graph.edges.filter(e => !selector.value || e.source === selector.value || e.target === selector.value);
    for (const e of relevant.slice(0, 30)) list.append(el('p', nodes.get(e.source) + ' — ' + e.relationship + ' — ' + nodes.get(e.target), 'muted'));
    if (relevant.length > 30) list.append(el('p', 'Focus a node to inspect additional relationships.', 'muted'));
  }
  selector.addEventListener('change', render);
  const observer = new ResizeObserver(() => {
    if (canvas.isConnected) drawGraph(canvas, graph, selector.value);
    else observer.disconnect();
  });
  observer.observe(canvas);
  requestAnimationFrame(render);
}

function showSession(session) {
  const details = byId('details'); details.replaceChildren();
  const summary = panel('Research session');
  const status = el('div', '', 'status-line');
  status.append(pill(session.status), el('span', session.id, 'muted'));
  summary.append(status);
  if (session.status === 'queued' || session.status === 'running') {
    summary.append(el('p', 'Stage: ' + session.stage, 'muted'));
    const progress = el('progress', '', 'progress'); progress.max = 100; progress.value = session.progress;
    progress.setAttribute('aria-label','Research job progress'); summary.append(progress);
  }
  const controls = el('div', '', 'controls');
  if (session.status === 'queued') controls.append(button('Cancel queued job', async () => {
    await api('/sessions/' + session.id + '/cancel', 'POST'); await openSession(session.id); await refresh();
  }));
  if (session.status !== 'running') controls.append(button('Delete session', async () => {
    if (!confirm('Delete this research session and its reviews?')) return;
    await api('/sessions/' + session.id, 'DELETE'); selected = null;
    clearTimeout(poll); poll = null; details.replaceChildren(el('div','Select a session from research history to begin.','card empty')); await refresh(); navigate('history');
  }, 'danger'));
  summary.append(controls); details.append(summary);
  if (session.status === 'failed') summary.append(el('p', session.error_code + '. Submit a new query to try again.'));
  if (session.status !== 'completed') return;

  const report = session.report; const workflow = report.workflow;
  const tabs = el('nav','','session-tabs'); tabs.setAttribute('aria-label','Session views');
  const tabContainer = el('div','','session-tab-panel');
  const pages = [];
  function registerTab(label, panel) {
    const tab = button(label, () => {
      for (const entry of pages) {
        const current = entry.panel === panel;
        entry.panel.hidden = !current;
        entry.tab.classList.toggle('active', current);
        entry.tab.setAttribute('aria-pressed', String(current));
      }
    });
    tab.setAttribute('aria-pressed',String(pages.length === 0));
    if (!pages.length) tab.classList.add('active');
    panel.hidden = pages.length > 0;
    pages.push({tab,panel}); tabs.append(tab); tabContainer.append(panel);
  }
  summary.append(el('h3', 'Coverage: ' + workflow.coverage.replaceAll('_', ' ')));
  summary.append(el('p', report.references.length + ' distinct reference records · ' + workflow.topics.length + ' topics · ' + report.mode + ' mode'));
  summary.append(el('p', 'Snapshot SHA-256: ' + report.snapshot_sha256, 'fingerprint'));
  const exports = el('div', '', 'controls'); exports.append(
    button('Export JSON', () => exportFile(session.id, 'json'), ''),
    button('Export CSV', () => exportFile(session.id, 'csv'))
  ); summary.append(exports);

  const normalization = panel('Terminology and source coverage');
  for (const n of workflow.normalized) {
    normalization.append(el('p', n.input + ': ' + n.status + (n.ingredients.length ? ' — ' + n.ingredients.map(x => x.name + ' (' + x.rxcui + ')').join(', ') : ''), 'muted'));
  }
  for (const topic of workflow.topics) {
    const block = el('div', '', 'topic'); block.append(el('h3', topic.title));
    for (const [source, state] of Object.entries(topic.source_status)) block.append(el('p', source + ': ' + state.replaceAll('_', ' '), 'muted'));
    block.append(el('p','Current references: ' + topic.references.length + ' · Graph: ' + topic.graph_status, 'muted'));
    normalization.append(block);
  }
  for (const error of workflow.errors) normalization.append(el('p', error.source + ' — ' + error.reason, 'muted'));
  registerTab('Source coverage', normalization);

  const evidence = panel('Evidence library');
  const search = el('input'); search.placeholder = 'Search reference metadata'; search.setAttribute('aria-label','Search evidence metadata');
  const cards = el('div');
  const resultCount = el('p','','muted'); resultCount.setAttribute('aria-live','polite');
  const show = refs => {
    cards.replaceChildren();
    const reviewed = report.references.filter(r => ['include','exclude'].includes(session.reviews[r.key]?.decision)).length;
    resultCount.textContent = refs.length + ' matching references · ' + reviewed + ' of ' + report.references.length + ' reviewed';
    for (const ref of refs) cards.append(referenceCard(ref, session, () => {
      if (review.value) applyFilters();
      else resultCount.textContent = refs.length + ' matching references · ' + report.references.filter(r => ['include','exclude'].includes(session.reviews[r.key]?.decision)).length + ' of ' + report.references.length + ' reviewed';
    }));
    if (!refs.length) cards.append(el('p', 'No matching references.', 'muted'));
  };
  const searchActions = el('div', '', 'controls');
  const source = el('select'); source.setAttribute('aria-label','Filter by source');
  const review = el('select'); review.setAttribute('aria-label','Filter by review');
  for (const value of ['', ...new Set(report.references.map(r => r.source))]) {
    const option = el('option', value || 'All sources'); option.value = value; source.append(option);
  }
  for (const value of ['', 'unreviewed', 'include', 'exclude']) {
    const option = el('option', value || 'All review states'); option.value = value; review.append(option);
  }
  let ranked = report.references;
  const applyFilters = () => show(ranked.filter(r => (!source.value || r.source === source.value) &&
    (!review.value || (session.reviews[r.key]?.decision || 'unreviewed') === review.value)));
  source.addEventListener('change', applyFilters); review.addEventListener('change', applyFilters);
  const filters = el('div','','ref-filters');
  const sourceLabel = el('label','Source'); sourceLabel.append(source);
  const reviewLabel = el('label','Review status'); reviewLabel.append(review);
  filters.append(sourceLabel,reviewLabel);
  searchActions.replaceChildren(button('Rank results', async () => {
    const query = search.value.trim();
    ranked = query ? (await api('/sessions/' + session.id + '/search','POST',{query})).results : report.references;
    applyFilters();
  }, ''),button('Reset', () => { search.value = ''; source.value = ''; review.value = ''; ranked = report.references; applyFilters(); }));
  evidence.append(search, searchActions, filters, resultCount, cards); applyFilters(); registerTab('Evidence library', evidence);

  const graphPanel = panel('Knowledge graph explorer');
  const graph = el('div'); graphPanel.append(el('p','Explore bibliographic relationships, not clinical interactions.','muted'), button('Load graph', () => showGraph(session.id, graph)), graph); registerTab('Knowledge graph',graphPanel);

  const limitations = panel('Research limitations');
  const ul = el('ul'); for (const line of workflow.limitations) ul.append(el('li', line)); limitations.append(ul);
  const audit = panel('Audit trail');
  for (const item of session.events) audit.append(el('p', item.at + ' — ' + item.event, 'muted'));
  registerTab('Audit trail', audit);
  registerTab('Limitations', limitations);
  details.append(tabs, tabContainer);
}

async function openSession(id) {
  const epoch = connectionEpoch; selected = id; clearTimeout(poll); poll = null;
  const session = await api('/sessions/' + id);
  if (selected !== id || epoch !== connectionEpoch) return;
  showSession(session);
  if (['queued','running'].includes(session.status)) poll = setTimeout(async () => {
    if (selected !== id) return;
    try { await openSession(id); await refresh(); } catch (error) { message(error.message, true); }
  }, 1000);
}

byId('connect-form').addEventListener('submit', async event => {
  event.preventDefault();
  const submit = event.currentTarget.querySelector('button');
  submit.disabled = true; connectionEpoch++; activeKey = $key.value.trim(); offset = 0;
  try { await refresh(); $key.value = ''; message('Workspace connected.'); }
  catch (error) { disconnect(); message(error.message, true); }
  finally { submit.disabled = false; }
});
byId('disconnect').addEventListener('click', disconnect);
byId('status-filter').addEventListener('change', renderHistory);
byId('history-search').addEventListener('input', renderHistory);
byId('refresh').addEventListener('click', () => refresh().catch(error => message(error.message,true)));
for (const [id,delta] of [['prev',-pageSize],['next',pageSize]]) byId(id).addEventListener('click', async () => {
  const old = offset; offset = Math.max(0, offset+delta);
  try { await refresh(); } catch(error) { offset = old; message(error.message,true); }
});
byId('check-health').addEventListener('click', checkHealth);
byId('demo').addEventListener('click', () => { byId('names').value = 'Research Alpha, Research Beta'; });
byId('research-form').addEventListener('submit', async event => {
  event.preventDefault();
  const submit = byId('submit'); submit.disabled = true;
  try {
    const names = byId('names').value.split(',').map(x=>x.trim()).filter(Boolean);
    if (names.length < 1 || names.length > 3) throw new Error('Enter one to three research terms.');
    const job = await api('/sessions','POST',{names, research_only:byId('consent').checked});
    message('Research job queued.'); await refresh(); await openSession(job.id); navigate('session');
    byId('names').value = ''; byId('consent').checked = false;
  } catch (error) { message(error.message,true); }
  finally { submit.disabled = !activeKey; }
});
renderPage(); checkHealth();
setInterval(() => {
  if (activeKey && !poll && ['#overview','#history',''].includes(location.hash)) refresh().catch(error => message(error.message,true));
}, 15000);
