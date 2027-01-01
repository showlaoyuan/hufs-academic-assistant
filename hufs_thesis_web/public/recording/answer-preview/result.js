import {locales} from '/locales.js';

const main = document.querySelector('main');
const results = element('div', '', 'qa-results');
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const stylesheet = document.createElement('link');
stylesheet.rel = 'stylesheet';
stylesheet.href = new URL('./result.css', import.meta.url);
const stylesReady = new Promise((resolve, reject) => {
  stylesheet.onload = resolve;
  stylesheet.onerror = reject;
});
document.head.append(stylesheet);

function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function enter(node, stage) {
  if (reducedMotion.matches || !node.animate) return;
  node.animate([
    {opacity: 0, translate: '0 8px', filter: 'blur(3px)', visibility: 'hidden'},
    {opacity: 1, translate: '0 0', filter: 'blur(0)', visibility: 'visible'},
  ], {delay: stage * 225, duration: 700, easing: 'cubic-bezier(.32,.32,.28,1)', fill: 'backwards'});
}

function copyButton(label, value, strings) {
  const control = element('button', label, 'qa-control');
  control.type = 'button';
  control.setAttribute('aria-live', 'polite');
  let reset;
  control.onclick = async () => {
    try {
      await navigator.clipboard.writeText(value);
      control.textContent = strings.copied;
    } catch {
      control.textContent = strings.failure;
    }
    clearTimeout(reset);
    reset = setTimeout(() => { control.textContent = label; }, 1500);
  };
  return control;
}

function evidenceRow(evidence, strings) {
  const disclosure = element('details', '', 'qa-evidence-row');
  const title = element('summary', [evidence.label, evidence.filename, evidence.locator].filter(Boolean).join(' · '));
  const chevron = element('span', '', 'qa-chevron');
  chevron.setAttribute('aria-hidden', 'true');
  title.append(chevron);
  const passage = element('blockquote', evidence.text);
  passage.lang = 'ko';
  const metadata = element('dl');
  for (const [label, value] of [[strings.file, evidence.filename], [strings.locator, evidence.locator], [strings.block, evidence.id]]) {
    metadata.append(element('dt', label), element('dd', value));
  }
  disclosure.append(title, passage, metadata, copyButton(strings.copyEvidence, evidence.text, strings));
  if (evidence.url) {
    const link = element('a', strings.link, 'qa-control');
    link.href = evidence.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    disclosure.append(' ', link);
  }
  return {disclosure, title, chevron};
}

const evidenceFallbackCopy = {
  ko: {
    heading: '검색한 공식 근거',
    notice: '모델 답변이 잘렸습니다. 아래는 이번 질문에 검색된 공식 원문입니다.',
    clarify: '졸업 총학점은 입학연도와 학과 및 이수 유형에 따라 달라집니다. 캠퍼스, 학번, 전공명을 알려 주세요.',
  },
  zh: {
    heading: '检索到的官方证据',
    notice: '模型回答被截断。以下是本次检索到的官方原文。',
    clarify: '毕业总学分要按对应的学分表核对。请补充校区、入学年份和专业名称，并注明是否修读双专业。',
  },
  en: {
    heading: 'Official passages retrieved',
    notice: 'The model answer was cut off. Here are the official passages retrieved for this question.',
    clarify: 'Graduation credits depend on the applicable credit table. Please provide your campus, entry year, program, and whether you pursue a double major.',
  },
};

function renderTruncated(record, result, language) {
  const responseLanguage = result.language || language;
  const copy = evidenceFallbackCopy[responseLanguage];
  const strings = locales[responseLanguage];
  const section = element('section', '', 'qa-evidence');
  section.append(element('h3', result.needsGraduationScope ? strings.answerTitle : copy.heading, 'qa-evidence-heading'));
  if (result.needsGraduationScope) {
    section.append(element('p', copy.clarify, 'qa-answer-text'));
  } else {
    section.append(element('p', copy.notice, 'qa-preview-notice'));
  }
  const candidates = result.candidates;
  if (candidates.length) {
    const disclosure = element('details', '', 'qa-evidence-row');
    disclosure.append(element('summary', strings.candidates));
    disclosure.append(...candidates.map(item => evidenceRow(item, strings).disclosure));
    section.append(disclosure);
  }
  record.append(section);
}

function setView(active) {
  main.classList.toggle('has-qa-results', active);
  results.hidden = !active;
}

window.addEventListener('popstate', event => {
  for (const animation of results.getAnimations({subtree: true})) animation.cancel();
  setView(Boolean(event.state?.hufsAnswer && results.childElementCount));
});

function mountRecord(record) {
  if (!results.isConnected) main.append(results);
  results.prepend(record);
  if (!main.classList.contains('has-qa-results')) {
    history.pushState({...history.state, hufsAnswer: true}, '');
    setView(true);
  }
  window.scrollTo({top: 0, behavior: 'instant'});
}

export async function showAnswer(question, result, language) {
  await stylesReady;
  const strings = locales[result.language || language];
  const record = element('article', '', 'qa-result');
  record.lang = result.language || language;
  const prompt = element('div', '', 'qa-question');
  const questionText = element('h2', question);
  questionText.dir = 'auto';
  prompt.append(element('span', strings.questionTitle), questionText);

  if (result.status === 'output_truncated') {
    record.append(prompt);
    renderTruncated(record, result, language);
    mountRecord(record);
    enter(prompt, 0);
    enter(record.querySelector('.qa-evidence'), 1);
    return;
  }

  const cited = new Set(result.cited_ids);
  const rows = new Map(result.candidates.filter(item => cited.has(item.id)).map(evidence =>
    [evidence.label, evidenceRow(evidence, strings)]
  ));
  const header = element('div', '', 'qa-answer-heading');
  const copy = copyButton(strings.copy, result.answer, strings);
  header.append(element('h3', strings.answerTitle), copy);
  const insufficient = {
    ko: '답변을 뒷받침할 공식 근거가 부족합니다.',
    zh: '现有官方证据不足以支持回答。',
    en: 'The available official evidence is insufficient.',
  };
  const noticeText = result.displayState === 'insufficient' ? insufficient[language]
    : result.unbound_citations > 0 ? strings.unboundCitation
    : rows.size === 0 && !result.displayState ? strings.noCitation : '';
  const notice = element('p', noticeText, 'qa-preview-notice');
  const answer = element('p', '', 'qa-answer-text');
  answer.dir = 'auto';
  const parts = result.answer.split(/(\[(?:S\d+(?:\s*,\s*S\d+)*|\d+)\]|\(S\d+(?:\s*,\s*S\d+)*\))/g);
  for (const part of parts.flatMap((segment, index) => index % 2 && segment.includes('S') ? segment.split(/(S\d+)/g) : [segment])) {
    const row = rows.get(part) ?? rows.get('[' + part + ']');
    if (!row) {
      answer.append(part);
      continue;
    }
    const mark = element('button', part, 'qa-reference');
    mark.type = 'button';
    mark.onclick = () => {
      row.disclosure.open = true;
      row.title.focus({preventScroll: true});
      row.disclosure.scrollIntoView({block: 'nearest', behavior: reducedMotion.matches ? 'instant' : 'smooth'});
    };
    answer.append(mark);
  }
  const evidenceHeading = element('h3', strings.evidenceHeading, 'qa-evidence-heading');
  const evidence = element('section', '', 'qa-evidence');
  evidence.append(evidenceHeading, ...Array.from(rows.values(), row => row.disclosure));
  record.append(prompt, header);
  if (noticeText) record.append(notice);
  record.append(answer);
  if (rows.size) record.append(evidence);
  const candidates = result.candidates.filter(item => !cited.has(item.id));
  if (candidates.length) {
    const disclosure = element('details', '', 'qa-evidence-row');
    disclosure.append(element('summary', strings.candidates));
    disclosure.append(...candidates.map(item => evidenceRow(item, strings).disclosure));
    record.append(disclosure);
  }
  mountRecord(record);

  enter(prompt, 0);
  enter(header, 1);
  enter(notice, 1);
  enter(answer, 2);
  enter(evidenceHeading, 3);
  [...rows.values()].forEach((row, index) => {
    enter(row.disclosure, 3 + index);
    enter(row.chevron, 3 + rows.size);
  });
  enter(copy, 3 + rows.size);
}
