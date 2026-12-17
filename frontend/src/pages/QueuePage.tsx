import { CheckCheck } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { usePosts, useQueue } from '@/api/hooks'
import { PageHeader } from '@/components/layout/PageHeader'
import { EmptyState, ErrorState, LoadingBlock } from '@/components/ui/Feedback'
import { Tabs } from '@/components/ui/Tabs'
import { AttentionTab, needsAttention } from '@/features/queue/AttentionTab'
import { ScheduledTab } from '@/features/queue/ScheduledTab'
import { ScheduleTab } from '@/features/queue/ScheduleTab'
import { PostAccordion } from '@/features/posts/PostAccordion'

const TABS = ['approval', 'schedule', 'scheduled', 'attention']

function ApprovalTab() {
  const posts = usePosts({ status: 'pending_approval' })
  if (posts.isPending) return <LoadingBlock />
  if (posts.error) return <ErrorState error={posts.error} onRetry={() => posts.refetch()} />
  if (!posts.data.length) return <EmptyState icon={CheckCheck} title="Nothing is waiting for approval">New drafts appear here. Write one on the AI Content page.</EmptyState>
  return <PostAccordion posts={posts.data} openIds={posts.data.length === 1 ? [posts.data[0].id] : []} />
}

export function QueuePage() {
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab') ?? 'approval'
  const tab = TABS.includes(requested) ? requested : 'approval'

  const pending = usePosts({ status: 'pending_approval' })
  const approved = usePosts({ status: 'approved' })
  const scheduled = useQueue('scheduled,publishing')
  const attention = useQueue('scheduled,failed')

  return (
    <>
      <PageHeader title="Post Queue" description="Approve posts, choose when they go out, and handle problems." />
      <Tabs
        label="Queue sections"
        value={tab}
        onChange={(value) => setParams({ tab: value })}
        items={[
          { value: 'approval', label: 'Needs approval', count: pending.data?.length },
          { value: 'schedule', label: 'Ready to schedule', count: approved.data?.length },
          { value: 'scheduled', label: 'Scheduled', count: scheduled.data?.length },
          { value: 'attention', label: 'Needs attention', count: attention.data?.filter(needsAttention).length },
        ]}
      />
      {tab === 'approval' && <ApprovalTab />}
      {tab === 'schedule' && <ScheduleTab />}
      {tab === 'scheduled' && <ScheduledTab />}
      {tab === 'attention' && <AttentionTab />}
    </>
  )
}
