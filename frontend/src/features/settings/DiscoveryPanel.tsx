import { Plus, Save, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useSaveSetting, useSetting } from '@/api/hooks'
import type { DiscoverySettings, RssFeed } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { Banner, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Check, Field, Input, Textarea } from '@/components/ui/Fields'
import { useToast } from '@/hooks/useToast'
import { listToText, textToList } from '@/lib/format'

interface Form {
  keywords: string
  locations: string
  experience_levels: string
  greenhouse_boards: string
  lever_companies: string
  rss_feeds: RssFeed[]
  max_jobs_per_run: string
  interval_hours: string
  max_age_days: string
  repost_after_days: string
  verify_links: boolean
}

export const toForm = (s: DiscoverySettings): Form => ({
  keywords: listToText(s.keywords), locations: listToText(s.locations), experience_levels: s.experience_levels.join(', '),
  greenhouse_boards: listToText(s.greenhouse_boards), lever_companies: listToText(s.lever_companies), rss_feeds: s.rss_feeds,
  max_jobs_per_run: String(s.max_jobs_per_run), interval_hours: String(s.interval_hours), max_age_days: String(s.max_age_days),
  repost_after_days: String(s.repost_after_days), verify_links: s.verify_links,
})

export const fromForm = (f: Form): DiscoverySettings => ({
  keywords: textToList(f.keywords), locations: textToList(f.locations), experience_levels: textToList(f.experience_levels),
  greenhouse_boards: textToList(f.greenhouse_boards), lever_companies: textToList(f.lever_companies),
  rss_feeds: f.rss_feeds.filter((r) => r.url.trim() || r.name.trim()),
  max_jobs_per_run: Number(f.max_jobs_per_run), interval_hours: Number(f.interval_hours), max_age_days: Number(f.max_age_days),
  repost_after_days: Number(f.repost_after_days), verify_links: f.verify_links,
})

export function DiscoveryPanel() {
  const { data, isPending, error, refetch } = useSetting('discovery')
  const save = useSaveSetting('discovery')
  const toast = useToast()
  const [edited, setEdited] = useState<Form | null>(null)

  if (isPending) return <LoadingBlock rows={6} />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />
  const form = edited ?? toForm(data)
  const set = <K extends keyof Form>(key: K, value: Form[K]) => setEdited({ ...form, [key]: value })
  const setFeed = (i: number, patch: Partial<RssFeed>) => set('rss_feeds', form.rss_feeds.map((f, k) => (k === i ? { ...f, ...patch } : f)))

  return (
    <Card>
      <CardHeader title="Job discovery">
        Jobs are read only from public career-board APIs (Greenhouse, Lever) and RSS feeds you choose. LinkedIn, Naukri and Indeed are never scraped.
      </CardHeader>
      <form className="stack" noValidate onSubmit={(e) => { e.preventDefault(); save.mutate(fromForm(form), { onSuccess: () => { setEdited(null); toast.success('Saved') } }) }}>
        <div className="grid grid-2">
          <Field label="Job keywords" hint="One per line. A job must contain all words of at least one line in its title or skills. Empty means every job.">
            <Textarea rows={5} value={form.keywords} onChange={(e) => set('keywords', e.target.value)} placeholder={'react developer\nfrontend developer'} />
          </Field>
          <Field label="Locations" hint="A job passes if its location contains one of these. Empty means everywhere.">
            <Textarea rows={5} value={form.locations} onChange={(e) => set('locations', e.target.value)} placeholder="India" />
          </Field>
          <Field label="Greenhouse boards" hint="The name in boards.greenhouse.io/<name>, one per line.">
            <Textarea rows={4} value={form.greenhouse_boards} onChange={(e) => set('greenhouse_boards', e.target.value)} />
          </Field>
          <Field label="Lever companies" hint="The name in jobs.lever.co/<name>, one per line.">
            <Textarea rows={4} value={form.lever_companies} onChange={(e) => set('lever_companies', e.target.value)} />
          </Field>
          <Field label="Experience levels" hint="Words like junior, senior, lead. Empty means no filter.">
            <Input value={form.experience_levels} onChange={(e) => set('experience_levels', e.target.value)} />
          </Field>
        </div>

        <div className="stack-sm">
          <h3>RSS feeds</h3>
          <Banner kind="info">For RSS feeds you must check that the feed&apos;s terms allow this use.</Banner>
          {form.rss_feeds.map((feed, i) => (
            <div className="row" key={i} style={{ alignItems: 'flex-end' }}>
              <Field label="Name"><Input value={feed.name} onChange={(e) => setFeed(i, { name: e.target.value })} /></Field>
              <Field label="Feed address" className="grow"><Input type="url" value={feed.url} onChange={(e) => setFeed(i, { url: e.target.value })} placeholder="https://" style={{ minWidth: 260 }} /></Field>
              <Check label={"Title is 'Company: Job'"} checked={feed.company_in_title} onChange={(c) => setFeed(i, { company_in_title: c })} />
              <Button icon={Trash2} aria-label={`Remove feed ${feed.name || i + 1}`} onClick={() => set('rss_feeds', form.rss_feeds.filter((_, k) => k !== i))} />
            </div>
          ))}
          <div><Button icon={Plus} onClick={() => set('rss_feeds', [...form.rss_feeds, { name: '', url: '', company_in_title: false }])}>Add a feed</Button></div>
        </div>

        <div className="grid grid-4">
          <Field label="Search every (hours)"><Input type="number" min={1} max={168} value={form.interval_hours} onChange={(e) => set('interval_hours', e.target.value)} /></Field>
          <Field label="Max new jobs per run"><Input type="number" min={1} max={500} value={form.max_jobs_per_run} onChange={(e) => set('max_jobs_per_run', e.target.value)} /></Field>
          <Field label="Close jobs older than (days)"><Input type="number" min={1} max={365} value={form.max_age_days} onChange={(e) => set('max_age_days', e.target.value)} /></Field>
          <Field label="Count as repost after (days)"><Input type="number" min={1} max={365} value={form.repost_after_days} onChange={(e) => set('repost_after_days', e.target.value)} /></Field>
        </div>
        <Check label="Check that job links still work" checked={form.verify_links} onChange={(c) => set('verify_links', c)} />
        <FormError error={save.error} />
        <div><Button type="submit" variant="primary" icon={Save} loading={save.isPending}>Save</Button></div>
      </form>
    </Card>
  )
}
