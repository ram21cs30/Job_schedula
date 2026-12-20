import { motion } from 'framer-motion'
import { CalendarClock } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useOverview } from '@/api/hooks'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Card, CardHeader } from '@/components/ui/Card'
import { Banner, EmptyState, ErrorState, LoadingBlock } from '@/components/ui/Feedback'
import { useAppConfig } from '@/context/AppConfigContext'
import { truncate } from '@/lib/format'
import type { Overview } from '@/api/types'

const CARDS: { key: keyof Overview['counts']; label: string; to: string }[] = [
  { key: 'jobs_total', label: 'Jobs collected', to: '/jobs' },
  { key: 'jobs_new', label: 'New jobs', to: '/jobs' },
  { key: 'posts_generated', label: 'Posts generated', to: '/ai-content' },
  { key: 'pending_approval', label: 'Pending approval', to: '/queue?tab=approval' },
  { key: 'scheduled', label: 'Scheduled', to: '/queue?tab=scheduled' },
  { key: 'published', label: 'Published', to: '/published' },
  { key: 'failed', label: 'Failed', to: '/queue?tab=attention' },
]

const SERVICES: { key: keyof Overview['services']; label: string; hint: string }[] = [
  { key: 'ollama', label: 'Local AI (Ollama)', hint: 'Writes the posts' },
  { key: 'worker', label: 'Background worker', hint: 'Finds jobs and publishes on time' },
  { key: 'images', label: 'Image cards', hint: 'Draws post images' },
  { key: 'linkedin_connected', label: 'LinkedIn', hint: 'Direct publishing' },
  { key: 'instagram', label: 'Instagram', hint: 'Direct publishing' },
  { key: 'facebook', label: 'Facebook Page', hint: 'Direct publishing' },
  { key: 'telegram', label: 'Telegram', hint: 'Optional channel' },
]

export function OverviewPage() {
  const { data, isPending, error, refetch } = useOverview()
  const { dateTime } = useAppConfig()

  return (
    <>
      <PageHeader title="Overview" description="What is happening with your jobs and posts right now." />
      {isPending ? <LoadingBlock rows={5} /> : error ? <ErrorState error={error} onRetry={() => refetch()} /> : data ? (
        <div className="stack">
          {data.banners.length > 0 && (
            <div className="stack-sm">
              {data.banners.map((b) => (
                <Banner key={b.code} kind={b.level} to={b.to} linkLabel="Fix it">{b.message}</Banner>
              ))}
            </div>
          )}

          <div className="grid grid-4">
            {CARDS.map((card, i) => (
              <motion.div key={card.key} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03, duration: 0.2 }} whileHover={{ y: -2 }}>
                <Link to={card.to} className="card stat" style={{ textDecoration: 'none', color: 'inherit', display: 'flex' }} aria-label={`${card.label}: ${data.counts[card.key]}`}>
                  <span className="stat-value">{data.counts[card.key].toLocaleString('en-IN')}</span>
                  <span className="stat-label">{card.label}</span>
                </Link>
              </motion.div>
            ))}
          </div>

          <div className="split">
            <Card>
              <CardHeader title="Upcoming publications" actions={<Link className="btn btn-secondary btn-sm" to="/queue?tab=scheduled">Open queue</Link>} />
              {data.upcoming.length === 0 ? (
                <EmptyState icon={CalendarClock} title="Nothing is scheduled">Approve a post, then schedule it from the Post Queue.</EmptyState>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead><tr><th>When</th><th>Platform</th><th>Post</th><th>Status</th></tr></thead>
                    <tbody>
                      {data.upcoming.map((u) => (
                        <tr key={u.id}>
                          <td className="nowrap">{dateTime(u.scheduled_for)}</td>
                          <td>{u.platform}</td>
                          <td>{truncate(u.preview, 90)}</td>
                          <td><Badge value={u.status} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>

            <Card>
              <CardHeader title="System" />
              <ul className="stack-sm" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {SERVICES.map((s) => {
                  const ok = Boolean(data.services[s.key])
                  return (
                    <li key={s.key} className="row-between">
                      <span>
                        <strong>{s.label}</strong>
                        <span className="hint" style={{ display: 'block' }}>{s.hint}</span>
                      </span>
                      <Badge value={ok ? 'ready' : 'not ready'} kind={ok ? 'ok' : 'warn'} />
                    </li>
                  )
                })}
              </ul>
            </Card>
          </div>
        </div>
      ) : null}
    </>
  )
}
