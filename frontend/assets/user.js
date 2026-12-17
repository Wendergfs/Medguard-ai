'use strict';
const byId = id => document.getElementById(id);

function el(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}
function feedback(text, error = false) {
  const box = byId('user-feedback');
  box.textContent = text || '';
  box.hidden = !text;
  box.classList.toggle('error', !!error);
}
function api(path, data) {
  return fetch(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(data),
    cache: 'no-store',
  }).then(async response => {
    if (!response.ok) {
      let detail = {};
      try { detail = await response.json(); } catch {}
      const message = typeof detail.detail === 'string' ? detail.detail
        : Array.isArray(detail.detail) ? detail.detail.map(x => x.msg).join('; ')
        : 'The search could not be completed. Please try again.';
      throw new Error(message);
    }
    return response.json();
  });
}
function splitMedications(value) {
  return value.split(',').map(x => x.trim()).filter(Boolean);
}
function sourceLink(url) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === 'https:' && ['api.fda.gov', 'dailymed.nlm.nih.gov'].includes(parsed.hostname)) {
      const link = el('a', 'Read the source record ↗', 'ref-link');
      link.href = parsed.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
      return link;
    }
  } catch {}
  return el('span', 'Source link unavailable', 'muted');
}
function plainStatus(status) {
  const mapping = {
    direct_pair_evidence_requires_review: 'Both medication names appear together in a label passage.',
    class_level_evidence_requires_review: 'A drug class mentioned in the label may be relevant.',
    co_mention_evidence_requires_review: 'Both names appear in a label passage, but not as a direct pair.',
    single_medication_evidence_requires_review: 'Label passages about this medication were found.',
    potentially_conflicting_evidence_requires_review: 'The passages may differ. An expert should review them.',
    insufficient_evidence: 'Not enough matching label information was found.',
    incomplete_medication_resolution: 'At least one name could not be matched to a medication concept.',
  };
  return mapping[status] || 'The available sources were checked.';
}
function renderAnswer(result) {
  const generation = result.generation;
  byId('user-result').hidden = false;
  byId('user-badge').replaceChildren(
    el('span', generation.abstained ? 'Not enough information' : 'Based on label sources',
      'badge ' + (generation.abstained ? 'warn' : 'good'))
  );

  const answerBox = byId('user-answer');
  answerBox.replaceChildren();
  const parts = String(generation.answer || '').split(/(\[\d+\])/g);
  for (const part of parts) {
    const match = /^\[(\d+)\]$/.exec(part);
    if (match) {
      const sup = el('sup', part);
      sup.title = 'Go to source ' + match[1];
      sup.addEventListener('click', () => {
        const target = byId('source-' + match[1]);
        if (target) target.scrollIntoView({behavior: 'smooth', block: 'center'});
      });
      answerBox.append(sup);
    } else if (part) {
      answerBox.append(document.createTextNode(part));
    }
  }
  byId('user-note').textContent = generation.abstained
    ? 'Try different medication names or a broader question.'
    : 'Every statement is linked to a label passage below. This is not a clinical conclusion.';

  const sources = byId('user-sources');
  sources.replaceChildren();
  const citations = generation.citations || [];
  byId('user-source-intro').textContent = citations.length
    ? 'These are the passages used above.'
    : 'No passages were used.';
  for (const citation of citations) {
    const card = el('article', '', 'evidence-item');
    card.id = 'source-' + citation.number;
    card.append(el('div', '[' + citation.number + '] FDA label passage', 'evidence-title'));
    card.append(el('div', (citation.effective_time || 'Date unavailable') +
      (citation.version ? ' · version ' + citation.version : ''), 'evidence-meta'));
    card.append(el('p', citation.excerpt || ''));
    card.append(sourceLink(citation.citation_url));
    sources.append(card);
  }
  sources.append(el('p', plainStatus(
    (result.evidence_verification || {}).status), 'muted'));
}

for (const example of document.querySelectorAll('.example')) {
  example.addEventListener('click', () => {
    byId('user-medications').value = example.dataset.medications;
    byId('user-query').value = example.dataset.query;
    byId('user-form').requestSubmit();
  });
}

byId('user-form').addEventListener('submit', async event => {
  event.preventDefault();
  feedback('');
  const button = byId('user-submit');
  button.disabled = true;
  button.textContent = 'Searching…';
  try {
    const result = await api('/rag/query', {
      medications: splitMedications(byId('user-medications').value),
      query: byId('user-query').value.trim() || null,
      match_all_medications: false,
      limit: 10,
    });
    renderAnswer(result);
  } catch (error) {
    feedback(error.message, true);
  } finally {
    button.disabled = false;
    button.textContent = 'Search the label sources';
  }
});
