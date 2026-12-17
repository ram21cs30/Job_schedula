import { CheckCheck, RotateCcw, SquareCheckBig } from 'lucide-react'
import { useState } from 'react'
import { useMarkPublished, useQueue, useRetryQueue } from '@/api/hooks'
import type { QueueEntry } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { CopyBox } from '@/components/ui/CopyBox'
import { Banner, EmptyState, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Field, Input } from '@/components/ui/Fields'
import { useAppConfig } from '@/context/AppConfigContext'
import { useToast } from '@/hooks/useToast'

export const needsAttention = (e: QueueEntry) => e.status === 'failed' || (e.status === 'scheduled' && e.due && !e.publisher_ready)

function Item({ entry }: { entry: QueueEntry }) {
  const { dateTime } = useAppConfig()
  const toast = useToast()
  const markPublished = useMarkPublished()
  const retry = useRetryQueue()
  const [url, setUrl] = useState('')
  const failed = entry.status === 'failed'
  const title = entry.jobs[0] ? `${entry.jobs[0].title} at ${entry.jobs[0].company}` : 'Job roundup'

  return (
    <Card>
      <div className="row" style={{ marginBottom: 10 }}>
        <strong>Post #{entry.post_id}</strong>
        <span className="muted">{title}</span>
        <Badge value={entry.status} />
        <Badge value={entry.platform} kind="info" />
        <span className="muted">was set for {dateTime(entry.scheduled_for)}</span>
      </div>

      {failed ? (
        <div className="stack-sm" style={{ marginBottom: 12 }}>
          <Banner kind="error">{entry.last_error ?? 'Unknown error.'}</Banner>
          {entry.outcome_unknown && (
            <Banner kind="warning">
              The platform may have published this post even though an error came back. Open your Page and look before you try again, or it may be posted twice.
            </Banner>
          )}
        </div>
      ) : (
        <p style={{ marginBottom: 12 }}>This post is due on {entry.platform}, but {entry.platform} is not connected. Copy it and publish it yourself.</p>
      )}

      <CopyBox text={entry.content} />
      <div className="row" style={{ marginTop: 14, alignItems: 'flex-end' }}>
        <Field label="Link to the live post (optional)">
          <Input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.linkedin.com/feed/update/..." style={{ minWidth: 280 }} />
        </Field>
        <Button variant="primary" icon={SquareCheckBig} loading={markPublished.isPending} onClick={() => markPublished.mutate({ id: entry.post_id, url }, { onSuccess: () => toast.success('Recorded as published') })}>
          I published it myself
        </Button>
        {failed && (
          <Button icon={RotateCcw} loading={retry.isPending} onClick={() => retry.mutate(entry.id, { onSuccess: () => toast.success('Back in the queue', 'It goes out within about a minute.') })}>
            Try again
          </Button>
        )}
      </div>
      <div style={{ marginTop: 10 }}><FormError error={markPublished.error ?? retry.error} /></div>
    </Card>
  )
}

export function AttentionTab() {
  const queue = useQueue('scheduled,failed')
  if (queue.isPending) return <LoadingBlock />
  if (queue.error) return <ErrorState error={queue.error} onRetry={() => queue.refetch()} />
  const items = queue.data.filter(needsAttention)
  if (!items.length) return <EmptyState icon={CheckCheck} title="Nothing needs your attention" />
  return <div className="stack">{items.map((e) => <Item key={e.id} entry={e} />)}</div>
}
