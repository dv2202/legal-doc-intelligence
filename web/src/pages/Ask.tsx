import { ArrowUp, FileText } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type AskResponse, type Citation, type TraceStep } from '../api.ts'
import { CitationDrawer } from '../components/CitationDrawer.tsx'
import { RouteBadge } from '../components/RouteBadge.tsx'
import { Trace, TraceSkeleton } from '../components/Trace.tsx'
import { DEMO_QUESTIONS } from '../demoQuestions.ts'
import { useOrg } from '../org.tsx'
import { ms, shortDoc, usd } from '../util.ts'

function friendly(e: unknown): string {
  const m = String((e as Error)?.message ?? e)
  if (/spend|quota|429|RESOURCE_EXHAUSTED/i.test(m)) {
    return 'The model service is unavailable. Cached answers and stored-field answers still work.'
  }
  if (/Failed to fetch|NetworkError|ECONNREFUSED/i.test(m)) return 'The backend is not reachable. Start it with: uv run uvicorn api.app:app --port 8000'
  return m
}

export default function AskPage() {
  const { org, setOrg } = useOrg()
  const [q, setQ] = useState('')
  const [asked, setAsked] = useState<{ q: string; org: string } | null>(null)
  const [res, setRes] = useState<AskResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [live, setLive] = useState<TraceStep[]>([])
  const [err, setErr] = useState<string | null>(null)
  const [cite, setCite] = useState<Citation | null>(null)
  const closeCite = useCallback(() => setCite(null), [])
  const [params] = useSearchParams()
  const autoRan = useRef(false)

  const run = async (question: string, asOrg?: string) => {
    if (!question.trim() || busy) return
    if (asOrg && asOrg !== org) setOrg(asOrg)
    setQ(question); setBusy(true); setErr(null); setRes(null); setLive([])
    setAsked({ q: question, org: asOrg ?? org })
    try {
      const r = await api.askStream(question, (st) => setLive((xs) => [...xs, st]))
      setRes(r)
      if (r.error) setErr(friendly(r.error))
    } catch (e) {
      setErr(friendly(e))
    } finally {
      setBusy(false)
    }
  }

  // Deep link: /#/?q=...&org=org_b asks straight away (handy for demos and bookmarks).
  useEffect(() => {
    const dq = params.get('q')
    if (dq && !autoRan.current) {
      autoRan.current = true
      run(dq, params.get('org') ?? undefined)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params])

  const total = res?.trace?.find((s) => s.step === 'total')?.detail as Record<string, number> | undefined
  const calls = total?.model_calls

  return (
    <>
      <div className="page-head">
        <h1>Ask the documents</h1>
        <p>Every answer cites a file, page and quote, and the quote is checked in code against a file in your organisation. The panel on the right shows how the question was routed.</p>
      </div>

      <div className="card ask-box">
        <textarea
          value={q}
          placeholder="Ask about judgments, statutes, notices, contracts or filings…"
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); run(q) } }}
        />
        <button className="btn" onClick={() => run(q)} disabled={busy || !q.trim()} aria-label="Ask"><ArrowUp size={18} /></button>
      </div>
      <div className="demo-chips">
        {DEMO_QUESTIONS.map((d) => (
          <button key={d.label + d.org} className="chip" title={d.expect} onClick={() => run(d.question, d.org)}>
            {d.label}{d.org && d.org !== 'org_a' ? <small>as {d.org}</small> : null}
          </button>
        ))}
      </div>

      {!asked && <div className="card empty">Pick a sample question above or type your own. You are asking as <b>{org}</b>.</div>}

      {asked && (
        <div className="ask-layout">
          <div className="stack">
            <div className="card">
              <div className="answer">
                <div className="row">
                  {res ? <RouteBadge route={res.route} notFound={res.not_found} /> : <span className="pill">working…</span>}
                  {res?.cache_hit && <span className="pill dark">cache hit</span>}
                  <span className="spacer" />
                  <span className="muted small">asked as <b>{asked.org}</b></span>
                </div>
                <div className="muted small" style={{ marginTop: 10 }}>{asked.q}</div>
                {busy && <><div className="skel" style={{ marginTop: 18 }} /><div className="skel" style={{ width: '85%' }} /><div className="skel" style={{ width: '60%' }} /></>}
                {err && <div className="error-box" style={{ marginTop: 14 }}>{err}</div>}
                {res && <div className="answer-text">{res.answer}</div>}
                {res && res.citations.length > 0 && (
                  <>
                    <div className="muted small" style={{ marginBottom: 8 }}>Sources ({res.citations.length}) · click to see the quote on the page</div>
                    <div className="cites">
                      {res.citations.map((c, i) => (
                        <button key={i} className="chip cite" onClick={() => setCite(c)}>
                          <span><FileText size={14} style={{ verticalAlign: -2 }} /> <b className="mono">{shortDoc(c.doc_id)}</b> · p.{c.page ?? '—'}
                            <span className="q">“{c.quote}”</span></span>
                        </button>
                      ))}
                    </div>
                  </>
                )}
              </div>
              {res && (
                <div className="totals">
                  <div><b>{ms(res.latency_ms)}</b><span>latency</span></div>
                  <div><b>{usd(res.cost_usd)}</b><span>cost</span></div>
                  <div><b>{calls ?? '—'}</b><span>model calls</span></div>
                  <div><b>{res.retrieved?.length ?? 0}</b><span>files considered</span></div>
                </div>
              )}
            </div>
          </div>
          <div className="card">
            <div className="card-head"><h2>How this was answered</h2></div>
            {busy
              ? (live.length
                  ? <><Trace res={{ trace: live } as AskResponse} /><div className="step skip"><div className="step-title muted">Working…</div><div className="skel" style={{ width: '50%' }} /></div></>
                  : <TraceSkeleton />)
              : res ? <Trace res={res} /> : <div className="empty small">No trace.</div>}
          </div>
        </div>
      )}
      {cite && <CitationDrawer cite={cite} onClose={closeCite} />}
    </>
  )
}
