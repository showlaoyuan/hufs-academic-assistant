export function element(tag, text, className) {
  const result = document.createElement(tag);
  if (text != null) result.textContent = text;
  if (className) result.className = className;
  return result;
}

const paths = {
  home: '<path d="m3 10 9-7 9 7v10H3z M9 20v-7h6v7"/>',
  qa: '<path d="M21 12a8 8 0 0 1-8 8H4l2-4a8 8 0 1 1 15-4Z M9 12h6"/>',
  sources: '<path d="M5 3h10l4 4v14H5z M14 3v5h5 M8 12h8 M8 16h8"/>',
  about: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5 M12 8h.01"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18 M8 3v4 M16 3v4 M8 15h8"/>',
  book: '<path d="M3 5h6l3 2 3-2h6v14h-6l-3 2-3-2H3z M12 7v14"/>',
  archive: '<path d="M4 9h16v12H4z M2 4h20v5H2z M9 13h6"/>',
  cap: '<path d="m2 9 10-5 10 5-10 5z M6 11v6c4 3 8 3 12 0v-6 M22 9v7"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  send: '<path d="m12 19 0-14 M5 12l7-7 7 7"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  flask: '<path d="M9 3h6 M10 3v6l-6 10a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2L14 9V3 M7 15h10"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 5V4H4v12h1"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  check: '<path d="m5 12 4 4 10-10"/>',
  exclamation: '<circle cx="12" cy="12" r="9"/><path d="M12 7v6 M12 17h.01"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v6m4-6v6"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18 M12 3a16 16 0 0 1 0 18 16 16 0 0 1 0-18Z"/>',
  layers: '<path d="m3 9 9-5 9 5-9 5z M3 13l9 5 9-5 M3 17l9 5 9-5"/>',
};

export function icon(name) {
  const wrapper = element('span');
  wrapper.innerHTML = '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">' + paths[name] + '</svg>';
  return wrapper.firstChild;
}

export function button(label, {action, variant = 'secondary', symbol, type = 'button', iconOnly = false} = {}) {
  const control = element('button', null, 'button ' + variant);
  control.type = type;
  if (symbol) control.append(icon(symbol));
  if (iconOnly) control.setAttribute('aria-label', label);
  else control.append(element('span', label));
  if (action) control.onclick = action;
  return control;
}

export function link(label, href, {variant = 'text-link', symbol, trailing} = {}) {
  const control = element('a', null, variant);
  control.href = href;
  if (symbol) control.append(icon(symbol));
  control.append(element('span', label));
  if (trailing) control.append(icon(trailing));
  return control;
}

export function serviceCard({title, description, category, symbol, active, action}) {
  const control = element('button', null, 'service-card');
  control.type = 'button';
  control.onclick = action;
  control.setAttribute('aria-pressed', String(active));
  const top = element('span', null, 'service-top');
  const tile = element('span', null, 'icon-tile');
  tile.append(icon(symbol));
  top.append(tile, element('span', category, 'category'));
  const body = element('span', null, 'service-body');
  const arrow = icon('chevron');
  arrow.classList.add('service-arrow');
  body.append(element('strong', title), arrow);
  control.append(top, body, element('span', description, 'service-description'));
  return control;
}

export function emptyState(title, description, symbol = 'qa') {
  const state = element('div', null, 'empty-state surface');
  const tile = element('span', null, 'icon-tile');
  tile.append(icon(symbol));
  state.append(tile, element('h2', title), element('p', description));
  return state;
}

export function status(title, variant = 'info') {
  const box = element('div', null, 'feedback ' + variant);
  box.setAttribute('role', variant === 'error' ? 'alert' : 'status');
  box.append(icon(variant === 'error' ? 'exclamation' : 'about'), element('span', title));
  return box;
}

export function skeleton(label) {
  const box = element('div', null, 'skeleton-box');
  box.setAttribute('role', 'status');
  box.append(element('span', label, 'loading-label'));
  for (let line = 0; line < 3; line++) {
    const bar = element('span', null, 'skeleton-line');
    bar.setAttribute('aria-hidden', 'true');
    box.append(bar);
  }
  return box;
}

export function accordion(label, items, {open = false, onToggle} = {}) {
  const shell = element('div', null, 'accordion');
  const key = 'accordion-' + (++accordionId);
  const header = button(label, {variant: 'accordion-trigger'});
  header.prepend(icon('layers'));
  header.append(icon('down'));
  const body = element('div', null, 'accordion-body');
  const clip = element('div', null, 'accordion-clip');
  body.id = key;
  clip.append(...items);
  body.append(clip);
  header.setAttribute('aria-controls', key);
  function update(next) {
    header.setAttribute('aria-expanded', String(next));
    body.inert = !next;
    body.setAttribute('aria-hidden', String(!next));
    shell.classList.toggle('is-open', next);
  }
  header.onclick = () => {
    const next = header.getAttribute('aria-expanded') !== 'true';
    update(next);
    onToggle?.(next);
  };
  update(open);
  shell.append(header, body);
  return shell;
}
let accordionId = 0;

export function definitionList(entries) {
  const list = element('dl', null, 'details-list');
  for (const [key, value] of entries) {
    if (value == null || value === '') continue;
    list.append(element('dt', key), element('dd', value));
  }
  return list;
}

export function sourceLink(url, label) {
  if (typeof url !== 'string') return null;
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== 'https:' || parsed.username || parsed.password) return null;
    const source = link(label, parsed.href, {trailing: 'arrow'});
    source.target = '_blank';
    source.rel = 'noopener noreferrer';
    return source;
  } catch {
    return null;
  }
}

const modal = document.querySelector('dialog');
let dismissing = false;

export function closeDialog() {
  if (!modal.open || dismissing) return;
  dismissing = true;
  modal.classList.add('closing');
  const animations = modal.getAnimations();
  Promise.allSettled(animations.map(animation => animation.finished)).then(() => {
    modal.close();
    modal.classList.remove('closing');
    dismissing = false;
  });
}

export function dialog({title, close, content, actions}) {
  if (modal.open) return;
  const heading = element('h2', title);
  heading.id = 'dialog-title';
  const top = element('div', null, 'dialog-heading');
  top.append(heading, button(close, {variant: 'icon-button', symbol: 'close', iconOnly: true, action: closeDialog}));
  const footer = element('div', null, 'dialog-actions');
  footer.append(...actions);
  modal.replaceChildren(top, content, footer);
  modal.showModal();
  const initial = modal.querySelector('[data-initial-focus]');
  initial?.focus();
}

modal.addEventListener('cancel', event => {
  event.preventDefault();
  closeDialog();
});
let backdropDown = false;
modal.addEventListener('pointerdown', event => { backdropDown = event.target === modal; });
modal.addEventListener('click', event => {
  if (event.target === modal && backdropDown) closeDialog();
});

let toastTimer;
export function toast(message, kind = 'success') {
  const region = document.querySelector('#toast');
  region.replaceChildren(icon(kind === 'success' ? 'check' : 'exclamation'), element('span', message));
  region.dataset.kind = kind;
  region.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => region.classList.remove('visible'), 2400);
}

export function copyButton(label, value, success, failure, {iconOnly = false} = {}) {
  const control = button(label, {variant: iconOnly ? 'icon-button' : 'compact', symbol: 'copy', iconOnly});
  control.classList.add('copy-control');
  let reset;
  function clearFeedback() {
    control.firstElementChild.replaceWith(icon('copy'));
    if (iconOnly) control.setAttribute('aria-label', label);
    else control.removeAttribute('aria-label');
    delete control.dataset.feedback;
  }
  control.onclick = async () => {
    if (control.dataset.feedback === 'busy') return;
    clearTimeout(reset);
    control.dataset.feedback = 'busy';
    try {
      await navigator.clipboard.writeText(value);
      control.dataset.feedback = 'success';
      control.firstElementChild.replaceWith(icon('check'));
      control.setAttribute('aria-label', label + ' · ' + success);
      document.querySelector('#interaction-status').replaceChildren(element('span', success));
      reset = setTimeout(clearFeedback, 1500);
    } catch {
      clearFeedback();
      toast(failure, 'error');
    }
  };
  return control;
}
