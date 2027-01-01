import {createResearchApi} from '/research-api.js';
import {locales} from '/locales.js';
import {showAnswer} from './answer-preview/result.js';

const api = createResearchApi();
const text = {
  ko: {brand:'학사 도우미',label:'어떤 도움이 필요하세요?',placeholder:'학사 질문을 입력하세요…',send:'질문하기',footer:'한국외국어대학교 컴퓨터공학부 졸업논문 연구용 프로토타입',home:'홈',qa:'질의응답',sources:'자료',about:'시스템 소개',topics:['수강신청','학점 및 재수강','휴학·복학 및 학적','시험 및 논문'],questions:['수강신청은 어떻게 하나요?','재수강 성적 기준이 궁금해요.','대학원 휴학은 어떻게 신청하나요?','대학원 시험과 논문 요건이 궁금해요.']},
  zh: {brand:'学事助手',label:'你想了解什么？',placeholder:'输入学事问题…',send:'提问',footer:'韩国外国语大学计算机工程系毕业论文研究原型',home:'首页',qa:'问答',sources:'资料',about:'系统介绍',topics:['选课','学分与重修','休复学及学籍','考试与论文'],questions:['怎样选课？','重修成绩按什么规则计算？','研究生如何申请休学？','研究生的考试与论文要求是什么？']},
  en: {brand:'Academic Assistant',label:'What would you like to know?',placeholder:'Enter an academic question…',send:'Ask',footer:'Undergraduate thesis research prototype · HUFS Department of Computer Engineering',home:'Home',qa:'Q&A',sources:'Sources',about:'About',topics:['Registration','Credits and retakes','Leave and enrollment','Exams and theses'],questions:['How do I register for courses?','How are course retakes graded?','How do I apply for graduate leave?','What are the graduate exam and thesis requirements?']},
};
const conciseCopy = {
  ko: {
    truncated: '답변이 길어 중간에 잘렸습니다. 짧은 답변을 요청할 수 있습니다.',
    button: '짧게 답변 요청',
    instruction: '한두 문장과 짧은 공식 인용 하나로 답하세요. 적용 조건에 따라 달라지면 필요한 조건을 하나만 물어보세요.',
  },
  zh: {
    truncated: '模型回答超长，未能完整返回。可以请求简短回答。',
    button: '请求简短回答',
    instruction: '请用一到两句话简答，只引用一条简短的韩文原文。若答案取决于适用条件，请只问一个必要的澄清问题。',
  },
  en: {
    truncated: 'The answer was cut off. You can request a shorter answer.',
    button: 'Request a short answer',
    instruction: 'Answer in one or two sentences with one short Korean quotation. If the rule depends on missing details, ask one necessary clarifying question.',
  },
};
const symbols = [
  '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4m8-4v4"/>',
  '<path d="M3 5h6l3 2 3-2h6v14h-6l-3 2-3-2H3zM12 7v14"/>',
  '<path d="M4 9h16v12H4zM2 4h20v5H2zM9 13h6"/>',
  '<path d="m2 9 10-5 10 5-10 5zM6 11v6c4 3 8 3 12 0v-6m6-8v7"/>',
];
const field = document.querySelector('#question');
const composer = field.form;
let locale = 'ko';
let submitting = false;
const requestStatus = document.querySelector('#request-status');
const send = composer.querySelector('.send');
const concise = composer.querySelector('.concise[type=submit]');
let truncatedQuestion = '';

let pendingQuestion = '';
let submittedQuestion = '';
const followupCopy = {
  ko: {hint: '직전 질문에 조건을 추가할 수 있습니다.', reset: '새 질문'},
  zh: {hint: '可直接补充上一题的条件。', reset: '开始新问题'},
  en: {hint: 'You can add details to the previous question.', reset: 'Start a new question'},
};
const resetFollowup = document.querySelector('#reset-followup');

function setPending(question) {
  pendingQuestion = question;
  resetFollowup.hidden = !pendingQuestion;
  requestStatus.textContent = question ? followupCopy[locale].hint : '';
}

resetFollowup.onclick = () => {
  clearTruncation();
  setPending('');
  field.focus();
};

function isSupplement(input) {
  return input.length <= 200 && !/[?？]|(?:多少|如何|怎么|是否|吗\s*$|what|how|can i|어떻게|되나요|인가요)/i.test(input);
}

function clearTruncation() {
  if (!truncatedQuestion) return;
  truncatedQuestion = '';
  concise.hidden = true;
  requestStatus.textContent = '';
}

function questionLanguage(question) {
  const counts = [
    ['ko', (question.match(/[가-힣]/g) ?? []).length],
    ['zh', (question.match(/[\u4e00-\u9fff]/g) ?? []).length],
    ['en', (question.match(/[A-Za-z]/g) ?? []).length],
  ];
  const [language, count] = counts.sort((a, b) => b[1] - a[1])[0];
  return count ? language : 'zh';
}
document.querySelectorAll('#nav a').forEach(link => {
  link.addEventListener('click', () => document.querySelector('#nav').hidePopover());
});
function topicButtons(values, questions) {
  return values.map((title, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'shortcut';
    button.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">' + symbols[index] + '</svg>';
    button.append(document.createTextNode(title));
    button.onclick = () => {
      document.querySelector('main .selected')?.classList.remove('selected');
      button.classList.add('selected');
      clearTruncation();
      setPending('');
      field.value = questions[index];
      field.focus({preventScroll:true});
    };
    return button;
  });
}
function render() {
  const copy = text[locale];
  document.documentElement.lang = locale;
  document.documentElement.dataset.language = locale;
  document.querySelectorAll('[data-copy]').forEach(el => { el.textContent = copy[el.dataset.copy]; });
  document.querySelectorAll('[data-lang]').forEach(el => { el.setAttribute('aria-pressed', String(el.dataset.lang === locale)); });
  field.placeholder = copy.placeholder;
  concise.textContent = conciseCopy[locale].button;
  resetFollowup.textContent = followupCopy[locale].reset;
  if (pendingQuestion && !submitting && !truncatedQuestion) requestStatus.textContent = followupCopy[locale].hint;
  if (truncatedQuestion) requestStatus.textContent = conciseCopy[locale].truncated;
  for (const route of ['sources', 'about']) {
    const link = document.querySelector('#nav [data-copy="' + route + '"]');
    link.href = '/workspace' + (locale === 'ko' ? '' : '?lang=' + locale) + '#' + route;
  }
  document.querySelector('.shortcuts').replaceChildren(...topicButtons(copy.topics,copy.questions));
}
document.querySelectorAll('[data-lang]').forEach(el => { el.onclick = () => { locale = el.dataset.lang; render(); }; });
composer.onsubmit = async event => {
  event.preventDefault();
  const question = field.value.trim();
  if (!question || submitting) return;
  const language = locale;
  const askShort = event.submitter === concise && question === truncatedQuestion;
  const combined = askShort ? submittedQuestion
    : pendingQuestion && isSupplement(question) ? pendingQuestion + '\n' + question : question;
  submittedQuestion = combined;
  const requestQuestion = askShort
    ? combined + '\n\n' + conciseCopy[questionLanguage(combined)].instruction
    : combined;
  clearTruncation();
  submitting = true;
  send.disabled = true;
  resetFollowup.disabled = true;
  composer.setAttribute('aria-busy', 'true');
  requestStatus.textContent = locales[language].loading;
  try {
    const result = await api.ask(requestQuestion, undefined, {allowTruncated: true});
    await showAnswer(combined, result, language);
    if (result.status === 'output_truncated' && field.value.trim() === question) {
      truncatedQuestion = question;
      concise.hidden = false;
      requestStatus.textContent = conciseCopy[locale].truncated;
    } else {
      if (field.value.trim() === question) field.value = '';
      setPending(result.displayState === 'scope_clarification' ? combined : '');
    }
  } catch (error) {
    if (error.message === 'output_truncated' && field.value.trim() === question) {
      truncatedQuestion = question;
      concise.hidden = false;
      requestStatus.textContent = conciseCopy[locale].truncated;
    } else {
      requestStatus.textContent = locales[locale].failure;
    }
  } finally {
    submitting = false;
    send.disabled = false;
    resetFollowup.disabled = false;
    composer.removeAttribute('aria-busy');
  }
};
field.addEventListener('input', () => {
  if (field.value.trim() !== truncatedQuestion) clearTruncation();
});
field.addEventListener('keydown', event => {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  composer.requestSubmit();
});
render();
