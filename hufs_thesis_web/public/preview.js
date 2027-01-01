// Synthetic layout fixtures. The standard workspace never imports this module.
export const scenarios = ['answer', 'loading', 'insufficient', 'error', 'empty', 'long'];

export const documents = [{
  title: 'UI 미리보기 문서 · 합성 테스트 데이터',
  type: 'UI preview',
  term: '',
  topics: [0, 1, 2, 3],
}];

const passage = '이 문장은 UI 테스트용으로 만든 합성 예시입니다. 실제 대학 문서에 포함된 문장이나 학사 규정이 아닙니다.';

export function exampleResult(scenario, language, strings) {
  if (scenario === 'insufficient') return {displayState: 'insufficient', status: 'ok', language};
  const candidates = [
    {id: 'preview-01', label: '[1]', text: passage, filename: strings.sampleFile, locator: strings.sampleLocation},
    {id: 'preview-02', label: '[2]', text: passage, filename: strings.sampleFile, locator: strings.sampleLocation},
  ];
  const answer = scenario === 'long'
    ? [strings.sampleAnswer + ' [1]', ...Array(7).fill(strings.longText)].join('\n\n')
    : strings.sampleAnswer + ' [1]';
  return {answer, status: 'ok', language, candidates, cited_ids: ['preview-01']};
}
