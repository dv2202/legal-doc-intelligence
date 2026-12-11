import { X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type Citation, type DocDetail } from '../api.ts'
import { findQuote, shortDoc } from '../util.ts'
import { HighlightedText } from './Highlight.tsx'

/** Side panel: the cited file's pages, with the quote highlighted on the page where it is found. */
export function CitationDrawer({ cite, onClose }: { cite: Citation; onClose: () => void }) {
  const [doc, setDoc] = useState<DocDetail | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setDoc(null); setErr(null)
    api.doc(cite.doc_id).then((d) => live && setDoc(d)).catch((e) => live && setErr(String(e.message || e)))
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => { live = false; window.removeEventListener('keydown', onKey) }
  }, [cite, onClose])

  // Show the page the quote is really on (the check verified it), falling back to the cited page.
  const pages = doc?.pages ?? []
  const hitPage = pages.find((p) => findQuote(p.text, cite.quote))?.n ?? cite.page ?? pages[0]?.n
  const found = pages.some((p) => findQuote(p.text, cite.quote))
  const near = pages.filter((p) => hitPage !== undefined && Math.abs(p.n - hitPage) <= 1)

  return (
    <>
      <div className="drawer-bg" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-label="Cited source">
        <div className="drawer-head">
          <div className="row">
            <h2 className="mono" style={{ fontSize: 14 }}>{shortDoc(cite.doc_id)}</h2>
            <span className="pill">page {hitPage ?? '—'}</span>
            {doc && <span className={`pill ${found ? 'ok' : 'warn'}`}>{found ? 'quote found in file' : 'quote not located on these pages'}</span>}
            <span className="spacer" />
            <button className="btn ghost" onClick={onClose} aria-label="Close"><X size={16} /></button>
          </div>
          <div className="muted small" style={{ marginTop: 6 }}>{doc ? `${doc.kind} · ${doc.org_id}` : cite.doc_id}</div>
          <div className="quote" style={{ marginTop: 10 }}>“{cite.quote}”</div>
        </div>
        <div className="drawer-body">
          {err && <div className="error-box">{err}</div>}
          {!doc && !err && <><div className="skel" /><div className="skel" style={{ width: '80%' }} /><div className="skel" style={{ width: '60%' }} /></>}
          {near.map((p) => (
            <div key={p.n}>
              <div className="pagelabel">Page {p.n}</div>
              <HighlightedText text={p.text} quote={p.n === hitPage ? cite.quote : null} />
            </div>
          ))}
        </div>
      </aside>
    </>
  )
}
