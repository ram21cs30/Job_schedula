import { CheckCheck, Copy, Split } from 'lucide-react'
import { useDuplicates, useResolveDuplicate } from '@/api/hooks'
import type { Job } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { EmptyState, ErrorState, LoadingBlock } from '@/components/ui/Feedback'
import { useToast } from '@/hooks/useToast'

function Mini({ job, label }: { job: Job | null; label: string }) {
  if (!job) return <div><span className="muted">{label}</span><p>(deleted)</p></div>
  return (
    <div>
      <span className="muted" style={{ fontSize: '0.85rem' }}>{label} #{job.id}</span>
      <p className="cell-title">{job.title}</p>
      <p className="muted">{job.company} · {job.location ?? 'no location'} · {job.source}</p>
    </div>
  )
}

export function Duplicates() {
  const { data, isPending, error, refetch } = useDuplicates()
  const resolve = useResolveDuplicate()
  const toast = useToast()

  if (isPending) return <LoadingBlock />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />
  if (!data.length) return <EmptyState icon={CheckCheck} title="No possible duplicates">Nothing is waiting for your decision.</EmptyState>

  return (
    <div className="stack">
      <p className="muted">A possible duplicate has the same apply link, or the same company, title and location as an earlier job. Nothing is ever deleted.</p>
      {data.map(({ job, original }) => (
        <Card key={job.id}>
          <div className="grid grid-2">
            <Mini job={job} label="Possible duplicate" />
            <Mini job={original} label="Looks like" />
          </div>
          <div className="row" style={{ marginTop: 14 }}>
            <Button
              icon={Copy}
              loading={resolve.isPending && resolve.variables?.id === job.id && resolve.variables.isDuplicate}
              onClick={() => resolve.mutate({ id: job.id, isDuplicate: true }, { onSuccess: () => toast.success('Marked as a duplicate. It will not be posted.') })}
            >
              Same job, hide it
            </Button>
            <Button
              icon={Split}
              loading={resolve.isPending && resolve.variables?.id === job.id && !resolve.variables.isDuplicate}
              onClick={() => resolve.mutate({ id: job.id, isDuplicate: false }, { onSuccess: () => toast.success('Kept as a separate job.') })}
            >
              Different job, keep it
            </Button>
          </div>
        </Card>
      ))}
    </div>
  )
}
