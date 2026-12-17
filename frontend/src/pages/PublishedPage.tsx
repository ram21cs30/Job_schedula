import { ExternalLink, Inbox, Save } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAddMetrics, usePublished } from '@/api/hooks'
import type { ManualMetrics, PublishedPost } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { CopyBox } from '@/components/ui/CopyBox'
import { Banner, EmptyState, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Field, Input } from '@/components/ui/Fields'
import { Modal } from '@/components/ui/Modal'
import { useAppConfig } from '@/context/AppConfigContext'
import { useToast } from '@/hooks/useToast'

const FIELDS: { key: keyof ManualMetrics; label: string }[] = [
  { key: 'impressions', label: 'Impressions' }, { key: 'clicks', label: 'Clicks' }, { key: 'reactions', label: 'Reactions' },
  { key: 'comments', label: 'Comments' }, { key: 'shares', label: 'Shares' },
]

function MetricsForm({ row }: { row: PublishedPost }) {
  const [values, setValues] = useState<Record<string, string>>({})
  const add = useAddMetrics()
  const toast = useToast()
  const [empty, setEmpty] = useState(false)

  const submit = () => {
    const numbers: ManualMetrics = {}
    for (const f of FIELDS) {
      const raw = values[f.key]
      if (raw !== undefined && raw !== '') numbers[f.key] = Number(raw)
    }
    if (!Object.keys(numbers).length) return setEmpty(true)
    setEmpty(false)
    add.mutate({ id: row.id, values: numbers }, { onSuccess: () => { toast.success('Numbers saved'); setValues({}) } })
  }

  return (
    <div className="stack-sm">
      <p className="muted">LinkedIn&apos;s numbers cannot be fetched for this post automatically. You can type in what LinkedIn shows you. They are marked as typed by you.</p>
      <div className="grid grid-5">
        {FIELDS.map((f) => (
          <Field key={f.key} label={f.label}>
            <Input type="number" min={0} step={1} value={values[f.key] ?? ''} onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))} />
          </Field>
        ))}
      </div>
      {empty && <span className="error-text" role="alert">Enter at least one number.</span>}
      <FormError error={add.error} />
      <div><Button icon={Save} loading={add.isPending} onClick={submit}>Save numbers</Button></div>
    </div>
  )
}

function Details({ row, onClose }: { row: PublishedPost; onClose: () => void }) {
  const { dateTime } = useAppConfig()
  const m = row.metrics
  return (
    <Modal open wide title="Published post" onClose={onClose}>
      <div className="stack">
        <div className="row">
          <Badge value={row.platform} kind="info" />
          <Badge value={row.method === 'api' ? 'published by the API' : 'published by hand'} kind={row.method === 'api' ? 'ok' : 'mute'} />
          <span className="muted">{dateTime(row.published_at)}</span>
          {row.external_url && <a href={row.external_url} target="_blank" rel="noreferrer noopener"><ExternalLink size={16} aria-hidden /> Open the post</a>}
        </div>
        <CopyBox text={row.content} />
        <h3>Numbers</h3>
        {m ? (
          <p>
            {m.impressions ?? '-'} impressions · {m.clicks ?? '-'} clicks · {m.reactions ?? '-'} reactions · {m.comments ?? '-'} comments · {m.shares ?? '-'} shares{' '}
            <Badge value={m.source} kind="mute" label={m.source === 'api' ? 'from LinkedIn' : 'typed by you'} />
          </p>
        ) : (
          <p className="muted">No numbers yet.{row.can_fetch_metrics ? ' The Analytics page can fetch them from LinkedIn.' : ''}</p>
        )}
        {!row.can_fetch_metrics && <MetricsForm row={row} />}
      </div>
    </Modal>
  )
}

export function PublishedPage() {
  const { data, isPending, error, refetch } = usePublished()
  const { dateTime } = useAppConfig()
  const [open, setOpen] = useState<number | null>(null)
  const row = data?.find((r) => r.id === open) ?? null

  return (
    <>
      <PageHeader title="Published Posts" description="Everything that went out, and how." />
      {isPending ? <LoadingBlock rows={5} /> : error ? <ErrorState error={error} onRetry={() => refetch()} /> : data.length === 0 ? (
        <EmptyState icon={Inbox} title="Nothing has been published yet" action={<Link className="btn btn-primary" to="/queue">Open the queue</Link>}>
          Posts appear here once they go out, or once you mark one as published by hand.
        </EmptyState>
      ) : (
        <div className="stack">
          {data.some((r) => r.method === 'manual') && <Banner kind="info">Posts published by hand have no automatic numbers. Open one to type in what LinkedIn shows you.</Banner>}
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Published</th><th>Platform</th><th>How</th><th>Job</th><th>Post ID</th><th>Link</th><th>Result</th></tr></thead>
              <tbody>
                {data.map((r) => (
                  <tr key={r.id} className="clickable" tabIndex={0} onClick={() => setOpen(r.id)} onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), setOpen(r.id))} aria-label={`Open the post published ${dateTime(r.published_at)}`}>
                    <td className="nowrap">{dateTime(r.published_at)}</td>
                    <td>{r.platform}</td>
                    <td><Badge value={r.method} kind={r.method === 'api' ? 'ok' : 'mute'} label={r.method === 'api' ? 'API' : 'by hand'} /></td>
                    <td>{r.jobs.map((j) => `${j.title} at ${j.company}`).join('; ') || 'Roundup'}</td>
                    <td className="mono">{r.external_id ?? ''}</td>
                    <td>{r.external_url ? <a href={r.external_url} target="_blank" rel="noreferrer noopener" onClick={(e) => e.stopPropagation()} aria-label="Open the live post"><ExternalLink size={18} aria-hidden /></a> : ''}</td>
                    <td>{r.result ?? ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {row && <Details key={row.id} row={row} onClose={() => setOpen(null)} />}
    </>
  )
}
