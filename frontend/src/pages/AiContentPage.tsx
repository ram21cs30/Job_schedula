import { Briefcase, ListChecks, Sparkles } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { emptyJobFilters } from '@/store/uiSlice'
import { useGeneratePost, useGenerateRoundup, useJobs, usePosts, useSettingsOptions, useStyles } from '@/api/hooks'
import type { Job } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { Banner, EmptyState, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Check, Field, Input, Select } from '@/components/ui/Fields'
import { Tabs } from '@/components/ui/Tabs'
import { PostAccordion } from '@/features/posts/PostAccordion'
import { PostEditor } from '@/features/posts/PostEditor'
import { useToast } from '@/hooks/useToast'
import { useAppDispatch, useAppSelector } from '@/store'
import { setGenerator } from '@/store/uiSlice'
import { useOverview } from '@/api/hooks'

const OPEN = ['new', 'reviewed']
const label = (j: Job) => `#${j.id}  ${j.title} · ${j.company}`

function useOpenJobs() {
  const jobs = useJobs(emptyJobFilters)
  const open = useMemo(() => (jobs.data ?? []).filter((j) => OPEN.includes(j.status)), [jobs.data])
  return { ...jobs, open }
}

function SingleJob() {
  const dispatch = useAppDispatch()
  const gen = useAppSelector((s) => s.ui.generator)
  const toast = useToast()
  const jobs = useOpenJobs()
  const styles = useStyles()
  const options = useSettingsOptions()
  const generate = useGeneratePost()
  const jobId = gen.jobId && jobs.open.some((j) => j.id === gen.jobId) ? gen.jobId : (jobs.open[0]?.id ?? null)
  const posts = usePosts({ job_id: jobId ?? undefined }, jobId !== null)
  const [justMade, setJustMade] = useState<number | null>(null)

  if (jobs.isPending) return <LoadingBlock rows={4} />
  if (jobs.error) return <ErrorState error={jobs.error} onRetry={() => jobs.refetch()} />
  if (jobs.open.length === 0) {
    return (
      <EmptyState icon={Briefcase} title="There are no open jobs" action={<Link className="btn btn-primary" to="/add-job">Add a job</Link>}>
        Add a job, or run discovery from the Job Finder.
      </EmptyState>
    )
  }

  return (
    <div className="stack">
      <Card>
        <div className="grid grid-3" style={{ alignItems: 'end' }}>
          <Field label="Job">
            <Select value={jobId ?? ''} onChange={(e) => dispatch(setGenerator({ jobId: Number(e.target.value) }))}>
              {jobs.open.map((j) => <option key={j.id} value={j.id}>{label(j)}</option>)}
            </Select>
          </Field>
          <Field label="Style">
            <Select value={gen.style} onChange={(e) => dispatch(setGenerator({ style: e.target.value }))}>
              <option value="">Automatic (rotates styles)</option>
              {styles.data?.filter((s) => s.per_job).map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
            </Select>
          </Field>
          <Field label="Platform">
            <Select value={gen.platform} onChange={(e) => dispatch(setGenerator({ platform: e.target.value }))}>
              {(options.data?.platforms ?? ['linkedin']).map((p) => <option key={p} value={p}>{p}</option>)}
            </Select>
          </Field>
        </div>
        <div className="row" style={{ marginTop: 16 }}>
          <Button
            variant="primary" icon={Sparkles} loading={generate.isPending} disabled={jobId === null}
            onClick={() =>
              jobId !== null &&
              generate.mutate({ job_id: jobId, style: gen.style || undefined, platform: gen.platform }, {
                onSuccess: (post) => { setJustMade(post.id); toast.success('Post created', 'Review it below.') },
              })
            }
          >
            Generate post
          </Button>
          {generate.isPending && <span className="muted">Writing with the local model. This can take up to a minute on this computer.</span>}
        </div>
        <div style={{ marginTop: 12 }}><FormError error={generate.error} /></div>
      </Card>

      {posts.isPending ? <LoadingBlock /> : posts.data && posts.data.length > 0 ? (
        <PostAccordion key={`${jobId}-${posts.data.length}`} posts={posts.data} openIds={[justMade ?? posts.data[0].id]} />
      ) : (
        <p className="muted">No post yet for this job.</p>
      )}
    </div>
  )
}

function Roundup() {
  const dispatch = useAppDispatch()
  const ids = useAppSelector((s) => s.ui.generator.roundupJobIds)
  const toast = useToast()
  const jobs = useOpenJobs()
  const roundup = useGenerateRoundup()
  const [search, setSearch] = useState('')
  const [made, setMade] = useState<number | null>(null)
  const posts = usePosts({}, made !== null)
  const post = posts.data?.find((p) => p.id === made)

  const visible = jobs.open.filter((j) => label(j).toLowerCase().includes(search.toLowerCase()))
  const toggle = (id: number, on: boolean) =>
    dispatch(setGenerator({ roundupJobIds: on ? [...ids, id].slice(0, 8) : ids.filter((x) => x !== id) }))

  return (
    <div className="stack">
      <p className="muted">Several jobs in one post. The list of jobs is written by code from your saved data, so it is always exact. The AI writes only the short intro.</p>
      <Card>
        <CardHeader title="Choose 2 to 8 jobs" actions={<span className="muted">{ids.length} chosen</span>} />
        <Field label="Search"><Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Filter the list" /></Field>
        <div className="stack-sm" style={{ marginTop: 12, maxHeight: 280, overflow: 'auto' }}>
          {jobs.isPending ? <LoadingBlock /> : visible.length === 0 ? <p className="muted">No open jobs.</p> : visible.map((j) => (
            <Check key={j.id} label={label(j)} checked={ids.includes(j.id)} disabled={!ids.includes(j.id) && ids.length >= 8} onChange={(on) => toggle(j.id, on)} />
          ))}
        </div>
        <div className="row" style={{ marginTop: 16 }}>
          <Button
            variant="primary" icon={ListChecks} loading={roundup.isPending} disabled={ids.length < 2}
            onClick={() => roundup.mutate({ job_ids: ids, platform: 'linkedin' }, { onSuccess: (p) => { setMade(p.id); toast.success('Roundup created', 'Review it below.') } })}
          >
            Generate roundup
          </Button>
          {roundup.isPending && <span className="muted">Writing the intro...</span>}
        </div>
        <div style={{ marginTop: 12 }}><FormError error={roundup.error} /></div>
      </Card>
      {post ? <Card><CardHeader title={`Roundup #${post.id}`} /><PostEditor post={post} /></Card> : null}
    </div>
  )
}

export function AiContentPage() {
  const [tab, setTab] = useState('single')
  const overview = useOverview()
  return (
    <>
      <PageHeader title="AI Content" description="Write a post with the local model, then edit, approve and copy it." />
      {overview.data && !overview.data.services.ollama && (
        <Banner kind="warning" className="" to="/settings?tab=ai" linkLabel="AI settings">
          Ollama is not answering, so new posts cannot be written right now. Start Ollama and try again.
        </Banner>
      )}
      <div style={{ height: overview.data && !overview.data.services.ollama ? 16 : 0 }} />
      <Tabs label="Content" value={tab} onChange={setTab} items={[{ value: 'single', label: 'Post for one job' }, { value: 'roundup', label: 'Roundup of several jobs' }]} />
      {tab === 'single' ? <SingleJob /> : <Roundup />}
    </>
  )
}
