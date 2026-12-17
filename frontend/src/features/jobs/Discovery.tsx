import { Telescope } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useRunDiscovery } from '@/api/hooks'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Banner, EmptyState, FormError } from '@/components/ui/Feedback'
import { useToast } from '@/hooks/useToast'

export function Discovery() {
  const run = useRunDiscovery()
  const toast = useToast()
  const results = run.data

  return (
    <div className="stack">
      <p className="muted">
        Reads the career boards and feeds you set up in <Link to="/settings?tab=discovery">Settings</Link>. LinkedIn, Naukri and Indeed are never scraped.
        Pressing the button ignores the minimum wait between reads.
      </p>
      <div className="row">
        <Button
          variant="primary"
          icon={Telescope}
          loading={run.isPending}
          onClick={() => run.mutate(undefined, { onSuccess: (r) => toast.success(`Discovery finished`, `${r.reduce((n, x) => n + x.new, 0)} new job(s)`) })}
        >
          Run discovery now
        </Button>
        {run.isPending ? <span className="muted">Reading your sources. This can take a minute.</span> : null}
      </div>
      <FormError error={run.error} />
      {results && results.length === 0 && (
        <EmptyState icon={Telescope} title="No sources are set up yet" action={<Link className="btn btn-primary" to="/settings?tab=discovery">Add career boards</Link>}>
          Add Greenhouse or Lever boards of companies that hire in India.
        </EmptyState>
      )}
      {results && results.length > 0 && (
        <div className="stack-sm">
          {results.map((r) =>
            r.error ? (
              <Banner key={r.source} kind="error"><strong>{r.source}</strong>: {r.error}</Banner>
            ) : (
              <Card key={r.source}>
                <div className="row-between">
                  <strong>{r.source}</strong>
                  <span className="muted">{r.fetched} read · {r.new} new · {r.duplicates} possible duplicates · {r.updated} updated · {r.filtered_out} filtered out{r.invalid ? ` · ${r.invalid} invalid` : ''}{r.expired ? ` · ${r.expired} closed` : ''}</span>
                </div>
              </Card>
            ),
          )}
        </div>
      )}
    </div>
  )
}
