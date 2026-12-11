import { useEffect, useMemo, useState } from 'react'
import { api, type Decision, type FieldSpec, type SchemasResponse, type TypeSchema } from '../api.ts'
import { pct, shortDoc, usd } from '../util.ts'

function Bar({ label, v, min }: { label: string; v: number | null | undefined; min?: number }) {
  const w = v === null || v === undefined ? 0 : Math.max(0, Math.min(1, v)) * 100
  const lo = min !== undefined && v !== null && v !== undefined && v < min
  return (
    <>
      <span>{label}</span>
      <span className="bar"><i className={lo ? 'lo' : ''} style={{ width: `${w}%` }} /></span>
      <span style={{ textAlign: 'right' }}>{pct(v)}</span>
    </>
  )
}

function FieldTags({ fields }: { fields: FieldSpec[] }) {
  return (
    <div className="fields-grid">
      {fields.map((f) => (
        <span key={f.name} className={`field-tag ${f.required ? 'req' : ''}`}
          title={`${f.type}${f.required ? ' · required' : ''}${f.applies_to && !f.applies_to.includes('*') ? ` · only: ${f.applies_to.join(', ')}` : ''}\n${f.description ?? ''}`}>
          {f.name}{f.applies_to && !f.applies_to.includes('*') ? '*' : ''}
        </span>
      ))}
    </div>
  )
}

function DecisionRow({ d }: { d: Decision }) {
  const ok = d.decision === 'accepted'
  const cls = !ok ? 'rej' : d.change === 'add' ? 'add' : 'drop'
  return (
    <div className="decision">
      <div>
        <span className={`chip ${cls}`}>{d.change === 'add' ? '+' : '−'} {d.field}</span>
        <div style={{ marginTop: 6 }}><span className={`pill ${ok ? 'ok' : 'bad'}`}>{ok ? 'accepted by code' : 'rejected by code'}</span></div>
        {d.why && <div className="why">{d.why}</div>}
      </div>
      <div>
        {d.reason && <div className="small" style={{ color: 'var(--ink-2)' }}>{d.reason}</div>}
        {d.proof?.quote && (
          <div className="quote small" style={{ marginTop: 8 }}>
            “{d.proof.quote}”
            {d.proof.doc_id && <div className="muted mono" style={{ fontSize: 11.5, marginTop: 2 }}>{shortDoc(d.proof.doc_id)}</div>}
          </div>
        )}
        {d.proposal?.description && <div className="muted small" style={{ marginTop: 6 }}>{d.proposal.type}: {d.proposal.description}</div>}
      </div>
      <div className="bars">
        <Bar label="fill" v={d.fill} min={d.change === 'add' ? 0.5 : undefined} />
        <Bar label="quote ok" v={d.quote_ok} min={d.change === 'add' ? 0.9 : undefined} />
        <Bar label="agreement" v={d.agreement} min={d.change === 'add' ? 0.8 : undefined} />
      </div>
    </div>
  )
}

const beforeList = (t: TypeSchema): Decision[] | null =>
  !t.before_fix ? null : Array.isArray(t.before_fix) ? t.before_fix : t.before_fix.decisions

function TypeCard({ t }: { t: TypeSchema }) {
  const [compare, setCompare] = useState(false)
  const before = beforeList(t)
  const acc = t.decisions.filter((d) => d.decision === 'accepted')
  const rej = t.decisions.filter((d) => d.decision !== 'accepted')
  return (
    <div className="card type-card">
      <div className="card-head" style={{ flexWrap: 'wrap' }}>
        <h3>{t.kind}</h3>
        {t.status === 'agent' ? <span className="pill accent">type agent</span> : <span className="pill">inherits template</span>}
        {t.pending_rerun && <span className="pill warn" title={t.note ?? ''}>re-run pending</span>}
        <span className="spacer" />
        <span className="muted small">
          {t.dev_files ?? '—'} dev files{t.status === 'agent' ? ` · ${t.n_tests ?? 0} tests · ${usd(t.cost_usd)}` : ''}{t.version ? ` · v${t.version}` : ''}
        </span>
      </div>
      {t.status !== 'agent' ? (
        <div className="card-pad small muted">{t.note ?? 'Too few dev files for reliable statistics: uses the family template unchanged.'}</div>
      ) : (
        <>
          <div className="card-pad row wrap" style={{ gap: 8 }}>
            {acc.length === 0 && rej.length === 0 && <span className="muted small">No changes: the template already fits this kind.</span>}
            {acc.map((d) => <span key={d.field + d.change} className={`chip ${d.change === 'add' ? 'add' : 'drop'}`}>{d.change === 'add' ? '+' : '−'} {d.field}</span>)}
            {rej.map((d) => <span key={d.field + d.change} className="chip rej" title={d.why ?? ''}>✕ {d.change} {d.field}</span>)}
            <span className="spacer" />
            {before && <label className="toggle"><input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} /> before the list-field fix</label>}
          </div>
          {t.pending_rerun && t.note && <div className="note" style={{ margin: '0 20px 12px' }}>{t.note}</div>}
          {compare && before ? (
            <div className="compare">
              <div><h4>Before the fix</h4>{before.map((d, i) => <DecisionRow key={i} d={d} />)}</div>
              <div><h4>After the fix</h4>{t.decisions.length ? t.decisions.map((d, i) => <DecisionRow key={i} d={d} />) : <div className="card-pad muted small">No changes proposed.</div>}</div>
            </div>
          ) : (
            t.decisions.map((d, i) => <DecisionRow key={i} d={d} />)
          )}
        </>
      )}
    </div>
  )
}

export default function SchemasPage() {
  const [data, setData] = useState<SchemasResponse | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [fam, setFam] = useState<string>('judgment')
  useEffect(() => { api.schemas().then(setData).catch((e) => setErr(String(e.message || e))) }, [])

  const types = useMemo(() => (data?.types ?? [])
    .filter((t) => t.family === fam)
    .sort((a, b) => (a.status === b.status ? (b.dev_files ?? 0) - (a.dev_files ?? 0) : a.status === 'agent' ? -1 : 1)), [data, fam])
  const family = data?.families.find((f) => f.name === fam)

  return (
    <>
      <div className="page-head">
        <h1>Which fields matter, and who decided</h1>
        <p>People wrote one template per family. For each document type with enough files, the type agent read samples and proposed only changes,
          each with a proof quote. Code then extracted the fields from unseen files twice and accepted a change only if the numbers met the rules.</p>
      </div>
      {err && <div className="error-box">{err}</div>}
      {data && (
        <>
          <div className="tiles" style={{ gridTemplateColumns: 'repeat(4, 1fr)' }}>
            <div className="card tile"><div className="l">Types decided by the agent</div><div className="v">{data.totals.agent_types ?? data.types.filter((t) => t.status === 'agent').length}</div><div className="t">≥ 20 dev files each</div></div>
            <div className="card tile"><div className="l">Types inheriting a template</div><div className="v">{data.totals.inherited_types ?? data.types.filter((t) => t.status !== 'agent').length}</div><div className="t">too few files for statistics</div></div>
            <div className="card tile"><div className="l">Proposals accepted / rejected</div><div className="v">{data.totals.accepted} / {data.totals.rejected}</div><div className="t">rejections are code overruling the agent</div></div>
            <div className="card tile"><div className="l">Agent cost</div><div className="v">{usd(data.totals.cost_usd)}</div><div className="t">once per type, never per file</div></div>
          </div>
          <div className="card card-pad small" style={{ marginBottom: 22 }}>
            <b>Rules.</b> Add a field: proof quote found in the cited file, filled on ≥ 50% of unseen files, quote and format checks pass on ≥ 90%,
            and two independent runs agree on ≥ 80%. Drop a field: not required in the template and filled on &lt; 20%.
            Agreement shows consistency, not correctness; correctness is checked against path labels and a human audit.
          </div>
          <div className="two-col">
            <div className="card fam-list" style={{ overflow: 'hidden' }}>
              <div className="card-head"><h2>Families</h2></div>
              {data.families.map((f) => (
                <button key={f.name} className={f.name === fam ? 'on' : ''} onClick={() => setFam(f.name)}>
                  <b>{f.name.replace('_', ' ')}</b>
                  <span className="muted small">{f.fields.length} fields · {data.types.filter((t) => t.family === f.name).length} types</span>
                </button>
              ))}
              <div className="card-pad">
                <div className="muted small" style={{ marginBottom: 6 }}>Core (every file)</div>
                <FieldTags fields={data.core} />
              </div>
            </div>
            <div>
              {family && (
                <div className="card card-pad" style={{ marginBottom: 14 }}>
                  <div className="row"><h2 style={{ textTransform: 'capitalize' }}>{family.name.replace('_', ' ')} template</h2><span className="pill">written by people</span></div>
                  <p className="muted small" style={{ margin: '4px 0 10px' }}>{family.description}</p>
                  <FieldTags fields={family.fields} />
                  {family.publisher_fields?.length > 0 && (
                    <div style={{ marginTop: 12 }}>
                      <div className="muted small" style={{ marginBottom: 4 }}>From the publisher's record, not the model:</div>
                      {family.publisher_fields.map((p) => <div key={p.name} className="small"><span className="field-tag">{p.name}</span> {p.source}: <span className="muted">{p.why}</span></div>)}
                    </div>
                  )}
                  <div className="muted" style={{ fontSize: 12, marginTop: 8 }}>Blue = required · * = only for some kinds</div>
                </div>
              )}
              {types.map((t) => <TypeCard key={t.kind} t={t} />)}
            </div>
          </div>
        </>
      )}
      {!data && !err && <div className="card card-pad"><div className="skel" /><div className="skel" style={{ width: '70%' }} /></div>}
    </>
  )
}
