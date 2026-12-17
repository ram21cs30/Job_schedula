import { useId } from 'react'
import { Field, Input } from '@/components/ui/Fields'
import { isoToZoned, zonedToIso } from '@/lib/time'

export interface Pick {
  day: string
  time: string
}

/** The date and time one hour from now, on the wall clock of the chosen timezone. */
export function defaultPick(timezone: string, from: Date = new Date()): Pick {
  return isoToZoned(new Date(from.getTime() + 3_600_000).toISOString(), timezone)
}

export const pickToIso = (pick: Pick, timezone: string) => zonedToIso(pick.day, pick.time, timezone)

interface Props {
  value: Pick
  onChange: (next: Pick) => void
  timezone: string
}

/** Date and time in YOUR timezone (from Settings), not the browser's. */
export function WhenPicker({ value, onChange, timezone }: Props) {
  const id = useId()
  return (
    <div className="grid grid-2" role="group" aria-labelledby={`${id}-g`}>
      <span id={`${id}-g`} className="sr-only">Date and time in {timezone}</span>
      <Field label="Date">
        <Input type="date" value={value.day} onChange={(e) => onChange({ ...value, day: e.target.value })} />
      </Field>
      <Field label={`Time (${timezone})`}>
        <Input type="time" step={300} value={value.time} onChange={(e) => onChange({ ...value, time: e.target.value })} />
      </Field>
    </div>
  )
}
