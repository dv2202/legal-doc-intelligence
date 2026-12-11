import { Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type DocDetail, type DocField, type DocHit } from '../api.ts'
import { HighlightedText } from '../components/Highlight.tsx'
import { useOrg } from '../org.tsx'
import { findQuote, shortDoc, show } from '../util.ts'

const STATUS: Record<string, string> = { ok: 'ok', review: 'warn', absent: '', pending: 'accent', 'not extracted': '' }

export default function DocsPage() {
  const { org } = useOrg()
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<DocHit[]>([])
  const [sel, setSel] = useState<string | null>(null)
  const [doc, setDoc] = useState<DocDetail | null>(null)
  const [field, setField] = useState<DocField | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      api.searchDocs(q).then((h) => { setHits(h); setErr(null) }).catch((e) => setErr(String(e.message || e)))
    }, 250)
    return () => window.clearTimeout(timer.current)
  }, [q, org])

  useEffect(() => { setSel(null); setDoc(null) }, [org])

  useEffect(() => {
    if (!sel) return
    setDoc(null); setField(null)
    api.doc(sel).then(setDoc).catch((e) => setErr(String(e.message || e)))
  }, [sel])

  const pageOf = (f: DocField | null) => {
    if (!f?.quote || !doc) return f?.page ?? null
    return doc.pages.find((p) => findQuote(p.text, f.quote))?.n ?? f.page
  }
  const focusPage = pageOf(field)
  const filled = doc?.fields.filter((f) => f.status === 'ok').length ?? 0

  return (
    <>
      <div className="page-head">
        <h1>What the system knows about a file</h1>
        <p>Every stored value carries the quote and page it came from. Click a field to see its proof in the text. Only files of <b>{org}</b> are visible.</p>
      </div>
      {err && <div className="error-box" style={{ marginBottom: 14 }}>{err}</div>}
      <div className="doc-layout">
        <div className="card" style={{ overflow: 'hidden' }}>
          <div className="card-pad" style={{ paddingBottom: 10 }}>
            <div className="row" style={{ gap: 6 }}>
              <Search size={16} className="muted" />
              <input className="search-in" placeholder="Case number, title, file name or kind…" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
          </div>
          <div style={{ maxHeight: '72vh', overflow: 'auto' }}>
            {hits.map((h) => (
              <button key={h.doc_id} className={`hit ${h.doc_id === sel ? 'on' : ''}`} onClick={() => setSel(h.doc_id)}>
                <b title={h.title}>{h.title || shortDoc(h.doc_id)}</b>
                <span>{h.kind}{h.n_pages ? ` · ${h.n_pages} p.` : ''}</span>
              </button>
            ))}
            {!hits.length && <div className="empty small">No files match.</div>}
          </div>
        </div>
        <div className="card" style={{ overflow: 'hidden' }}>
          {!sel && <div className="empty">Select a file on the left.</div>}
          {sel && !doc && <div className="card-pad"><div className="skel" /><div className="skel" style={{ width: '70%' }} /></div>}
          {doc && (
            <>
              <div className="card-head" style={{ flexWrap: 'wrap' }}>
                <h2 className="mono" style={{ fontSize: 14 }}>{shortDoc(doc.doc_id)}</h2>
                <span className="pill">{doc.kind}</span>
                <span className="pill accent">{doc.family}</span>
                <span className="spacer" />
                <span className="muted small">extracted with {doc.schema_version ?? '—'}{doc.current_schema && doc.current_schema !== doc.schema_version ? ` · current ${doc.current_schema}` : ''} · {filled} fields ok</span>
              </div>
              <div className="doc-split">
                <div style={{ maxHeight: '70vh', overflow: 'auto' }}>
                  <table>
                    <thead><tr><th>Field</th><th>Value</th><th>Status</th><th className="num">Page</th></tr></thead>
                    <tbody>
                      {doc.fields.map((f) => (
                        <tr key={f.name} className={`${f.quote ? 'clickable' : ''} ${field?.name === f.name ? 'sel' : ''}`} onClick={() => f.quote && setField(f)}>
                          <td><span className="mono">{f.name}</span><div><span className="muted" style={{ fontSize: 11 }}>{f.layer}{f.source === 'publisher' ? ' · publisher' : ''}</span></div></td>
                          <td style={{ overflowWrap: 'anywhere' }}>{show(f.value)}</td>
                          <td><span className={`pill ${STATUS[f.status] ?? ''}`}>{f.status}</span></td>
                          <td className="num">{f.page ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="doc-text">
                  {field && <div className="quote small" style={{ margin: '14px 0 4px' }}><b className="mono">{field.name}</b>: “{field.quote}”</div>}
                  {doc.pages.map((p) => (
                    <div key={p.n}>
                      <div className="pagelabel">Page {p.n}</div>
                      <HighlightedText text={p.text} quote={p.n === focusPage ? field?.quote : null} />
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </>
  )
}
