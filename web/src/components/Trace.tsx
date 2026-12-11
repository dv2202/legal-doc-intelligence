import type { AskResponse, TraceStep } from '../api.ts'
import { ms, shortDoc, show, usd } from '../util.ts'

type D = Record<string, unknown>

const TITLES: Record<string, string> = {
  cache: 'Answer cache',
  router: 'Router understood the question',
  filter: 'Metadata filter in Postgres (your org only)',
  gate1: 'Gate 1 · one file or many?',
  gate2: 'Gate 2 · how to answer',
  retrieval: 'Hybrid search · BM25 + vectors → RRF → rerank',
  answer: 'Answer agent',
  citation_check: 'Citation check (plain code)',
  total: 'Total',
}

const GATE: Record<string, string> = {
  one_file: 'One file', many: 'Many files', ask_user: 'Ask the user which file', no_match_search: 'No file named matched: search once',
  stored_field: 'Stored field: SQL value + proof quote, no model call', read_file: 'Read the whole file',
  search_in_file: 'Search inside the one (large) file', find: 'Find: hybrid search', check_all: 'Check every file (sub-call per file)',
  list_metadata: 'List from stored fields',
}

function KV({ obj }: { obj: D }) {
  const entries = Object.entries(obj).filter(([, v]) => v !== null && v !== undefined && v !== '' &&
    !(typeof v === 'object' && !Array.isArray(v) && Object.keys(v as D).length === 0))
  if (!entries.length) return null
  return (
    <dl className="kv">
      {entries.map(([k, v]) => (
        <div key={k} style={{ display: 'contents' }}>
          <dt>{k.replace(/_/g, ' ')}</dt>
          <dd>{typeof v === 'object' && !Array.isArray(v) ? Object.entries(v as D).map(([a, b]) => `${a}: ${show(b)}`).join(' · ') : show(v)}</dd>
        </div>
      ))}
    </dl>
  )
}

function body(step: TraceStep) {
  const d = (step.detail ?? {}) as D
  switch (step.step) {
    case 'cache':
      return d.hit ? <span>Hit: answered from cache, no model call.</span> : <span>Miss: run the pipeline.</span>
    case 'router':
      return <KV obj={{ scope: d.scope, intent: d.intent, field: d.field, entities: d.entities, 'rewritten query': d.search_query, keywords: d.keywords, note: d.note }} />
    case 'filter': {
      const how = (d.how ?? {}) as D
      const n = d.candidates
      return (
        <div>
          {Object.keys(how).length ? (
            <div className="row wrap" style={{ gap: 6, marginTop: 2 }}>
              {Object.entries(how).map(([k, v]) => <span key={k} className="pill">{k}: {show(v)}</span>)}
            </div>
          ) : <span>No entity filters; the org filter is always applied.</span>}
          <div style={{ marginTop: 4 }}>{n === null || n === undefined ? 'Whole org searched.' : `${n} matching file${n === 1 ? '' : 's'}.`}
            {typeof d.note === 'string' && <span className="muted"> {d.note}</span>}</div>
        </div>
      )
    }
    case 'gate1':
    case 'gate2':
      return <span><b>{GATE[String(d.decision)] ?? show(d.decision)}</b>{d.reason ? <span className="muted"> · {show(d.reason)}</span> : null}</span>
    case 'retrieval': {
      const hits = (d.hits as D[] | undefined) ?? []
      const rr = (d.reranked as D[] | undefined) ?? []
      return (
        <div>
          {hits.length > 0 && (
            <table style={{ marginTop: 6, fontSize: 12.5 }}>
              <thead><tr><th>File</th><th className="num">Page</th><th className="num">BM25</th><th className="num">Vector</th><th className="num">RRF</th></tr></thead>
              <tbody>{hits.slice(0, 6).map((h, i) => (
                <tr key={i}><td className="mono">{shortDoc(String(h.doc_id))}</td><td className="num">{show(h.page)}</td>
                  <td className="num">{show(h.bm25_rank)}</td><td className="num">{show(h.vector_rank)}</td>
                  <td className="num">{typeof h.rrf === 'number' ? h.rrf.toFixed(4) : '—'}</td></tr>))}</tbody>
            </table>
          )}
          {rr.length > 0 && <div style={{ marginTop: 6 }}>Reranked → kept {rr.length} best passages.</div>}
          {typeof d.note === 'string' && <div className="muted">{d.note}</div>}
        </div>
      )
    }
    case 'answer':
      return <span>Wrote {show(d.claims)} claim(s) from the given passages only.</span>
    case 'citation_check': {
      const dropped = (d.dropped as D[] | undefined) ?? []
      return (
        <div>
          <span className="pill ok">kept {show(d.kept)}</span>{' '}
          {dropped.length > 0 && <span className="pill bad">dropped {dropped.length}</span>}
          {dropped.map((x, i) => <div key={i} className="muted small">{shortDoc(String(x.doc_id))}: {show(x.reason)}</div>)}
        </div>
      )
    }
    case 'total':
      return <span>{show(d.model_calls)} model call(s) · {usd(d.cost_usd as number)} · {ms(d.latency_ms as number)}</span>
    default:
      return <KV obj={d} />
  }
}

export function Trace({ res }: { res: AskResponse }) {
  const steps = res.trace ?? []
  if (!steps.length) {
    return (
      <div className="trace">
        <p className="muted small">No step trace returned. Plan and filter:</p>
        <pre className="mono">{JSON.stringify({ plan: res.plan, filter: res.filter }, null, 1)}</pre>
      </div>
    )
  }
  return (
    <div className="trace">
      {steps.map((s, i) => {
        const total = s.step === 'total' ? ((s.detail as D | null)?.latency_ms as number | undefined) : undefined
        return (
        <div className="step" key={i}>
          <div className="step-title">{TITLES[s.step] ?? s.step}
            <span className="ms" title="time this step took (Total: the whole answer)">
              {total !== undefined ? ms(total) : s.ms !== undefined && s.ms !== null ? ms(s.ms) : ''}
            </span>
          </div>
          <div className="step-body">{body(s)}</div>
          {s.detail && Object.keys(s.detail).length > 0 && (
            <details><summary>details</summary><pre>{JSON.stringify(s.detail, null, 1)}</pre></details>
          )}
        </div>
        )
      })}
    </div>
  )
}

export function TraceSkeleton() {
  return (
    <div className="trace">
      {['Answer cache', 'Router', 'Metadata filter', 'Gates', 'Retrieval', 'Answer + citation check'].map((t) => (
        <div className="step skip" key={t}><div className="step-title muted">{t}</div><div className="skel" style={{ width: '70%' }} /></div>
      ))}
    </div>
  )
}
