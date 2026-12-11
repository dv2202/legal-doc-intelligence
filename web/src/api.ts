// Typed client for the FastAPI backend. Dev: calls /api/* (Vite proxy). Prod: same origin, root paths.
// VITE_MOCK=1 serves the JSON in src/mocks instead (built from real prototype outputs).
import { getOrg } from './org.tsx'

export type Route = 'metadata_fact' | 'one_file' | 'search' | 'list_all' | 'ask_user' | string

export interface Citation { doc_id: string; page: number | null; quote: string }
export interface TraceStep { step: string; ms?: number | null; detail?: Record<string, unknown> | null }
export interface Plan {
  scope?: string; intent?: string; field?: string | null
  entities?: Record<string, unknown>; search_query?: string; keywords?: string | null
}
export interface AskResponse {
  route: Route; answer: string; citations: Citation[]; not_found: boolean; asked_user: boolean
  retrieved: string[]; latency_ms: number; cost_usd: number; cache_hit?: boolean
  plan?: Plan; filter?: Record<string, unknown>; trace?: TraceStep[]; error?: string
}
export interface OrgInfo { org_id: string; files?: number }
export interface DocHit { doc_id: string; title: string; kind: string; family: string; n_pages: number | null; extracted?: boolean; fields_ok?: number }
export interface DocField {
  name: string; layer: 'core' | 'family' | 'type' | 'older schema' | string; value: unknown
  quote: string | null; page: number | null
  status: 'ok' | 'review' | 'absent' | 'pending' | 'not extracted' | string; source?: 'model' | 'publisher' | string
}
export interface DocDetail {
  doc_id: string; org_id: string; kind: string; family: string; schema_version: string | null
  current_schema?: string | null; n_pages?: number | null
  fields: DocField[]; pages: { n: number; text: string }[]
}
export interface FieldSpec {
  name: string; type: string; required?: boolean; description?: string; applies_to?: string[]; enum?: string[]
}
export interface Decision {
  change: 'add' | 'drop' | string; field: string; proposal?: FieldSpec | null
  proof?: { doc_id?: string; quote?: string } | null; reason?: string | null
  fill?: number | null; quote_ok?: number | null; agreement?: number | null
  decision: 'accepted' | 'rejected' | string; why?: string | null
}
export interface TypeSchema {
  kind: string; family: string; slug: string; status: 'agent' | 'inherited' | string
  dev_files: number | null; version: number | null; decisions: Decision[]
  template_stats: Record<string, { fill?: number | null; quote_ok?: number | null; agreement?: number | null }>
  cost_usd: number | null; n_tests: number | null; test_files?: number | null; approved_by?: string | null
  /** Decisions made before the list-field fix (array; older mocks used {decisions}). */
  before_fix: Decision[] | { decisions: Decision[] } | null
  pending_rerun?: boolean; note?: string | null
}
export interface SchemasResponse {
  core: FieldSpec[]
  families: { name: string; description: string; fields: FieldSpec[]; publisher_fields: { name: string; source: string; why: string }[] }[]
  types: TypeSchema[]
  totals: { cost_usd: number; accepted: number; rejected: number; agent_types?: number; inherited_types?: number }
}
// Results are rendered defensively: any key may be missing.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type ResultsResponse = Record<string, any>
export interface Health { ok: boolean; indexed_chunks?: number; index_version?: string; error?: string }

export const MOCK = import.meta.env.VITE_MOCK === '1'
const BASE = import.meta.env.DEV ? '/api' : ''

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, {
    ...init,
    headers: { 'Content-Type': 'application/json', 'X-Org-Id': getOrg(), ...(init?.headers || {}) },
  })
  if (!res.ok) {
    let msg = res.statusText
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j)
    } catch { /* keep statusText */ }
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

const mocks = () => import('./mocks/index.ts')
const delay = (ms: number) => new Promise((r) => setTimeout(r, ms))

export const api = {
  async ask(question: string): Promise<AskResponse> {
    if (MOCK) { await delay(900); return (await mocks()).mockAsk(question, getOrg()) }
    return call('/ask', { method: 'POST', body: JSON.stringify({ question }) })
  },
  /** Streams each pipeline step as it finishes (server-sent events), then returns the checked answer.
   *  The answer arrives only whole, after the citation check. Falls back to /ask in mock mode. */
  async askStream(question: string, onStep: (s: TraceStep) => void): Promise<AskResponse> {
    if (MOCK) return api.ask(question)
    const res = await fetch(BASE + '/ask/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Org-Id': getOrg() },
      body: JSON.stringify({ question }),
    })
    if (!res.ok || !res.body) throw new ApiError(res.status, res.statusText)
    const reader = res.body.getReader()
    const dec = new TextDecoder()
    let buf = ''
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      buf += dec.decode(value, { stream: true })
      let i: number
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const chunk = buf.slice(0, i)
        buf = buf.slice(i + 2)
        const ev = /^event: (.+)$/m.exec(chunk)?.[1]
        const data = /^data: (.+)$/m.exec(chunk)?.[1]
        if (!ev || !data) continue
        const obj = JSON.parse(data)
        if (ev === 'step') onStep(obj as TraceStep)
        else if (ev === 'answer') return obj as AskResponse
        else if (ev === 'error') throw new ApiError(500, obj.error)
      }
    }
    throw new ApiError(500, 'stream ended without an answer')
  },
  async orgs(): Promise<OrgInfo[]> {
    if (MOCK) return [{ org_id: 'org_a', files: 2432 }, { org_id: 'org_b', files: 1739 }]
    const r = await call<(OrgInfo | string)[]>('/orgs')
    return r.map((o) => (typeof o === 'string' ? { org_id: o } : o))
  },
  async searchDocs(q: string, limit = 25): Promise<DocHit[]> {
    if (MOCK) return (await mocks()).mockSearch(q, getOrg())
    return call(`/docs/search?q=${encodeURIComponent(q)}&limit=${limit}`)
  },
  async doc(docId: string): Promise<DocDetail> {
    if (MOCK) return (await mocks()).mockDoc(docId, getOrg())
    return call(`/doc/${encodeURIComponent(docId)}`)
  },
  async schemas(): Promise<SchemasResponse> {
    if (MOCK) return (await mocks()).schemas as unknown as SchemasResponse
    return call('/schemas')
  },
  async results(): Promise<ResultsResponse> {
    if (MOCK) return (await mocks()).results
    return call('/results')
  },
  async health(): Promise<Health> {
    if (MOCK) return { ok: true, indexed_chunks: 17629, index_version: 'docs-v1 (mock)' }
    return call('/health')
  },
}
