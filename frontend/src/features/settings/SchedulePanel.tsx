import { Save } from 'lucide-react'
import { useState } from 'react'
import { useSaveSetting, useSetting, useSettingsOptions } from '@/api/hooks'
import type { ScheduleSettings } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Chips, Field, Input, Select } from '@/components/ui/Fields'
import { useToast } from '@/hooks/useToast'
import { textToList } from '@/lib/format'

interface Form {
  timezone: string
  slots: string
  days: number[]
  max_posts_per_day: string
  min_interval_minutes: string
}

const toForm = (s: ScheduleSettings): Form => ({
  timezone: s.timezone, slots: s.slots.join(', '), days: s.days,
  max_posts_per_day: String(s.max_posts_per_day), min_interval_minutes: String(s.min_interval_minutes),
})

export function SchedulePanel() {
  const { data, isPending, error, refetch } = useSetting('schedule')
  const options = useSettingsOptions()
  const save = useSaveSetting('schedule')
  const toast = useToast()
  const [edited, setEdited] = useState<Form | null>(null)

  if (isPending || options.isPending) return <LoadingBlock rows={5} />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />
  const form = edited ?? toForm(data)
  const set = <K extends keyof Form>(key: K, value: Form[K]) => setEdited({ ...form, [key]: value })
  const zones = options.data?.timezones ?? [form.timezone]
  const dayNames = options.data?.day_names ?? []

  const submit = () =>
    save.mutate(
      {
        timezone: form.timezone, slots: textToList(form.slots), days: form.days,
        max_posts_per_day: Number(form.max_posts_per_day), min_interval_minutes: Number(form.min_interval_minutes),
      },
      { onSuccess: () => { setEdited(null); toast.success('Saved', 'The worker picks up a new timezone after it is restarted.') } },
    )

  return (
    <Card>
      <CardHeader title="Posting schedule">Nothing is hardcoded. Change the times here and the next posts follow.</CardHeader>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); submit() }}>
        <div className="grid grid-2">
          <Field label="Timezone">
            <Select value={form.timezone} onChange={(e) => set('timezone', e.target.value)}>
              {zones.map((z) => <option key={z} value={z}>{z}</option>)}
            </Select>
          </Field>
          <Field label="Posting times" hint="24-hour clock in your timezone, for example 11:00, 16:00">
            <Input value={form.slots} onChange={(e) => set('slots', e.target.value)} />
          </Field>
          <Field label="Maximum posts per day"><Input type="number" min={1} max={20} value={form.max_posts_per_day} onChange={(e) => set('max_posts_per_day', e.target.value)} /></Field>
          <Field label="Minimum minutes between posts"><Input type="number" min={0} max={1440} value={form.min_interval_minutes} onChange={(e) => set('min_interval_minutes', e.target.value)} /></Field>
        </div>
        <div className="stack-sm">
          <span className="label">Days</span>
          <Chips label="Days" options={dayNames.map((d, i) => ({ value: String(i), label: d }))} value={form.days.map(String)} onChange={(v) => set('days', v.map(Number).sort())} />
        </div>
        <FormError error={save.error} />
        <div><Button type="submit" variant="primary" icon={Save} loading={save.isPending}>Save</Button></div>
      </form>
    </Card>
  )
}
