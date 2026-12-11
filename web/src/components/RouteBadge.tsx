const LABELS: Record<string, [string, string]> = {
  metadata_fact: ['Stored field', 'ok'],
  one_file: ['Read one file', 'accent'],
  search: ['Search across files', 'accent'],
  list_all: ['Every file in a set', 'accent'],
  ask_user: ['Asked you', 'warn'],
}

export function RouteBadge({ route, notFound }: { route: string; notFound?: boolean }) {
  const [label, tone] = LABELS[route] ?? [route, '']
  return (
    <span className="row" style={{ gap: 6 }}>
      <span className={`pill ${tone}`}>{label}</span>
      {notFound && <span className="pill bad">Not found</span>}
    </span>
  )
}
