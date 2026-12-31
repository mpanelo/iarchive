'use strict';
const byId = id => document.getElementById(id);
const token = location.hash.slice(1);
let state;
let busy = false;

async function request(path, body) {
  const options = {headers: {Authorization: `Bearer ${token}`}, cache: 'no-store'};
  if (body !== undefined) {
    options.method = 'POST';
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Could not save the selection.');
  return result;
}

const viewer = byId('viewer');
const enlargement = byId('enlargement');
let viewNumber = 0;
byId('close-viewer').onclick = () => viewer.close();
viewer.onclose = () => {
  viewNumber++;
  enlargement.replaceChildren();
};

async function preview(tile, size) {
  const response = await fetch('/api/preview/' + tile.dataset.index + '/' + size, {
    headers: {Authorization: 'Bearer ' + token}, cache: 'no-store'
  });
  if (response.status === 409) {
    viewer.close();
    paint({...state, phase: 'stopped', saved: false, draft_digest: null});
  }
  if (!response.ok) throw new Error('Preview unavailable');
  const image = new Image();
  image.alt = tile.getAttribute('aria-label').slice(8);
  const url = URL.createObjectURL(await response.blob());
  try {
    image.src = url;
    await image.decode();
    return image;
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function loadTile(tile) {
  try {
    const image = await preview(tile, 'thumb');
    tile.querySelector('small').replaceWith(image);
    tile.disabled = false;
    tile.onclick = async () => {
      const number = ++viewNumber;
      enlargement.textContent = 'Loading…';
      viewer.showModal();
      try {
        const large = await preview(tile, 'large');
        if (number === viewNumber) enlargement.replaceChildren(large);
      } catch {
        if (number === viewNumber) enlargement.textContent = 'Larger preview unavailable';
      }
    };
  } catch {
    tile.querySelector('small').textContent = 'Preview unavailable · Keep in iCloud';
  }
  paint(state);
}

function startGallery() {
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        observer.unobserve(entry.target);
        loadTile(entry.target);
      }
    }
  }, {rootMargin: '200px'});
  document.querySelectorAll('.tile').forEach(tile => observer.observe(tile));
}

function paint(next) {
  state = next;
  if (!byId('cards').children.length) {
    byId('cards').innerHTML = state.cards;
    if (state.mode === 'review_draft') startGallery();
  }
  const selected = new Set(state.selected);
  const closed = state.phase !== 'reviewing';
  const draft = state.mode === 'review_draft';
  document.querySelectorAll('.selection input').forEach(input => {
    input.checked = selected.has(input.value);
    const card = input.closest('article');
    input.disabled = busy || closed || (draft && !input.checked && card.querySelector('.tile').disabled);
    card.classList.toggle('selected', input.checked);
    card.classList.toggle('kept', !input.checked);
    card.querySelector('.selection-label').textContent = draft ?
      (input.checked ? 'Consider for removal' : 'Keep in iCloud') : (input.checked ? 'Remove from cloud' : 'Keep in cloud');
  });
  byId('selection-summary').textContent = `${state.count} selected · ${state.total - state.count} kept`;
  byId('save-status').textContent = busy ? 'Updating selection…' : closed ?
    (draft ? 'Review closed or evidence changed. Prepare a new review to continue.' : 'Review closed. Check Terminal for the result.') : draft ?
    (state.saved ? 'Draft saved. Close this page or adjust your selection.' : 'Previous draft retired. Save before closing.') :
    state.count === 0 ? 'All items will be kept. Cancel in Terminal, or select an item.' :
    state.saved ? 'Copy the confirmation below, then paste it into Terminal.' : 'Unsaved changes. Previous confirmation is no longer valid.';
  byId('save').textContent = draft ? (state.saved ? 'Draft saved' : 'Save draft') : (state.saved ? 'Continue to confirmation' : 'Save selection');
  byId('save').disabled = busy || closed || (draft ? state.saved : state.count === 0);
  byId('select-all').disabled = busy || closed || state.count === state.total;
  byId('keep-all').disabled = busy || closed || state.count === 0;
  const digest = draft ? state.draft_digest : state.confirmation;
  byId('next-step').hidden = busy || !digest || closed;
  byId('confirmation').value = digest || '';
  byId('copy').disabled = busy || !digest || closed;
  const verification = byId('verification-status');
  if (verification) {
    verification.replaceChildren();
    Object.entries(state.verification).forEach(([label, value]) => {
      const term = document.createElement('dt');
      const detail = document.createElement('dd');
      term.textContent = label;
      detail.textContent = value;
      verification.append(term, detail);
    });
  }
  const backups = byId('backups');
  if (!backups.children.length) state.roots.forEach((root, index) => {
    const row = document.createElement('li');
    const label = document.createElement('strong');
    label.textContent = `Copy ${index + 1}`;
    const path = document.createElement('code');
    path.textContent = root;
    row.append(label, path);
    backups.append(row);
  });
}

async function change(path, body) {
  if (busy || !state) return;
  busy = true;
  byId('message').textContent = '';
  byId('copy-status').textContent = '';
  // Update only card states, never replace the page or its illustrations.
  paint(body.selected ? {...state, selected: body.selected, count: body.selected.length,
    saved: false, confirmation: null, draft_digest: null} : state);
  let next = state;
  try {
    next = await request(path, body);
  } catch (error) {
    byId('message').textContent = error.message;
    try { next = await request('/api/state'); }
    catch (_) {
      next = {...state, saved: false, confirmation: null, draft_digest: null, phase: 'stopped'};
      byId('message').textContent = state.mode === 'review_draft' ? 'Review connection lost. Reopen a new review before saving.' :
        'Review connection lost. Do not use an earlier confirmation; check Terminal.';
    }
  } finally {
    busy = false;
    paint(next);
    if (path === '/api/save' && state.confirmation) showConfirmation();
  }
}

function showConfirmation() {
  byId('next-step').scrollIntoView({block: 'center'});
  byId('copy').focus({preventScroll: true});
}

byId('cards').addEventListener('change', event => {
  if (!event.target.matches('.selection input')) return;
  const selected = [...document.querySelectorAll('.selection input:checked')].map(input => input.value);
  change('/api/draft', {revision: state.revision, selected});
});
byId('select-all').addEventListener('click', () => change('/api/draft', {
  revision: state.revision, selected: [...document.querySelectorAll('.selection input')].map(input => input.value)
}));
byId('keep-all').addEventListener('click', () => change('/api/draft', {revision: state.revision, selected: []}));
byId('save').addEventListener('click', () => {
  if (state.saved) showConfirmation();
  else change('/api/save', {revision: state.revision});
});
byId('copy').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(state.draft_digest || state.confirmation);
    byId('copy-status').textContent = state.mode === 'review_draft' ? 'Draft digest copied. This is not a removal confirmation.' :
      'Copied. Paste into the waiting Terminal to run the simulation.';
  } catch (_) {
    byId('confirmation').focus();
    byId('confirmation').select();
    byId('copy-status').textContent = state.mode === 'review_draft' ? 'Copy the selected draft digest.' :
      'Copy the selected text, then paste it into Terminal.';
  }
});
if (!token) byId('message').textContent = 'Open the complete review link printed in Terminal.';
else request('/api/state').then(paint).catch(error => { byId('message').textContent = error.message; });
