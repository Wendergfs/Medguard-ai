'use strict';
const byId = id => document.getElementById(id);
const pages = {overview:'Overview', ask:'Ask (RAG)', evidence:'Evidence search', tools:'Tools & MCP', benchmarks:'Benchmarks', settings:'Connection'};
let status = null;

function el(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}
function message(text, error = false) {
  const box = byId('feedback');
  box.textContent = text || '';
  box.hidden = !text;
  box.classList.toggle('error', !!error);
}
function navigate(view) {
  if (location.hash !== '#' + view) location.hash = view;
  else renderPage();
}
function renderPage() {
  const view = Object.hasOwn(pages, location.hash.slice(1)) ? location.hash.slice(1) : 'overview';
  for (const page of document.querySelectorAll('[data-page]')) page.hidden = page.dataset.page !== view;
  for (const link of document.querySelectorAll('[data-view]')) {
    const active = link.dataset.view === view;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  }
  byId('breadcrumb').textContent = pages[view];
  document.title = pages[view] + ' | MedGuard AI';
  if (view === 'settings') loadStatus();
}
function api(path, method = 'GET', data = null) {
  return fetch(path, {
    method,
    headers: {'Content-Type': 'application/json'},
    body: data === null ? undefined : JSON.stringify(data),
    cache: 'no-store',
  }).then(async response => {
    if (!response.ok) {
      let detail = {};
      try { detail = await response.json(); } catch {}
      const text = typeof detail.detail === 'string' ? detail.detail
        : Array.isArray(detail.detail) ? detail.detail.map(x => x.msg).join('; ')
        : 'Request failed (' + response.status + ').';
      throw new Error(text);
    }
    return response.json();
  });
}
function badge(text, kind = '') { return el('span', text, 'badge ' + kind); }
function empty(text) { return el('p', text, 'empty'); }

function splitMedications(value) {
  return value.split(',').map(x => x.trim()).filter(Boolean);
}
function sourceLink(url) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === 'https:' && ['api.fda.gov', 'dailymed.nlm.nih.gov'].includes(parsed.hostname)) {
      const link = el('a', 'View source record ↗', 'ref-link');
      link.href = parsed.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
      return link;
    }
  } catch {}
  return el('span', 'Source URL unavailable', 'muted');
}
function evidenceCard(item, index) {
  const card = el('article', '', 'evidence-item');
  const title = '[' + (index + 1) + '] ' + (item.source || 'Source passage');
  card.append(el('div', title, 'evidence-title'));
  const meta = [
    item.source_record_id || 'no id',
    item.effective_time || 'date unavailable',
    'v' + (item.version || '?'),
    item.extraction_status || '',
  ].join(' · ');
  card.append(el('div', meta, 'evidence-meta'));
  card.append(el('p', item.excerpt || ''));
  const verification = item.verification || {};
  card.append(badge(verification.evidence_scope || 'unverified',
    verification.all_requested_medications_present ? 'good' : 'warn'));
  card.append(document.createTextNode(' '));
  card.append(sourceLink(item.citation_url));
  return card;
}
function renderAnswer(answer, citations) {
  const box = byId('ask-output');
  box.replaceChildren();
  const head = el('div');
  head.append(badge(answer.mode || 'extractive', answer.mode === 'llm' ? 'good' : ''));
  head.append(document.createTextNode(' '));
  head.append(badge(answer.abstained ? 'abstained' : 'grounded answer',
    answer.abstained ? 'warn' : 'good'));
  if (answer.grounded) head.append(document.createTextNode(' '), badge('citations valid', 'good'));
  box.append(head);

  const text = el('div', '', 'answer');
  const parts = String(answer.answer || '').split(/(\[\d+\])/g);
  for (const part of parts) {
    const match = /^\[(\d+)\]$/.exec(part);
    if (match) {
      const sup = el('sup', part);
      sup.title = 'Jump to citation ' + match[1];
      sup.addEventListener('click', () => {
        const target = byId('citation-' + match[1]);
        if (target) target.scrollIntoView({behavior:'smooth', block:'center'});
      });
      text.append(sup);
    } else if (part) {
      text.append(document.createTextNode(part));
    }
  }
  box.append(text, el('p', (answer.limitations || []).join(' '), 'muted'));
  if (citations && citations.length) {
    const list = el('ol', '', 'citations');
    for (const citation of citations) {
      const item = el('li', '', 'citation');
      item.id = 'citation-' + citation.number;
      item.append(el('b', '[' + citation.number + '] ' + (citation.source_record_id || 'source')));
      item.append(document.createTextNode(' · ' + (citation.effective_time || 'date unavailable')));
      item.append(el('p', citation.excerpt || ''));
      item.append(sourceLink(citation.citation_url));
      list.append(item);
    }
    box.append(list);
  }
}
function renderEvidence(container, response) {
  container.replaceChildren();
  const verification = response.evidence_verification || {};
  const meta = el('div');
  meta.append(badge(response.retrieval_status || 'unknown'));
  meta.append(document.createTextNode(' '));
  meta.append(badge(verification.status || 'not verified',
    verification.status && verification.status.includes('requires_review') ? 'good' : 'warn'));
  meta.append(document.createTextNode(' ' + (response.evidence || []).length + ' passage(s)'));
  container.append(meta);
  const list = el('div');
  for (const [index, item] of (response.evidence || []).entries()) list.append(evidenceCard(item, index));
  container.append(list.children.length ? list : empty('No passages matched this request.'));
}

async function loadStatus() {
  try {
    status = await api('/api/status');
    const source = status.data_source || {};
    const llm = status.llm || {};
    byId('stat-source').textContent = (source.active || 'unknown').toUpperCase();
    byId('stat-source-detail').textContent = source.database_reachable ? 'PostgreSQL reachable' : 'offline demo fixture';
    byId('stat-llm').textContent = llm.enabled ? 'LLM' : 'Extractive';
    byId('stat-model').textContent = llm.model || 'no API key required';
    byId('stat-tools').textContent = String(status.tools?.count ?? '—');
    const mode = source.active === 'demo' ? 'Demo data' : 'PostgreSQL';
    byId('mode').textContent = mode;
    byId('mode').className = 'pill ' + (source.active === 'demo' ? 'ready' : 'connected');
    byId('service-status').textContent = 'Generation: ' + (llm.enabled ? 'OpenAI-compatible' : 'offline fallback');
    byId('settings-source').textContent = (source.active || 'unknown') + (source.database_configured ? ' (DATABASE_URL set)' : '');
    byId('settings-generation').textContent = (llm.provider || 'unknown') + (llm.model ? ' · ' + llm.model : '');
    byId('settings-qdrant').textContent = status.qdrant?.configured ? (status.qdrant.collection || 'configured') : 'not configured (lexical fallback)';
    byId('settings-tools').textContent = (status.tools?.count ?? '—') + ' tools · POST /mcp';
  } catch (error) {
    byId('stat-source').textContent = 'Error';
    message(error.message, true);
  }
}
async function checkHealth() {
  try {
    const health = await api('/health');
    byId('health-dot').className = 'status-dot ok';
    byId('health-label').textContent = 'API online';
    byId('settings-health').textContent = 'Online · v' + health.version;
    const ready = await fetch('/ready', {cache:'no-store'});
    const data = await ready.json();
    byId('settings-ready').textContent = ready.ok ? 'Ready (' + data.data_source + ')' : 'Not ready';
  } catch (error) {
    byId('health-dot').className = 'status-dot bad';
    byId('health-label').textContent = 'API unavailable';
    byId('settings-health').textContent = error.message;
  }
}

byId('ask-form').addEventListener('submit', async event => {
  event.preventDefault();
  message('');
  const button = byId('ask-submit');
  button.disabled = true;
  button.textContent = 'Generating…';
  try {
    const result = await api('/rag/query', 'POST', {
      medications: splitMedications(byId('ask-medications').value),
      query: byId('ask-query').value.trim() || null,
      match_all_medications: byId('ask-match-all').checked,
      limit: Number(byId('ask-limit').value) || 10,
    });
    renderAnswer(result.generation, result.generation.citations);
    const evidenceCardEl = byId('ask-evidence-card');
    evidenceCardEl.hidden = false;
    renderEvidence(byId('ask-evidence'), result);
    const tools = result.workflow?.steps || [];
    byId('ask-output').append(el('p', 'Workflow: ' + tools.join(' → '), 'trace'));
    message('Answer generated from ' + (result.evidence || []).length + ' passage(s).');
  } catch (error) {
    message(error.message, true);
  } finally {
    button.disabled = false;
    button.textContent = 'Generate answer';
  }
});

byId('search-form').addEventListener('submit', async event => {
  event.preventDefault();
  message('');
  try {
    const result = await api('/evidence/search', 'POST', {
      medications: splitMedications(byId('search-medications').value),
      query: byId('search-query').value.trim() || null,
      limit: 10,
      match_all_medications: false,
    });
    renderEvidence(byId('search-output'), result);
  } catch (error) { message(error.message, true); }
});

async function loadTools() {
  try {
    const data = await api('/rag/tools');
    byId('tool-list').replaceChildren();
    const select = byId('tool-name');
    select.replaceChildren();
    for (const tool of data.tools || []) {
      const card = el('div', '', 'tool-card');
      card.append(el('h3', tool.name));
      card.append(el('p', tool.description));
      byId('tool-list').append(card);
      const option = el('option', tool.name);
      option.value = tool.name;
      select.append(option);
    }
  } catch (error) { message(error.message, true); }
}
byId('tool-run').addEventListener('click', async () => {
  message('');
  try {
    const args = JSON.parse(byId('tool-args').value || '{}');
    const result = await api('/rag/tools/call', 'POST', {name: byId('tool-name').value, arguments: args});
    byId('tool-output').textContent = JSON.stringify(result, null, 2);
  } catch (error) { message(error.message, true); }
});

for (const button of document.querySelectorAll('[data-suite]')) {
  button.addEventListener('click', async () => {
    message('');
    byId('benchmark-output').replaceChildren(el('p', 'Running benchmark…', 'empty'));
    try {
      const report = await api('/api/benchmark', 'POST', {suite: button.dataset.suite});
      byId('benchmark-output').replaceChildren();
      for (const key of ['retrieval', 'generation']) {
        const suite = report[key];
        if (!suite) continue;
        byId('benchmark-output').append(el('h2', suite.suite[0].toUpperCase() + suite.suite.slice(1) + ' · ' + suite.cases + ' cases'));
        const grid = el('div', '', 'metric-grid');
        for (const [name, value] of Object.entries(suite.metrics)) {
          const metric = el('div', '', 'metric');
          metric.append(el('span', name), el('strong', String(value)));
          grid.append(metric);
        }
        byId('benchmark-output').append(grid, el('p', suite.note, 'muted'));
      }
      byId('benchmark-output').append(el('p', 'Total cases: ' + report.summary.total_cases, 'trace'));
      message('Benchmark complete.');
    } catch (error) {
      byId('benchmark-output').replaceChildren(empty('Benchmark failed.'));
      message(error.message, true);
    }
  });
}

byId('check-health').addEventListener('click', () => { checkHealth(); loadStatus(); });
window.addEventListener('hashchange', () => { message(''); renderPage(); });
renderPage();
checkHealth();
loadStatus();
loadTools();
