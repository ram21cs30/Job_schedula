import { CalendarX2, Clock3, Send, XCircle } from 'lucide-react'
import { useState } from 'react'
import { useCancelScheduled, usePublishNow, useQueue, useReschedule } from '@/api/hooks'
import type { QueueEntry } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Banner, EmptyState, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Check } from '@/components/ui/Fields'
import { ConfirmDialog, Modal } from '@/components/ui/Modal'
import { useAppConfig } from '@/context/AppConfigContext'
import { useToast } from '@/hooks/useToast'
import { truncate } from '@/lib/format'
import { isoToZoned } from '@/lib/time'
import { pickToIso, WhenPicker, type Pick } from './WhenPicker'

function ChangeTime({ entry, onClose }: { entry: QueueEntry; onClose: () => void }) {
  const { timezone, dateTime } = useAppConfig()
  const toast = useToast()
  const reschedule = useReschedule()
  const [pick, setPick] = useState<Pick>(() => isoToZoned(entry.scheduled_for, timezone))
  const [ignore, setIgnore] = useState(false)

  return (
    <Modal
      open
      title={`Move queue entry #${entry.id}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Close</Button>
          <Button
            variant="primary" loading={reschedule.isPending}
            onClick={() => reschedule.mutate({ id: entry.id, when: pickToIso(pick, timezone), ignore_limits: ignore }, { onSuccess: (e) => { toast.success('Rescheduled', dateTime(e.scheduled_for)); onClose() } })}
          >
            Move to this time
          </Button>
        </>
      }
    >
      <div className="stack">
        <p className="muted">Now: {dateTime(entry.scheduled_for)}</p>
        <WhenPicker value={pick} onChange={setPick} timezone={timezone} />
        <Check label="Ignore the daily limit and the minimum gap between posts" checked={ignore} onChange={setIgnore} />
        <FormError error={reschedule.error} />
      </div>
    </Modal>
  )
}

/** Publish one post right now. The result (or the reason it failed) is shown here, not hidden in a log. */
function PublishNow({ entry, onClose }: { entry: QueueEntry; onClose: () => void }) {
  const publish = usePublishNow()
  const toast = useToast()
  const result = publish.data
  const done = result?.status === 'published'

  return (
    <Modal
      open
      title={`Publish now to ${entry.platform}?`}
      onClose={onClose}
      footer={
        done ? (
          <Button variant="primary" onClick={onClose}>Close</Button>
        ) : (
          <>
            <Button onClick={onClose}>{result ? 'Close' : 'Cancel'}</Button>
            <Button
              variant="primary" icon={Send} loading={publish.isPending}
              onClick={() => publish.mutate(entry.id, { onSuccess: (r) => r.status === 'published' && toast.success('Published', `Post #${entry.post_id} is live on ${entry.platform}.`) })}
            >
              {result ? 'Try again' : 'Publish now'}
            </Button>
          </>
        )
      }
    >
      <div className="stack">
        {!result && <p>This post becomes <strong>public on {entry.platform} immediately</strong>. It cannot be undone from this app. You can delete it on {entry.platform} yourself.</p>}
        <div className="codebox" style={{ paddingRight: 14, maxHeight: 180 }}>{entry.content}</div>
        {publish.isPending && <p className="muted">Publishing. Instagram can take up to a minute while it processes the image.</p>}
        <FormError error={publish.error} />
        {result?.status === 'published' && (
          <Banner kind="success">
            Published.{result.entry.jobs[0] ? ` ${result.entry.jobs[0].title} at ${result.entry.jobs[0].company}.` : ''} See it on the Published page.
          </Banner>
        )}
        {result?.status === 'failed' && (
          <Banner kind="error">
            {result.message}
            {result.entry.outcome_unknown ? ' The post may be live. Check your account before trying again, or it may be posted twice.' : ''}
          </Banner>
        )}
        {result?.status === 'retry_scheduled' && <Banner kind="warning">{result.message} It will be tried again automatically in a few minutes.</Banner>}
        {result?.status === 'busy' && <Banner kind="info">{result.message}</Banner>}
      </div>
    </Modal>
  )
}

export function ScheduledTab() {
  const queue = useQueue('scheduled,publishing')
  const cancel = useCancelScheduled()
  const toast = useToast()
  const { dateTime, date, time } = useAppConfig()
  const [changing, setChanging] = useState<QueueEntry | null>(null)
  const [cancelling, setCancelling] = useState<QueueEntry | null>(null)
  const [publishing, setPublishing] = useState<QueueEntry | null>(null)

  // The result dialog must outlive the row: after a failed publish the row leaves this tab, but the reason must stay on screen.
  const publishDialog = publishing && <PublishNow key={publishing.id} entry={publishing} onClose={() => setPublishing(null)} />
  if (queue.isPending) return <LoadingBlock />
  if (queue.error) return <ErrorState error={queue.error} onRetry={() => queue.refetch()} />
  if (!queue.data.length) return <>{publishDialog}<EmptyState icon={CalendarX2} title="The queue is empty">Schedule an approved post from the &quot;Ready to schedule&quot; tab.</EmptyState></>

  return (
    <>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr><th>Queue</th><th>Post</th><th>Platform</th><th>Date</th><th>Time</th><th>Status</th><th>Approval</th><th>Tries</th><th>Post text</th><th><span className="sr-only">Actions</span></th></tr>
          </thead>
          <tbody>
            {queue.data.map((e) => (
              <tr key={e.id}>
                <td className="mono">#{e.id}</td>
                <td className="mono">#{e.post_id}</td>
                <td>{e.platform}</td>
                <td className="nowrap">{date(e.scheduled_for)}</td>
                <td className="nowrap">{time(e.scheduled_for)}</td>
                <td><Badge value={e.status} />{e.due && !e.publisher_ready ? <> <Badge value="manual" kind="warn" label="publish by hand" /></> : null}</td>
                <td><Badge value={e.approval_status} /></td>
                <td className="num">{e.attempts}</td>
                <td style={{ minWidth: 220 }}>{truncate(e.content, 110)}</td>
                <td>
                  {e.status === 'scheduled' && (
                    <div className="row" style={{ flexWrap: 'nowrap' }}>
                      <Button size="sm" variant="primary" icon={Send} disabled={!e.publisher_ready} title={e.publisher_ready ? undefined : `${e.platform} is not connected`} onClick={() => setPublishing(e)}>Publish now</Button>
                      <Button size="sm" icon={Clock3} onClick={() => setChanging(e)}>Change time</Button>
                      <Button size="sm" icon={XCircle} onClick={() => setCancelling(e)}>Cancel</Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {publishDialog}
      {changing && <ChangeTime key={changing.id} entry={changing} onClose={() => setChanging(null)} />}
      <ConfirmDialog
        open={!!cancelling}
        title="Cancel this scheduled post?"
        message={cancelling ? <p>It was set for {dateTime(cancelling.scheduled_for)}. The post goes back to &quot;approved&quot; and can be scheduled again.</p> : null}
        confirmLabel="Cancel scheduling"
        loading={cancel.isPending}
        onCancel={() => setCancelling(null)}
        onConfirm={() => cancelling && cancel.mutate(cancelling.id, { onSuccess: () => { toast.info('Scheduling cancelled'); setCancelling(null) }, onError: () => setCancelling(null) })}
      />
    </>
  )
}
