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
    question: 'In Criminal Miscellaneous No.27377 of 2012, what did the court order?',
    org: 'org_a',
    expect: 'Finds the one file, reads it, cites the page.',
  },
  {
    label: 'Search across files',
    question: 'Which documents mention makhana?',
    org: 'org_a',
    expect: 'Hybrid search (BM25 + vectors), rerank, verified citations.',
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
