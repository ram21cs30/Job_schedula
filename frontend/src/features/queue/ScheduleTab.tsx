import { CalendarCheck, CalendarClock } from 'lucide-react'
import { useState } from 'react'
import { useNextSlot, usePosts, useSchedulePost } from '@/api/hooks'
import type { Post } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { EmptyState, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Badge } from '@/components/ui/Badge'
import { Check } from '@/components/ui/Fields'
import { useAppConfig } from '@/context/AppConfigContext'
import { useToast } from '@/hooks/useToast'
import { truncate } from '@/lib/format'
import { defaultPick, pickToIso, WhenPicker } from './WhenPicker'

function ScheduleCard({ post, nextSlot }: { post: Post; nextSlot: string | null | undefined }) {
  const { timezone, dateTime } = useAppConfig()
  const toast = useToast()
  const schedule = useSchedulePost()
  const [manual, setManual] = useState(false)
  const [pick, setPick] = useState(() => defaultPick(timezone))
  const [ignore, setIgnore] = useState(false)

  const done = (when: string) => toast.success('Scheduled', dateTime(when))

  return (
    <Card>
      <div className="row-between">
        <div className="row">
          <span className="mono muted">#{post.id}</span>
          <Badge value={post.platform} kind="info" />
          <strong>{post.jobs[0] ? `${post.jobs[0].title} at ${post.jobs[0].company}` : 'Job roundup'}</strong>
        </div>
      </div>
      <p className="muted" style={{ margin: '8px 0 14px' }}>{truncate(post.content, 200)}</p>
      <div className="row">
        <Button
          variant="primary" icon={CalendarCheck}
          loading={schedule.isPending && !manual}
          onClick={() => schedule.mutate({ post_id: post.id }, { onSuccess: (e) => done(e.scheduled_for) })}
        >
          Use the next free slot{nextSlot ? ` (${dateTime(nextSlot)})` : ''}
        </Button>
        <Button icon={CalendarClock} aria-expanded={manual} onClick={() => setManual((m) => !m)}>Pick a time myself</Button>
      </div>
      {manual && (
        <div className="stack" style={{ marginTop: 16 }}>
          <WhenPicker value={pick} onChange={setPick} timezone={timezone} />
          <Check label="Ignore the daily limit and the minimum gap between posts" checked={ignore} onChange={setIgnore} />
          <div>
            <Button
              variant="primary" loading={schedule.isPending && manual}
              onClick={() => schedule.mutate({ post_id: post.id, when: pickToIso(pick, timezone), ignore_limits: ignore }, { onSuccess: (e) => done(e.scheduled_for) })}
            >
              Schedule at this time
            </Button>
          </div>
        </div>
      )}
      <div style={{ marginTop: 12 }}><FormError error={schedule.error} /></div>
    </Card>
  )
}

export function ScheduleTab() {
  const posts = usePosts({ status: 'approved' })
  const slot = useNextSlot()
  if (posts.isPending) return <LoadingBlock />
  if (posts.error) return <ErrorState error={posts.error} onRetry={() => posts.refetch()} />
  if (!posts.data.length) return <EmptyState icon={CalendarCheck} title="No approved posts are waiting">Approve a post on the &quot;Needs approval&quot; tab first.</EmptyState>
  return (
    <div className="stack">
      {posts.data.map((p) => <ScheduleCard key={p.id} post={p} nextSlot={slot.data?.when} />)}
    </div>
  )
}
