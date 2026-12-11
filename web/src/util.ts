// Small shared helpers.

export const pct = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined || Number.isNaN(v) ? '—' : `${(v * 100).toFixed(digits)}%`

export const usd = (v: number | null | undefined) =>
  v === null || v === undefined ? '—' : v < 0.01 && v > 0 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`

/** Step durations in one unit (seconds) so a column of them reads at a glance. */
export const secs = (v: number | null | undefined) =>
  v === null || v === undefined ? '—' : v < 10 ? '<0.01 s' : `${(v / 1000).toFixed(v < 1000 ? 2 : 1)} s`

export const ms = (v: number | null | undefined) =>
  v === null || v === undefined ? '—' : v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(1)} s`

export const shortDoc = (docId: string) => {
  const parts = docId.split('/')
  const file = parts[parts.length - 1]
  const generic = /^(package\.htm|judgment-html__page\.html|revised__data\.xml|original__data\.xml|data\.xml)$/.test(file)
  return generic ? parts.slice(-3).join('/') : file
}

export const show = (v: unknown): string => {
  if (v === null || v === undefined || v === '') return '—'
  if (Array.isArray(v)) return v.map(show).join('; ')
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

/** Find a quote inside text, tolerant of case and whitespace. Returns [start, end) in the original text. */
export function findQuote(text: string, quote: string | null | undefined): [number, number] | null {
  if (!quote) return null
  const map: number[] = []
  let norm = ''
  let prevSpace = false
  for (let i = 0; i < text.length; i++) {
    const c = text[i]
    if (/\s/.test(c)) {
      if (!prevSpace && norm.length) { norm += ' '; map.push(i) }
      prevSpace = true
    } else {
      norm += c.toLowerCase(); map.push(i); prevSpace = false
    }
  }
  const q = quote.replace(/\s+/g, ' ').trim().toLowerCase()
  // Try the whole quote, then its start, then its end (quotes from models are sometimes trimmed or joined).
  const tries: [string, 'all' | 'head' | 'tail'][] = [[q, 'all'], [q.slice(0, 60), 'head'], [q.slice(-40), 'tail']]
  for (const [t, part] of tries) {
    if (t.length < 8) continue
    const at = norm.indexOf(t)
    if (at < 0) continue
    const rest = q.length - t.length
    const nStart = part === 'tail' ? Math.max(0, at - rest) : at
    const nEnd = Math.min(norm.length - 1, part === 'head' ? at + q.length - 1 : at + t.length - 1)
    return [map[nStart], map[nEnd] + 1]
  }
  return null
}
