import {locales} from './locales.js';
import {
  accordion, button, closeDialog, copyButton, definitionList, dialog, element, emptyState,
  icon, link, skeleton, sourceLink, status, toast,
} from './components.js';

const routes = ['home', 'qa', 'sources', 'about'];
const topicIcons = ['calendar', 'book', 'archive', 'cap'];
const root = document.querySelector('main');
const nav = document.querySelector('nav');
const languages = document.querySelector('.languages');
const banner = document.querySelector('#preview-banner');
const footer = document.querySelector('footer');
const skip = document.querySelector('#skip');
const brand = document.querySelector('.brand');
const start = new URL(location.href);
const preview = start.searchParams.get('preview') === '1' ? await import('./preview.js') : null;
const api = !preview && document.body.dataset.researchApi === 'on'
  ? (await import('./research-api.js')).createResearchApi() : null;

let locale = Object.hasOwn(locales, start.searchParams.get('lang')) ? start.searchParams.get('lang') : 'ko';
let page;
let selectedTopic = null;
let draft = '';
let records = [];
let recordSequence = 0;
let pending = null;
let submitFeedbackTimer;
let submitFeedback = false;
let routeTransition;
let research = {};
let scenario = preview && preview.scenarios.includes(start.searchParams.get('state'))
  ? start.searchParams.get('state') : 'empty';
const t = () => locales[locale];
const motion = matchMedia('(prefers-reduced-motion: reduce)');
const resultEntryDuration = 700;
const resultEntryGap = 225;
const navItems = routes.map(route => {
  const item = link('', '#' + route, {variant: 'nav-item', symbol: route});
  item.addEventListener('click', () => { if (nav.matches(':popover-open')) nav.hidePopover(); });
  nav.append(item);
  return item;
});
const footerIdentity = element('div');
const previewLink = link('', '#qa', {symbol: 'flask', variant: 'text-link menu-preview'});
nav.append(previewLink);
footer.append(footerIdentity);

function modeUrl(previewMode, route, state) {
  const params = new URLSearchParams();
  if (previewMode) params.set('preview', '1');
  if (locale !== 'ko') params.set('lang', locale);
  if (previewMode && state && state !== 'empty') params.set('state', state);
  return '/workspace' + (params.size ? '?' + params : '') + '#' + route;
}

function setUrlState(route = page) {
  history.replaceState(null, '', modeUrl(Boolean(preview), route, scenario));
}

function renderChrome() {
  document.documentElement.lang = locale;
  document.documentElement.dataset.locale = locale;
  nav.dataset.page = page;
  nav.setAttribute('aria-label', t().navLabel);
  document.querySelector('.menu-toggle').setAttribute('aria-label', t().navLabel);
  brand.querySelector('.brand-name').textContent = t().brandName;
  languages.setAttribute('aria-label', t().languageLabel);
  navItems.forEach((item, index) => {
    item.lastElementChild.textContent = t().nav[index];
    if (routes[index] === page) item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  });
  for (const item of languages.querySelectorAll('button')) {
    item.setAttribute('aria-pressed', String(item.dataset.lang === locale));
  }
  skip.textContent = t().skip;
  footerIdentity.replaceChildren(element('strong', t().title));
  if (page !== 'home') footerIdentity.append(element('p', t().disclaimer));
  previewLink.hidden = Boolean(preview);
  previewLink.lastElementChild.textContent = t().preview;
  previewLink.href = modeUrl(true, 'home');
  if (preview) {
    const bar = element('div', null, 'layout preview-shell');
    const identity = element('div', null, 'preview-identity');
    identity.append(icon('flask'), element('strong', t().preview), element('span', t().previewNotice));
    const controls = element('div', null, 'preview-actions');
    controls.append(
      button(t().previewSettings, {action: openPreviewSettings, variant: 'compact', symbol: 'down'}),
      link(t().exit, modeUrl(false, page), {variant: 'text-link'}),
    );
    bar.append(identity, controls);
    banner.hidden = false;
    banner.replaceChildren(bar);
  }
}

function heading(title, lead, symbol) {
  const head = element('div', null, 'page-heading');
  if (symbol) {
    const tile = element('span', null, 'icon-tile');
    tile.append(icon(symbol));
    head.append(tile);
  }
  const copy = element('div');
  copy.append(element('h1', title));
  if (lead) copy.append(element('p', lead, 'lead'));
  head.append(copy);
  return head;
}

function composer() {
  const form = element('form', null, 'composer');
  const label = element('label', t().promptLabel, 'composer-label');
  label.htmlFor = 'question-input';
  const input = element('textarea');
  input.id = 'question-input';
  input.name = 'question';
  input.rows = 2;
  input.maxLength = 4000;
  input.required = true;
  input.autocomplete = 'off';
  input.placeholder = t().input;
  input.value = draft;
  const submit = button(t().ask, {variant: 'primary', symbol: 'send', type: 'submit'});
  submit.disabled = Boolean(pending);
  if (pending) {
    submit.setAttribute('aria-busy', 'true');
    const spinner = element('span', null, 'spinner');
    spinner.setAttribute('aria-hidden', 'true');
    submit.firstElementChild.replaceWith(spinner);
    submit.dataset.feedback = 'busy';
    submit.setAttribute('aria-label', t().loading);
  } else if (submitFeedback && page === 'qa') {
    submit.firstElementChild.replaceWith(icon('check'));
    submit.dataset.feedback = 'success';
  }
  const actions = element('div', null, 'composer-actions');
  const note = element('span', null, 'composer-note');
  note.append(icon('globe'), element('span', '한국어 · 中文 · English'));
  actions.append(note, submit);
  input.oninput = () => { draft = input.value; };
  let composing = false;
  input.oncompositionstart = () => { composing = true; };
  input.oncompositionend = () => { composing = false; };
  input.onkeydown = event => {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing || composing || event.keyCode === 229) return;
    event.preventDefault();
    if (!event.repeat && !pending) form.requestSubmit();
  };
  form.onsubmit = event => {
    event.preventDefault();
    const question = input.value.trim();
    if (!question) {
      input.value = '';
      draft = '';
      input.reportValidity();
      return;
    }
    if (pending) return;
    submitQuestion(question);
  };
  form.append(label, input, actions);
  return form;
}

function fillQuestion(question) {
  const input = root.querySelector('#question-input');
  draft = question;
  input.value = question;
  input.focus({preventScroll: true});
  input.setSelectionRange(question.length, question.length);
}

function renderHome() {
  const home = element('section', null, 'home-workspace');
  const intro = element('div', null, 'home-intro');
  const title = element('h1', t().titleStart);
  title.append(document.createTextNode(' '), element('span', t().titleEnd));
  intro.append(element('p', 'HUFS Academic Assistant', 'home-identity'), title, element('p', t().homeLead));
  home.append(intro, composer());

  const examples = element('section', null, 'home-examples');
  const suggestions = element('div', null, 'suggestion-row');
  t().suggestions.forEach((suggestion, index) => suggestions.append(button(suggestion, {
    variant: 'suggestion', action: () => fillQuestion(t().questions[index]),
  })));
  examples.append(element('h2', t().exampleLabel), suggestions);
  home.append(examples);

  const services = element('div', null, 'topic-shortcuts');
  t().cardTitles.forEach((title, index) => {
    const control = button(title, {
      variant: 'shortcut', symbol: topicIcons[index],
      action: () => {
        selectedTopic = index;
        for (const item of services.querySelectorAll('button')) item.setAttribute('aria-pressed', String(item === control));
        fillQuestion(research.examples?.[index]?.[locale] || t().questions[index]);
      },
    });
    control.setAttribute('aria-pressed', String(selectedTopic === index));
    services.append(control);
  });
  home.append(services);
  return [home];
}

function renderQA() {
  const pageHead = heading(t().nav[1], t().single);
  const content = element('section', null, 'qa-main');
  if (!records.length) {
    content.append(emptyState(t().emptyTitle, t().emptyBody));
  } else {
    const list = element('div', null, 'answer-list');
    for (const record of records) list.append(answerCard(record));
    content.append(list);
    const clear = button(t().clear, {action: confirmClear, variant: 'secondary', symbol: 'trash'});
    clear.classList.add('history-control');
    clear.id = 'clear-history';
    pageHead.append(clear);
  }
  const follow = element('div', null, 'follow-up');
  follow.append(composer());
  content.append(follow);
  return [pageHead, content];
}

function evidenceCard(evidence, synthetic) {
  const card = element('article', null, 'evidence-card');
  const top = element('div', null, 'evidence-top');
  top.append(element('strong', evidence.label ?? evidence.id, 'citation-number'));
  top.append(element('span', synthetic ? t().sampleDocs : t().sources));
  top.append(copyButton(t().copyEvidence, evidence.text, t().copied, t().failure, {iconOnly: true}));
  const passage = element('blockquote', evidence.text, 'passage');
  passage.lang = 'ko';
  card.append(top, passage, definitionList([
    [t().file, evidence.filename], [t().locator, evidence.locator], [t().block, evidence.id],
  ]));
  if (!synthetic) card.append(sourceLink(evidence.url, t().link) || element('p', t().unavailable, 'muted'));
  return card;
}

function resultEntry(node, start, now) {
  if (start === undefined || motion.matches || now >= start + resultEntryDuration) return node;
  // Main is rebuilt on response and on locale changes. Continue from the same time.
  node.classList.add('result-entry');
  node.style.setProperty('--entry-duration', resultEntryDuration + 'ms');
  node.style.setProperty('--entry-delay', (start - now) + 'ms');
  return node;
}

function answerCard(record) {
  const card = element('article', null, 'surface answer-card');
  card.dataset.recordId = record.id;
  const now = performance.now();
  const entry = record.entry;
  if (entry) entry.question ??= now;
  const questionStart = entry?.question;
  const loadingStart = entry && questionStart + resultEntryGap;
  if (entry && (record.result || record.error)) {
    entry.response ??= Math.max(now, loadingStart);
  }
  const responseStart = entry?.response;
  const question = element('div', null, 'question-block');
  const label = element('span', t().questionTitle, 'field-caption');
  const questionText = element('h2', record.question);
  questionText.dir = 'auto';
  question.append(label, questionText);
  card.append(resultEntry(question, questionStart, now));
  if (record.error) {
    card.append(resultEntry(status(record.error === 'offline' ? t().offline : t().failure, 'error'), responseStart, now));
    const retry = button(t().retry, {action: () => submitQuestion(record.question, record), symbol: 'arrow'});
    retry.disabled = Boolean(pending);
    card.append(resultEntry(retry, entry && responseStart + resultEntryGap, now));
    return card;
  }
  if (!record.result) {
    card.append(resultEntry(skeleton(t().loading), loadingStart, now));
    return card;
  }

  const {answer, status: resultStatus, language, raw_output: raw, displayState} = record.result;
  const candidates = Array.isArray(record.result.candidates) ? record.result.candidates : [];
  const ids = Array.isArray(record.result.cited_ids) ? record.result.cited_ids : [];
  const candidateMap = new Map(candidates.map(evidence => [evidence.id, evidence]));
  const cited = [...new Set(ids)].filter(id => candidateMap.has(id));
  const candidatesOnly = candidates.filter(evidence => !cited.includes(evidence.id));
  const bodyStart = entry && responseStart + resultEntryGap;
  const evidenceStart = entry && bodyStart + resultEntryGap;
  const actionStart = entry && bodyStart + (answer && cited.length ? cited.length + 1 : 1) * resultEntryGap;
  const header = element('div', null, 'answer-heading');
  header.append(element('h3', t().answerTitle));
  if (preview) header.append(element('span', t().preview, 'badge'));
  if (answer) {
    header.append(resultEntry(copyButton(t().copy, answer, t().copied, t().failure), actionStart, now));
  }
  card.append(resultEntry(header, responseStart, now));
  if (displayState === 'insufficient') card.append(resultEntry(status(t().noEvidence), bodyStart, now));
  const sources = new Map();
  function sourceDisclosure(id, isCited) {
    const evidence = candidateMap.get(id);
    const summary = [evidence.label ?? evidence.id, evidence.filename, evidence.locator].filter(Boolean).join(' · ');
    const disclosure = accordion(summary, [evidenceCard(evidence, preview)], {
      open: record.open.has(id),
      onToggle(next) {
        if (next) record.open.add(id);
        else record.open.delete(id);
      },
    });
    if (isCited && evidence.label) {
      sources.set(evidence.label, disclosure);
      for (const alias of evidence.aliases ?? []) sources.set(alias, disclosure);
    }
    return disclosure;
  }

  const citedRows = cited.map(id => sourceDisclosure(id, true));
  if (answer) {
    const passage = element('p', null, 'answer-text');
    passage.lang = language || '';
    passage.dir = 'auto';
    const references = /\[(?:S[1-9]\d*(?:\s*,\s*S[1-9]\d*)*|\d+)\]|\(S[1-9]\d*(?:\s*,\s*S[1-9]\d*)*\)/g;
    const parts = [];
    let offset = 0;
    for (const match of answer.matchAll(references)) {
      parts.push([answer.slice(offset, match.index), null]);
      if (/^\[\d+\]$/.test(match[0])) {
        parts.push([match[0], sources.get(match[0])]);
      } else {
        for (const part of match[0].split(/(S\d+)/g)) {
          parts.push([part, sources.get('[' + part + ']')]);
        }
      }
      offset = match.index + match[0].length;
    }
    parts.push([answer.slice(offset), null]);
    for (const [part, target] of parts) {
      if (!target) {
        passage.append(document.createTextNode(part));
        continue;
      }
      const citation = button(part, {variant: 'inline-reference', action: () => {
        const trigger = target.querySelector('.accordion-trigger');
        if (trigger.getAttribute('aria-expanded') === 'false') trigger.click();
        trigger.focus({preventScroll: true});
        trigger.scrollIntoView({block: 'center', behavior: motion.matches ? 'instant' : 'smooth'});
      }});
      citation.setAttribute('aria-controls', target.querySelector('.accordion-body').id);
      passage.append(citation);
    }
    card.append(resultEntry(passage, bodyStart, now));
  }
  if (resultStatus !== 'ok' || ids.some(id => !candidateMap.has(id))) {
    card.append(resultEntry(status([t().invalid, resultStatus].filter(Boolean).join(' '), 'error'), bodyStart, now));
  }
  if (record.result.unbound_citations > 0) {
    card.append(resultEntry(status(t().unboundCitation), bodyStart, now));
  }
  if (answer && !citedRows.length && !displayState) card.append(resultEntry(status(t().noCitation), bodyStart, now));
  if (answer && citedRows.length) {
    const evidence = element('section', null, 'answer-evidence');
    evidence.append(resultEntry(element('h3', t().evidenceHeading), evidenceStart, now));
    citedRows.forEach((row, index) => {
      const chevron = row.querySelector('.accordion-trigger').lastElementChild;
      resultEntry(chevron, actionStart, now);
      evidence.append(resultEntry(row, entry && evidenceStart + index * resultEntryGap, now));
    });
    card.append(evidence);
  }
  if (answer && candidatesOnly.length) {
    const disclosure = accordion(t().candidates, candidatesOnly.map(item => sourceDisclosure(item.id, false)), {
      open: record.open.has('candidates'),
      onToggle(next) {
        if (next) record.open.add('candidates');
        else record.open.delete('candidates');
      },
    });
    card.append(resultEntry(disclosure, actionStart, now));
  }
  if (typeof raw === 'string') {
    card.append(resultEntry(accordion(t().raw, [element('pre', raw)]), actionStart, now));
  }
  return card;
}

function renderSources() {
  const items = preview ? preview.documents : research.documents ?? [];
  const pageHead = heading(t().sources, t().sourceLead, 'sources');
  if (!items.length) return [pageHead, emptyState(t().sourceEmptyTitle, t().sourceEmptyBody, 'sources')];
  const list = element('section', null, 'documents');
  for (const doc of items) {
    const card = element('article', null, 'surface document-card');
    const tile = element('span', null, 'icon-tile');
    tile.append(icon('sources'));
    const info = element('div', null, 'document-content');
    const name = element('h2', doc.title);
    name.lang = 'ko';
    info.append(name, definitionList([
      [t().type, doc.type], [t().term, doc.term], [t().blocks, doc.block_count],
      [t().scope, doc.topics?.map(index => t().topics[index]).filter(Boolean).join(' · ')],
    ]));
    info.append(preview ? element('p', t().previewNotice, 'muted')
      : (sourceLink(doc.url, t().link) || element('p', t().unavailable, 'muted')));
    card.append(tile, info);
    list.append(card);
  }
  return [pageHead, list];
}

function renderAbout() {
  const intro = element('section', null, 'about-intro surface');
  intro.append(element('span', t().research, 'category'), element('h2', t().projectTitle), element('p', t().about));
  const process = element('ol', null, 'process');
  for (const [index, step] of t().flowSteps.entries()) {
    const item = element('li');
    const tile = element('span', null, 'icon-tile');
    tile.append(icon(['qa', 'layers', 'book', 'sources'][index]));
    item.append(tile, element('span', step));
    process.append(item);
  }
  intro.append(process);
  const notes = element('section', null, 'surface about-notes');
  notes.append(element('h2', t().limits), element('p', t().snapshot));
  if (research.connected) {
    if (research.experiments?.[locale]) notes.append(element('p', research.experiments[locale]));
    if (research.metrics?.length) {
      notes.append(element('p', t().evaluation), definitionList(research.metrics.map(({label, value}) => [label, value])));
    }
  }
  return [heading(t().nav[3], null, 'about'), intro, notes];
}

function render({transition = false} = {}) {
  renderChrome();
  const view = element('div', null, 'page-view page-' + page);
  view.append(...[renderHome, renderQA, renderSources, renderAbout][routes.indexOf(page)]());
  root.replaceChildren(view);
  if (transition && !motion.matches) view.classList.add('enter');
}

function go(next) {
  if (next !== page) location.hash = next;
  else render();
}

function navigate() {
  const next = location.hash.slice(1);
  if (next === 'main' && page) return;
  const target = routes.includes(next) ? next : 'home';
  const changed = Boolean(page);
  const connectComposer = page === 'home' && target === 'qa' && pending &&
    !motion.matches && typeof document.startViewTransition === 'function';
  function update() {
    if (location.hash.slice(1) !== next) return;
    page = target;
    render({transition: changed && !connectComposer});
    window.scrollTo(0, 0);
    if (changed) root.focus({preventScroll: true});
  }
  routeTransition?.skipTransition();
  if (!connectComposer) {
    update();
    return;
  }
  const html = document.documentElement;
  html.classList.add('composer-transition');
  const transition = document.startViewTransition(update);
  routeTransition = transition;
  transition.finished.catch(() => {}).finally(() => {
    if (routeTransition === transition) {
      routeTransition = undefined;
      html.classList.remove('composer-transition');
    }
  });
}

function newRecord(question) {
  return {id: ++recordSequence, question, language: locale, open: new Set()};
}

function stopPending() {
  resetSubmitFeedback();
  pending?.abort();
  pending = null;
}

function applyScenario(next) {
  stopPending();
  scenario = next;
  records = [];
  if (next !== 'empty') {
    const record = newRecord(t().sampleQuestion);
    record.fixture = next;
    if (next === 'error') record.error = true;
    else if (next !== 'loading') record.result = preview.exampleResult(next, locale, t());
    records = [record];
  }
  if (page !== 'qa') {
    history.pushState(null, '', modeUrl(true, 'qa', scenario));
    navigate();
  } else {
    setUrlState();
    render();
    root.focus({preventScroll: true});
  }
}

function waitForPreview(signal) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, 950);
    signal.addEventListener('abort', () => {
      clearTimeout(timer);
      reject(signal.reason);
    }, {once: true});
  });
}

async function submitQuestion(question, retryRecord) {
  if (pending) return;
  resetSubmitFeedback();
  const record = retryRecord ?? newRecord(question);
  if (!retryRecord) {
    record.entry = {};
    records.unshift(record);
    draft = '';
  } else if (record.entry) {
    delete record.entry.response;
  }
  delete record.error;
  if (!preview && !api) {
    record.error = 'offline';
    go('qa');
    return;
  }
  const controller = new AbortController();
  pending = controller;
  if (page !== 'qa') go('qa');
  else { render(); window.scrollTo(0, 0); }
  const timeout = setTimeout(() => controller.abort(), 120000);
  try {
    if (preview) {
      const target = record.fixture || scenario;
      await waitForPreview(controller.signal);
      if (target === 'error') throw new Error('preview_network_error');
      const resultState = ['insufficient', 'long'].includes(target) ? target : 'answer';
      record.result = preview.exampleResult(resultState, record.language, locales[record.language]);
    } else record.result = await api.ask(question, controller.signal);
  } catch {
    record.error = true;
  } finally {
    clearTimeout(timeout);
    if (pending === controller) {
      pending = null;
      if (record.result?.status === 'ok' && !record.error && page === 'qa') {
        submitFeedback = true;
        submitFeedbackTimer = setTimeout(resetSubmitFeedback, 1200);
      }
      const active = document.activeElement;
      const card = active.closest('[data-record-id]');
      const selector = 'button, a[href]';
      const index = card ? [...card.querySelectorAll(selector)].indexOf(active) : -1;
      const selection = active.id === 'question-input' ? [active.selectionStart, active.selectionEnd] : null;
      const activeId = root.contains(active) ? active.id : '';
      render();
      const replacementCard = card && root.querySelector('[data-record-id="' + card.dataset.recordId + '"]');
      const replacement = activeId ? document.getElementById(activeId) : replacementCard?.querySelectorAll(selector)[index];
      replacement?.focus({preventScroll: true});
      if (selection && replacement) replacement.setSelectionRange(...selection);
    }
  }
}

function resetSubmitFeedback() {
  clearTimeout(submitFeedbackTimer);
  submitFeedback = false;
  const submit = root.querySelector('.composer button[data-feedback="success"]');
  if (submit) {
    submit.firstElementChild.replaceWith(icon('send'));
    delete submit.dataset.feedback;
  }
}

function confirmClear() {
  const cancel = button(t().cancel, {action: closeDialog});
  cancel.dataset.initialFocus = '';
  dialog({
    title: t().clear, close: t().close, content: element('p', t().confirmClear),
    actions: [cancel, button(t().clear, {variant: 'destructive', action: () => {
      closeDialog();
      stopPending();
      records = [];
      scenario = 'empty';
      setUrlState();
      render();
      const modal = document.querySelector('dialog');
      if (modal.open) modal.addEventListener('close', () => root.focus({preventScroll: true}), {once: true});
      else root.focus({preventScroll: true});
      toast(t().cleared);
    }})],
  });
}

function openPreviewSettings() {
  const fieldset = element('fieldset', null, 'scenario-grid');
  fieldset.append(element('legend', t().testLabel, 'sr-only'));
  for (const [index, option] of preview.scenarios.entries()) {
    const label = element('label', null, 'scenario');
    const radio = element('input');
    radio.type = 'radio';
    radio.name = 'scenario';
    radio.value = option;
    radio.checked = option === scenario;
    if (radio.checked) radio.dataset.initialFocus = '';
    label.append(radio, element('span', t().states[index]));
    fieldset.append(label);
  }
  dialog({
    title: t().previewSettings, close: t().close, content: fieldset,
    actions: [button(t().cancel, {action: closeDialog}),
      button(t().choose, {variant: 'primary', action: () => {
        const choice = fieldset.querySelector(':checked').value;
        closeDialog();
        const modal = document.querySelector('dialog');
        if (modal.open) modal.addEventListener('close', () => applyScenario(choice), {once: true});
        else applyScenario(choice);
      }})],
  });
}

const languageButtons = [...languages.querySelectorAll('button')];
for (const control of languageButtons) {
  control.onclick = () => {
    if (locale === control.dataset.lang) return;
    locale = control.dataset.lang;
    const requested = location.hash.slice(1);
    setUrlState(routes.includes(requested) ? requested : page);
    render();
  };
  control.onkeydown = event => {
    const index = languageButtons.indexOf(control);
    const selectors = {
      ArrowLeft: (index + languageButtons.length - 1) % languageButtons.length,
      ArrowRight: (index + 1) % languageButtons.length,
      Home: 0,
      End: languageButtons.length - 1,
    };
    if (!Object.hasOwn(selectors, event.key)) return;
    event.preventDefault();
    const next = languageButtons[selectors[event.key]];
    next.focus();
    next.click();
  };
}
skip.onclick = event => {
  event.preventDefault();
  root.focus();
  root.scrollIntoView();
};
brand.onclick = () => { if (page === 'home') window.scrollTo(0, 0); };
window.addEventListener('hashchange', navigate);
navigate();
if (preview && scenario !== 'empty') applyScenario(scenario);
if (api) {
  try { research = await api.metadata(); } catch { research = {}; }
  render();
}
