// Mock API (VITE_MOCK=1). The JSON files are snapshots of the real backend's non-paid endpoints
// (/schemas, /results, /docs/search, /doc); /ask answers below mirror real smoke-test runs of conqr/ask.py.
// Refresh the snapshots with: see web/README.md.
import type { AskResponse, DocDetail, DocHit } from '../api.ts'
import doc from './doc.json'
import docMakhana from './doc_makhana.json'
import docsSearch from './docs_search.json'
import resultsJson from './results.json'
import schemasJson from './schemas.json'

export const schemas = schemasJson
export const results = resultsJson

const DEMO_DOC = doc.doc_id
const MAKHANA_DOC = docMakhana.doc_id

export function mockDoc(docId: string, org: string): DocDetail {
  const d = docId === MAKHANA_DOC ? docMakhana : doc
  if (d.org_id !== org) throw new Error('not found in your organisation')
  return d as unknown as DocDetail
}

export function mockSearch(q: string, org: string): DocHit[] {
  if (org !== 'org_a') return []
  const s = q.trim().toLowerCase()
  return (docsSearch as unknown as DocHit[]).filter((h) => !s || h.title.toLowerCase().includes(s) || h.doc_id.toLowerCase().includes(s) || h.kind.toLowerCase().includes(s))
}

const base = { not_found: false, asked_user: false, cache_hit: false }

export function mockAsk(question: string, org: string): AskResponse {
  const q = question.toLowerCase()
  if (q.includes('makhana')) {
    if (org !== 'org_a') {
      return {
        ...base, route: 'search', answer: 'Not found in the documents.', citations: [], retrieved: [], not_found: true,
        latency_ms: 17120, cost_usd: 0.023,
        plan: { scope: 'many', intent: 'find', entities: {}, search_query: 'documents mentioning makhana', keywords: 'makhana' },
        filter: {},
        trace: [
          { step: 'cache', ms: 3, detail: { hit: false } },
          { step: 'router', ms: 1840, detail: { scope: 'many', intent: 'find', entities: {}, search_query: 'documents mentioning makhana', keywords: 'makhana' } },
          { step: 'filter', ms: 12, detail: { how: {}, candidates: null, note: `no entity filters; org filter ${org} applied in code` } },
          { step: 'gate1', ms: 0, detail: { decision: 'many', reason: 'question is about any matching document' } },
          { step: 'gate2', ms: 0, detail: { decision: 'find', reason: 'find documents by content' } },
          { step: 'retrieval', ms: 820, detail: { hits: [], reranked: [], note: 'BM25 and vector search both filtered to org_b: no chunk mentions makhana' } },
          { step: 'answer', ms: 13900, detail: { claims: 0 } },
          { step: 'citation_check', ms: 4, detail: { kept: 0, dropped: [] } },
          { step: 'total', ms: 17120, detail: { cost_usd: 0.023, latency_ms: 17120, model_calls: 3 } },
        ],
      }
    }
    return {
      ...base, route: 'search',
      answer: 'One document mentions makhana: a Letters Patent Appeal before the Patna High Court about the settlement of a jalkar (fishery) for fishing and makhana cultivation, where the rate charged for settlement was challenged.',
      citations: [{ doc_id: MAKHANA_DOC, page: 1, quote: 'charge proportionate annual rate for settlement of jalkar for fishing and makhana' }],
      retrieved: [MAKHANA_DOC, DEMO_DOC], latency_ms: 31800, cost_usd: 0.02,
      plan: { scope: 'many', intent: 'find', entities: {}, search_query: 'documents mentioning makhana', keywords: 'makhana' },
      filter: {},
      trace: [
        { step: 'cache', ms: 2, detail: { hit: false } },
        { step: 'router', ms: 1910, detail: { scope: 'many', intent: 'find', entities: {}, search_query: 'documents mentioning makhana', keywords: 'makhana' } },
        { step: 'filter', ms: 9, detail: { how: {}, candidates: null, note: 'no entity filters; org filter applied in code' } },
        { step: 'gate1', ms: 0, detail: { decision: 'many', reason: 'question is about any matching document' } },
        { step: 'gate2', ms: 0, detail: { decision: 'find', reason: 'find documents by content' } },
        {
          step: 'retrieval', ms: 1450, detail: {
            hits: [
              { doc_id: MAKHANA_DOC, page: 1, bm25_rank: 1, vector_rank: 1, rrf: 0.0328 },
              { doc_id: MAKHANA_DOC, page: 2, bm25_rank: 2, vector_rank: 4, rrf: 0.0318 },
              { doc_id: DEMO_DOC, page: 1, bm25_rank: null, vector_rank: 6, rrf: 0.0152 },
            ],
            reranked: [{ doc_id: MAKHANA_DOC, page: 1, score: 0.97 }, { doc_id: MAKHANA_DOC, page: 2, score: 0.61 }],
          },
        },
        { step: 'answer', ms: 27300, detail: { claims: 2 } },
        { step: 'citation_check', ms: 6, detail: { kept: 1, dropped: [{ doc_id: DEMO_DOC, reason: 'quote not found in the cited file' }] } },
        { step: 'total', ms: 31800, detail: { cost_usd: 0.02, latency_ms: 31800, model_calls: 3 } },
      ],
    }
  }
  if (org !== 'org_a') {
    return {
      ...base, route: 'one_file', answer: 'Not found in the documents.', citations: [], retrieved: [], not_found: true,
      latency_ms: 9800, cost_usd: 0.012, trace: [{ step: 'cache', ms: 2, detail: { hit: false } }],
    }
  }
  if (q.includes('27377') && q.includes('order date')) {
    return {
      ...base, route: 'metadata_fact',
      answer: 'order date: 2012-07-31 (in "Mahanth Choudhary v. The State Of Bihar — Criminal Miscellaneous No.27377 of 2012")',
      citations: [{ doc_id: DEMO_DOC, page: 1, quote: 'ORAL ORDER \n \n2 \n31-07-2012 \nHeard learned counsel for the petitioner and' }],
      retrieved: [DEMO_DOC], latency_ms: 2900, cost_usd: 0.002,
      plan: { scope: 'single', intent: 'fact', field: 'order_date', entities: { case_number: 'Criminal Miscellaneous No.27377 of 2012' }, search_query: 'order date Criminal Miscellaneous No.27377 of 2012', keywords: '27377' },
      filter: { case_number: 'exact' },
      trace: [
        { step: 'cache', ms: 2, detail: { hit: false } },
        { step: 'router', ms: 2700, detail: { scope: 'single', intent: 'fact', field: 'order_date', entities: { case_number: 'Criminal Miscellaneous No.27377 of 2012' }, search_query: 'order date Criminal Miscellaneous No.27377 of 2012', keywords: '27377' } },
        { step: 'filter', ms: 38, detail: { how: { case_number: 'exact' }, candidates: 1, sample: [DEMO_DOC] } },
        { step: 'gate1', ms: 0, detail: { decision: 'one_file', reason: 'single-file question, exactly 1 file matches' } },
        { step: 'gate2', ms: 4, detail: { decision: 'stored_field', reason: 'order_date is stored with status ok: answer from SQL, no model call' } },
        { step: 'citation_check', ms: 3, detail: { kept: 1, dropped: [] } },
        { step: 'total', ms: 2900, detail: { cost_usd: 0.002, latency_ms: 2900, model_calls: 1 } },
      ],
    }
  }
  if (q.includes('27377')) {
    return {
      ...base, route: 'one_file',
      answer: 'The court granted bail. The petitioner, Mahanth Choudhary (father-in-law of the deceased, in custody under Sections 302 and 201/34 IPC), was ordered released on bail bonds of Rs 10,000 with two sureties, because no specific overt act was alleged against him.',
      citations: [
        { doc_id: DEMO_DOC, page: 1, quote: 'let the petitioner, namely, Mahanth Choudhary be released on bail on furnishing bail bonds of Rs 10,000/-' },
        { doc_id: DEMO_DOC, page: 1, quote: 'no specific allegation of any overt act has been levelled against the petitioner' },
      ],
      retrieved: [DEMO_DOC], latency_ms: 21800, cost_usd: 0.014,
      plan: { scope: 'single', intent: 'question', entities: { case_number: 'Criminal Miscellaneous No.27377 of 2012' }, search_query: 'what the court ordered in Criminal Miscellaneous No.27377 of 2012', keywords: '27377' },
      filter: { case_number: 'exact' },
      trace: [
        { step: 'cache', ms: 2, detail: { hit: false } },
        { step: 'router', ms: 2100, detail: { scope: 'single', intent: 'question', entities: { case_number: 'Criminal Miscellaneous No.27377 of 2012' } } },
        { step: 'filter', ms: 41, detail: { how: { case_number: 'exact' }, candidates: 1, sample: [DEMO_DOC] } },
        { step: 'gate1', ms: 0, detail: { decision: 'one_file', reason: 'single-file question, exactly 1 file matches' } },
        { step: 'gate2', ms: 0, detail: { decision: 'read_file', reason: 'not a stored field; file is small (under 60,000 characters): whole text to the answer agent' } },
        { step: 'answer', ms: 19500, detail: { claims: 2 } },
        { step: 'citation_check', ms: 5, detail: { kept: 2, dropped: [] } },
        { step: 'total', ms: 21800, detail: { cost_usd: 0.014, latency_ms: 21800, model_calls: 2 } },
      ],
    }
  }
  if (q.includes('list') || q.includes('all ')) {
    return {
      ...base, route: 'list_all',
      answer: '9 matching documents:\n- Mahanth Choudhary v. The State Of Bihar — Criminal Miscellaneous No.27377 of 2012\n- Civil Writ Jurisdiction Case No.406 of 2012\n- Civil Writ Jurisdiction Case No.4629 of 2012\n- Criminal Miscellaneous No.23697 of 2012\n- … 5 more',
      citations: [{ doc_id: DEMO_DOC, page: 1, quote: 'Criminal Miscellaneous No.27377 of 2012' }],
      retrieved: [DEMO_DOC], latency_ms: 3500, cost_usd: 0.004,
      plan: { scope: 'many', intent: 'list', entities: { court: 'HIGH COURT OF JUDICATURE AT PATNA', date_from: '2012-01-01', date_to: '2012-12-31' } },
      filter: { court: 'exact', date: 'range' },
      trace: [
        { step: 'cache', ms: 2, detail: { hit: false } },
        { step: 'router', ms: 3100, detail: { scope: 'many', intent: 'list', entities: { court: 'HIGH COURT OF JUDICATURE AT PATNA', date_from: '2012-01-01', date_to: '2012-12-31' }, note: '"Patna High Court" mapped to the stored court name given in the prompt' } },
        { step: 'filter', ms: 55, detail: { how: { court: 'exact', date: 'range' }, candidates: 9 } },
        { step: 'gate1', ms: 0, detail: { decision: 'many', reason: 'question is about every file in a set' } },
        { step: 'gate2', ms: 0, detail: { decision: 'list_metadata', reason: 'answerable from stored fields: list straight from Postgres, no file read' } },
        { step: 'citation_check', ms: 8, detail: { kept: 9, dropped: [] } },
        { step: 'total', ms: 3500, detail: { cost_usd: 0.004, latency_ms: 3500, model_calls: 1 } },
      ],
    }
  }
  if (q.includes('summar')) {
    return {
      ...base, route: 'ask_user', asked_user: true,
      answer: '16 documents match. Which one do you mean?\n- Mahanth Choudhary v. The State Of Bihar — Criminal Miscellaneous No.27377 of 2012\n- Civil Writ Jurisdiction Case No.406 of 2012\n- Civil Writ Jurisdiction Case No.4629 of 2012\n- … 13 more',
      citations: [], retrieved: [DEMO_DOC], latency_ms: 3100, cost_usd: 0.001,
      plan: { scope: 'single', intent: 'question', entities: { kind: 'Indian High Court judgment / order', date_from: '2012-01-01', date_to: '2012-12-31' } },
      filter: { kind: 'exact', date: 'range' },
      trace: [
        { step: 'cache', ms: 2, detail: { hit: false } },
        { step: 'router', ms: 2900, detail: { scope: 'single', intent: 'question', entities: { kind: 'Indian High Court judgment / order' } } },
        { step: 'filter', ms: 60, detail: { how: { kind: 'exact', date: 'range' }, candidates: 16 } },
        { step: 'gate1', ms: 0, detail: { decision: 'ask_user', reason: 'single-file question but 16 files match: ask instead of guessing' } },
        { step: 'total', ms: 3100, detail: { cost_usd: 0.001, latency_ms: 3100, model_calls: 1 } },
      ],
    }
  }
  return {
    ...base, route: 'search', answer: 'Not found in the documents.', citations: [], retrieved: [], not_found: true,
    latency_ms: 8000, cost_usd: 0.01,
    trace: [{ step: 'cache', ms: 2, detail: { hit: false } }, { step: 'total', ms: 8000, detail: { cost_usd: 0.01, latency_ms: 8000, model_calls: 2 } }],
  }
}
