import { FileText, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { useAnalytics, useCollectMetrics, useReport, useReports, useWriteReport } from '@/api/hooks'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { BarChart } from '@/components/ui/BarChart'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader, Stat } from '@/components/ui/Card'
import { Banner, EmptyState, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Field, Select } from '@/components/ui/Fields'
import { Markdown } from '@/components/ui/Markdown'
import { useAppConfig } from '@/context/AppConfigContext'
import { useToast } from '@/hooks/useToast'
import { truncate } from '@/lib/format'

const n = (v: number | null) => (v === null ? '-' : v.toLocaleString('en-IN'))

function Reports() {
  const reports = useReports()
  const write = useWriteReport()
  const toast = useToast()
  const [chosen, setChosen] = useState<string | null>(null)
  const name = chosen ?? reports.data?.[0] ?? null
  const report = useReport(name)

  return (
    <Card>
      <CardHeader
        title="Weekly reports"
        actions={
          <Button icon={FileText} loading={write.isPending} onClick={() => write.mutate(undefined, { onSuccess: (r) => { setChosen(r.name); toast.success('Report written', r.name) } })}>
            Write this week&apos;s report
          </Button>
        }
      >
        The worker also writes one every Monday at 09:00.
      </CardHeader>
      <FormError error={write.error} />
      {reports.isPending ? <LoadingBlock /> : !reports.data?.length ? (
        <p className="muted">No report yet.</p>
      ) : (
        <div className="stack">
          <Field label="Report">
            <Select value={name ?? ''} onChange={(e) => setChosen(e.target.value)}>
              {reports.data.map((r) => <option key={r} value={r}>{r.replace('weekly_', 'Week ending ').replace('.md', '')}</option>)}
            </Select>
          </Field>
          {report.isPending ? <LoadingBlock /> : report.data ? <Markdown text={report.data.text} /> : null}
        </div>
      )}
    </Card>
  )
}

export function AnalyticsPage() {
  const { data, isPending, error, refetch } = useAnalytics()
  const collect = useCollectMetrics()
  const toast = useToast()
  const { dateTime } = useAppConfig()
  const measured = data?.posts.filter((p) => p.impressions !== null || p.reactions !== null) ?? []

  return (
    <>
      <PageHeader
        title="Analytics"
        description="Only real numbers. Nothing here is estimated."
        actions={
          <Button icon={RefreshCw} loading={collect.isPending} onClick={() => collect.mutate(undefined, { onSuccess: (r) => (r.skipped_reason ? toast.info('Nothing fetched', r.skipped_reason) : r.errors.length ? toast.error('LinkedIn refused', r.errors[0]) : toast.success('Numbers updated', `${r.saved} updated, ${r.no_data} had no data`)) })}>
            Fetch numbers from LinkedIn
          </Button>
        }
      />
      <FormError error={collect.error} />
      {isPending ? <LoadingBlock rows={5} /> : error ? <ErrorState error={error} onRetry={() => refetch()} /> : (
        <div className="stack">
          {!data.linkedin_connected && (
            <Banner kind="info" to="/settings?tab=linkedin" linkLabel="LinkedIn settings">
              LinkedIn is not connected, so numbers cannot be fetched automatically. Even when connected, LinkedIn only returns numbers if your app has an analytics
              permission (r_organization_social or rw_organization_admin). For posts you published by hand, type the numbers in on the Published page.
            </Banner>
          )}
          <div className="grid grid-4">
            <Stat label={`Posts (${data.days} days)`} value={data.totals.posts} />
            <Stat label="With numbers" value={data.totals.with_numbers} />
            <Stat label="Total impressions" value={data.totals.impressions.toLocaleString('en-IN')} />
            <Stat label="Total interactions" value={data.totals.interactions.toLocaleString('en-IN')} hint="Reactions + comments + shares" />
          </div>

          {measured.length > 0 ? (
            <Card>
              <CardHeader title="Impressions per post" />
              <BarChart caption="Impressions per post" bars={measured.map((p) => ({ label: `${dateTime(p.published_at)}  ${truncate(p.title, 28)}`, value: p.impressions ?? 0 }))} />
            </Card>
          ) : data.totals.posts > 0 ? (
            <EmptyState title="No numbers have been collected for these posts yet" />
          ) : null}

          {data.posts.length > 0 && (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Published</th><th>Job</th><th>Style</th><th>CTA</th><th>Image</th><th className="num">Impr.</th><th className="num">Clicks</th><th className="num">Reactions</th><th className="num">Comments</th><th className="num">Shares</th><th>Numbers from</th></tr></thead>
                <tbody>
                  {data.posts.map((p) => (
                    <tr key={p.published_id}>
                      <td className="nowrap">{dateTime(p.published_at)}</td>
                      <td>{p.title}</td><td>{p.style}</td><td>{p.cta_type ?? ''}</td><td>{p.has_image ? 'yes' : 'no'}</td>
                      <td className="num">{n(p.impressions)}</td><td className="num">{n(p.clicks)}</td><td className="num">{n(p.reactions)}</td>
                      <td className="num">{n(p.comments)}</td><td className="num">{n(p.shares)}</td>
                      <td>{p.metrics_source ? <Badge value={p.metrics_source} kind="mute" label={p.metrics_source === 'api' ? 'LinkedIn' : 'typed by you'} /> : <span className="muted">none</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <Reports />
        </div>
      )}
    </>
  )
}
