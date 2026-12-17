import { Save } from 'lucide-react'
import { useState } from 'react'
import { useJobSources, useSaveSetting, useSetting, useSettingsOptions } from '@/api/hooks'
import type { AutomationSettings } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { Banner, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Chips, Field, Input, Toggle } from '@/components/ui/Fields'
import { useToast } from '@/hooks/useToast'

export function AutomationPanel() {
  const { data, isPending, error, refetch } = useSetting('automation')
  const options = useSettingsOptions()
  const sources = useJobSources()
  const save = useSaveSetting('automation')
  const toast = useToast()
  const [edited, setEdited] = useState<AutomationSettings | null>(null)

  if (isPending || options.isPending) return <LoadingBlock rows={6} />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />
  const form = edited ?? data
  const set = <K extends keyof AutomationSettings>(key: K, value: AutomationSettings[K]) => setEdited({ ...form, [key]: value })
  const canAutoPublish = form.auto_publish_enabled && !form.require_approval
  const sourceNames = [...new Set([...(sources.data ?? []), ...form.trusted_sources])].sort()

  return (
    <Card>
      <CardHeader title="Automation">Everything risky is off by default. Drafts always wait for your approval unless you turn on the publishing switches at the bottom.</CardHeader>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); save.mutate(form, { onSuccess: () => { setEdited(null); toast.success('Saved') } }) }}>
        <h3>Drafts</h3>
        <Toggle label="Write drafts for new jobs automatically" checked={form.auto_generate} onChange={(c) => set('auto_generate', c)} hint="Needs the background worker and Ollama." />
        <div className="grid grid-2">
          <Field label="Drafts per run"><Input type="number" min={1} max={20} value={form.drafts_per_run} onChange={(e) => set('drafts_per_run', Number(e.target.value))} /></Field>
        </div>
        <div className="stack-sm">
          <span className="label">Platforms</span>
          <Chips label="Platforms" options={(options.data?.platforms ?? []).map((p) => ({ value: p, label: p }))} value={form.platforms} onChange={(v) => set('platforms', v)} />
        </div>
        <div className="stack-sm">
          <span className="label">Styles to rotate</span>
          <Chips label="Styles" options={(options.data?.styles ?? []).map((s) => ({ value: s.key, label: s.label }))} value={form.enabled_styles} onChange={(v) => set('enabled_styles', v)} />
        </div>
        <Toggle label="Create an image card with each draft" checked={form.make_images} onChange={(c) => set('make_images', c)} />

        <h3>Scheduling</h3>
        <Toggle label="After I approve a post, schedule it in the next free slot" checked={form.auto_schedule_approved} onChange={(c) => set('auto_schedule_approved', c)} />

        <h3>Publishing without me</h3>
        <Toggle label="Every post needs my approval" checked={form.require_approval} onChange={(c) => set('require_approval', c)} />
        <Toggle label="Allow automatic publishing" checked={form.auto_publish_enabled} onChange={(c) => set('auto_publish_enabled', c)} />
        <div className="stack-sm">
          <span className="label">Trusted sources</span>
          {sourceNames.length === 0 ? <p className="muted">No sources yet. They appear after jobs are added or discovered.</p> : (
            <Chips label="Trusted sources" options={sourceNames.map((s) => ({ value: s, label: s }))} value={form.trusted_sources} onChange={(v) => set('trusted_sources', v)} />
          )}
          <p className="hint">A post is approved by itself only when ALL of these are true: automatic publishing is on, approval is switched off, the job comes from a trusted source, and the fact check found nothing at all.</p>
        </div>
        {canAutoPublish && <Banner kind="warning">Automatic publishing is ON for trusted sources. Posts that pass the fact check will go out without you reading them.</Banner>}
        <FormError error={save.error} />
        <div><Button type="submit" variant="primary" icon={Save} loading={save.isPending}>Save</Button></div>
      </form>
    </Card>
  )
}
