import { useEffect, useRef } from 'react'
import { findQuote } from '../util.ts'

/** Page text with one quote highlighted (scrolled into view when present). */
export function HighlightedText({ text, quote, scroll = true }: { text: string; quote?: string | null; scroll?: boolean }) {
  const ref = useRef<HTMLElement | null>(null)
  const span = findQuote(text, quote)
  useEffect(() => {
    if (scroll && ref.current) ref.current.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [quote, scroll])
  if (!span) return <div className="pagetext">{text}</div>
  const [a, b] = span
  return (
    <div className="pagetext">
      {text.slice(0, a)}
      <mark ref={ref}>{text.slice(a, b)}</mark>
      {text.slice(b)}
    </div>
  )
}
