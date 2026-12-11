import { useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { api, MOCK, type Health } from './api.ts'
import { ORGS, useOrg } from './org.tsx'
import AskPage from './pages/Ask.tsx'
import DocsPage from './pages/Docs.tsx'
import ResultsPage from './pages/Results.tsx'
import SchemasPage from './pages/Schemas.tsx'

function HealthDot() {
  const [h, setH] = useState<Health | null>(null)
  useEffect(() => {
    const load = () => api.health().then(setH).catch(() => setH({ ok: false }))
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])
  if (!h) return <span className="health"><span className="dot" />checking…</span>
  return (
    <span className="health" title={h.index_version ?? ''}>
      <span className={`dot ${h.ok ? 'ok' : 'bad'}`} />
      {h.ok ? `${(h.indexed_chunks ?? 0).toLocaleString()} chunks indexed` : 'backend unreachable'}
    </span>
  )
}

export default function App() {
  const { org, setOrg } = useOrg()
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand"><b>Conqr</b><span>legal document intelligence</span></div>
          <nav className="nav">
            <NavLink to="/" end>Ask</NavLink>
            <NavLink to="/schemas">Schema decisions</NavLink>
            <NavLink to="/docs">Documents</NavLink>
            <NavLink to="/results">Results &amp; scale</NavLink>
          </nav>
          <span className="spacer" />
          {MOCK && <span className="mock-tag">MOCK DATA</span>}
          <HealthDot />
          <div className="org-switch" title="In production the org comes from SSO; switched here to show isolation">
            {ORGS.map((o) => <button key={o} className={o === org ? 'on' : ''} onClick={() => setOrg(o)}>{o}</button>)}
          </div>
        </div>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<AskPage />} />
          <Route path="/schemas" element={<SchemasPage />} />
          <Route path="/docs" element={<DocsPage />} />
          <Route path="/results" element={<ResultsPage />} />
          <Route path="*" element={<AskPage />} />
        </Routes>
      </main>
    </>
  )
}
