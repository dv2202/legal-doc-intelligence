// Sample questions shown as chips on the Ask screen: one per route, with real values from the sample
// (out/metadata.jsonl). Edit freely before a demo; run each once beforehand to warm the answer cache.

export interface DemoQuestion {
  label: string
  question: string
  org?: 'org_a' | 'org_b'
  expect: string
}

export const DEMO_QUESTIONS: DemoQuestion[] = [
  {
    label: 'Stored fact',
    question: 'What is the order date of Criminal Miscellaneous No.27377 of 2012?',
    org: 'org_a',
    expect: 'Answered from the stored field with its proof quote, no model call.',
  },
  {
    label: 'Read one file',
    question: 'In Criminal Miscellaneous No.27377 of 2012, what bail conditions did the court impose?',
    org: 'org_a',
    expect: 'Not a stored field: finds the one file, reads it, cites the page.',
  },
  {
    label: 'Search across files',
    question: 'Which orders discuss bail for offences under the Excise Act?',
    org: 'org_a',
    expect: 'Hybrid search (BM25 + vectors, RRF), rerank, verified citations.',
  },
  {
    label: 'Exact term',
    question: 'Which documents mention makhana?',
    org: 'org_a',
    expect: 'Every file with the exact word (not top-k), each cited; no answer-writer call.',
  },
  {
    label: 'Every file in a set',
    question: 'List all Patna High Court orders from 2012',
    org: 'org_a',
    expect: '"Patna High Court" is matched to the stored court name; list from Postgres.',
  },
  {
    label: 'Ambiguous',
    question: 'Summarise the Indian High Court order from 2012',
    org: 'org_a',
    expect: 'Several files match a single-file question, so it asks which one.',
  },
  {
    label: 'Org isolation',
    question: 'Which documents mention makhana?',
    org: 'org_b',
    expect: 'Same question as another organisation: not found. The org filter is in code.',
  },
]
