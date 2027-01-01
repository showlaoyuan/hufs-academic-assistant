function adaptAnswer(payload) {
  const citationByChunk = new Map();
  for (const citation of payload.citations) {
    const citations = citationByChunk.get(citation.chunk_id) ?? [];
    citations.push(citation.quote_ko);
    citationByChunk.set(citation.chunk_id, citations);
  }
  return {
    answer: payload.answer,
    needsGraduationScope: payload.needs_graduation_scope,
    status: payload.error?.code ?? 'ok',
    unbound_citations: payload.unbound_citations,
    language: payload.question_language_hint,
    displayState: {insufficient_evidence: 'insufficient', scope_clarification: 'scope_clarification', campus_not_covered: 'campus_not_covered'}[payload.behavior],
    cited_ids: [...citationByChunk.keys()],
    candidates: payload.retrieved.map(evidence => ({
      id: evidence.chunk_id,
      label: '[' + evidence.source_id + ']',
      aliases: ['[' + evidence.rank + ']'],
      text: citationByChunk.get(evidence.chunk_id)?.join('\n\n') ?? evidence.text_ko,
      filename: evidence.filename,
      locator: evidence.location,
      url: evidence.official_url,
    })),
  };
}

export function createResearchApi() {
  async function request(path, options, allowTruncated = false) {
    const result = await fetch(path, options);
    const payload = await result.json();
    const evidenceFallback = allowTruncated && payload.error?.code === 'output_truncated'
      && Array.isArray(payload.retrieved);
    if (!result.ok && !evidenceFallback) throw new Error(payload.error?.code || 'research_failure');
    return payload;
  }

  return {
    metadata: () => request('/api/research'),
    async ask(question, signal, {allowTruncated = false} = {}) {
      const payload = await request('/api/ask', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({question}),
        signal,
      }, allowTruncated);
      return adaptAnswer(payload);
    },
  };
}
