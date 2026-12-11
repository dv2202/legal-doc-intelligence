import { useEffect, useState } from 'react'
import { api, type ResultsResponse } from '../api.ts'
import { pct, show, usd } from '../util.ts'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Any = any

const num = (v: unknown): number | null => (typeof v === 'number' && !Number.isNaN(v) ? v : null)
const fmt = (v: unknown) => {
  const n = num(v)
  if (n === null) return show(v)
  if (n > 0 && n <= 1 && !Number.isInteger(n)) return pct(n, 1)
  return Number.isInteger(n) ? n.toLocaleString() : n.toLocaleString(undefined, { maximumFractionDigits: 2 })
}

function Tile({ label, value, target, hint, good }: { label: string; value: string; target?: string; hint?: string; good?: boolean | null }) {
  return (
    <div className="card tile">
      <div className="l">{label}</div>
      <div className="v" style={{ color: good === false ? 'var(--warn)' : undefined }}>{value}</div>
      <div className="t">{target ? `target ${target}` : ''}{target && hint ? ' · ' : ''}{hint ?? ''}</div>
    </div>
  )
}

/** Scalars of an object as a two-column table (nested arrays/objects skipped). */
function KVTable({ obj }: { obj: Record<string, unknown> | null | undefined }) {
  if (!obj) return <div className="empty small">Not available.</div>
  const rows = Object.entries(obj).filter(([, v]) => v === null || typeof v !== 'object')
  return (
    <table><tbody>{rows.map(([k, v]) => <tr key={k}><td>{k.replace(/_/g, ' ')}</td><td className="num">{fmt(v)}</td></tr>)}</tbody></table>
  )
}

function Table({ rows, cols }: { rows: Any[] | undefined; cols?: string[] }) {
  if (!rows?.length) return <div className="empty small">Not available.</div>
  const keys = cols ?? Object.keys(rows[0])
  return (
    <table>
      <thead><tr>{keys.map((k) => <th key={k} className={typeof rows[0][k] === 'number' ? 'num' : ''}>{k.replace(/_/g, ' ')}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{keys.map((k) => <td key={k} className={typeof r[k] === 'number' ? 'num' : ''}>{fmt(r[k])}</td>)}</tr>)}</tbody>
    </table>
  )
}

export default function ResultsPage() {
  const [r, setR] = useState<ResultsResponse | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { api.results().then(setR).catch((e) => setErr(String(e.message || e))) }, [])
  if (err) return <div className="error-box">{err}</div>
  if (!r) return <div className="card card-pad"><div className="skel" /><div className="skel" style={{ width: '60%' }} /></div>

  const parse: Any = r.parse ?? {}
  const cls: Any = r.classify ?? {}
  const ex: Any = r.extraction ?? {}
  const trust: Any = r.trust ?? {}
  const ocr: Any = r.ocr ?? {}
  const idx: Any = r.index ?? {}
  const proj: Any = r.projection_100k ?? {}
  const prim = num(parse['Primary files'])
  const passed = num(parse['Parsed (pass)'])
  const passRate = prim && passed !== null ? passed / prim : null
  const f1 = num(cls['Macro F1'])
  const costs: Any[] = r.cost_by_stage ?? []
  const maxCost = Math.max(...costs.map((c) => c.usd || 0), 0.0001)

  return (
    <>
      <div className="page-head">
        <h1>Results and what 100,000 files would take</h1>
        <p>Measured on the 5,007-file sample. Tuning used the dev split only; scores are on the test split, against labels the system never saw.
          {r.report_run_at ? ` Eval report run ${r.report_run_at}.` : ''}</p>
      </div>

      <div className="tiles">
        <Tile label="Primary files parsed" value={pct(passRate, 1)} target="98%" hint={`${fmt(passed)} of ${fmt(prim)}`} good={passRate === null ? null : passRate >= 0.98} />
        <Tile label="Document type, macro F1" value={f1 === null ? '—' : f1.toFixed(3)} target="0.85" hint={`accuracy ${fmt(cls['Accuracy'])}`} good={f1 === null ? null : f1 >= 0.85} />
        <Tile label="Values backed by a quote found in the text" value={pct(ex.quotes_found?.rate ?? ex.quotes_found, 1)} hint={`${fmt(ex.quotes_found?.values ?? ex.values)} values`} />
        <Tile label="Two independent extractions agree" value={pct(trust.self_agreement?.rate ?? trust.self_agreement, 1)} hint="when both give a value" />
      </div>
      <div className="tiles">
        <Tile label="Extraction F1 vs path labels" value={pct(ex.in_schema_f1 ?? ex.overall_f1, 1)} target="85%" hint={ex.in_schema_f1 != null ? `IDs and dates in the file's schema · ${pct(ex.overall_f1, 1)} incl. publisher-only fields` : 'IDs and dates'} good={num(ex.in_schema_f1 ?? ex.overall_f1) === null ? null : (ex.in_schema_f1 ?? ex.overall_f1) >= 0.85} />
        <Tile label="Values that follow from their quote" value={pct(trust.value_in_quote?.rate ?? trust.value_in_quote, 1)} />
        <Tile label="Pages waiting for OCR" value={fmt(ocr.pages)} hint={`${fmt(ocr.files)} files · about ${usd(ocr.est_usd)}`} />
        <Tile label="Files indexed" value={`${fmt(idx.files_indexed)} / ${fmt(idx.primaries)}`} hint={idx.files_indexed >= idx.primaries ? 'all primary files' : 'indexing in progress'} />
      </div>

      <h2 className="section-title">Question answering</h2>
      {r.rag ? (
        <>
          <div className="card"><Table rows={Array.isArray(r.rag) ? r.rag : r.rag.by_route ?? [r.rag]} /></div>
          {Array.isArray(r.rag_notes) && r.rag_notes.length > 0 && (
            <div className="note">{r.rag_notes.map((n: string, i: number) => <div key={i}>{n.replace(/\*\*/g, '')}</div>)}</div>
          )}
        </>
      ) : (
        <div className="note">The full RAG eval (right route, Recall@10, answer right, org leaks, bad citations, latency and cost per route) has not been run yet (pipeline/answer_eval.py, then eval/run_eval.py).</div>
      )}

      <div className="grid-2">
        <div>
          <h2 className="section-title">Parsing</h2>
          <div className="card"><KVTable obj={parse} /></div>
          <h2 className="section-title">Edge cases</h2>
          <div className="card"><Table rows={parse.edge_cases} /></div>
        </div>
        <div>
          <h2 className="section-title">Extraction vs labels the model never saw</h2>
          <div className="card"><Table rows={ex.per_field} cols={['field', 'precision', 'recall', 'f1', 'files']} /></div>
          <h2 className="section-title">Classification: weakest types</h2>
          <div className="card"><Table rows={(cls.weakest ?? []).slice(0, 8)} /></div>
        </div>
      </div>

      <h2 className="section-title">Spend so far, by stage {num(r.cost_total_usd) !== null ? `· total ${usd(r.cost_total_usd)}` : ''}</h2>
      <div className="card card-pad">
        {costs.slice(0, 16).map((c) => (
          <div className="hbar" key={c.stage}>
            <span className="mono">{c.stage}</span>
            <span className="track"><i style={{ width: `${((c.usd || 0) / maxCost) * 100}%` }} /></span>
            <span style={{ textAlign: 'right' }}>{usd(c.usd)}</span>
          </div>
        ))}
      </div>

      <h2 className="section-title">100,000 files</h2>
      <div className="grid-2">
        <div className="card"><Table rows={proj.by_source} /></div>
        <div className="stack">
          <div className="card"><Table rows={proj.wall_time} /></div>
          <div className="card card-pad small">
            {[...(proj.storage ?? []), ...(proj.measured ?? [])].map((s: Any, i: number) => <div key={i}>{typeof s === 'string' ? s : show(s)}</div>)}
          </div>
        </div>
      </div>
    </>
  )
}
