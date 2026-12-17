import clsx from 'clsx'
import { labelOf } from '@/lib/format'

type Kind = 'ok' | 'warn' | 'bad' | 'info' | 'mute'

// One colour per meaning, so the same word always looks the same everywhere.
const KIND_OF: Record<string, Kind> = {
  published: 'ok', approved: 'ok', verified: 'ok', success: 'ok', posted: 'ok', connected: 'ok', ready: 'ok',
  scheduled: 'info', new: 'info', reviewed: 'info', publishing: 'info', generated: 'info',
  pending_approval: 'warn', pending: 'warn', duplicate: 'warn',
  failed: 'bad', rejected: 'bad', error: 'bad',
  draft: 'mute', expired: 'mute', cancelled: 'mute', unverified: 'mute',
}

export function Badge({ value, kind, label }: { value: string; kind?: Kind; label?: string }) {
  return <span className={clsx('badge', `badge-${kind ?? KIND_OF[value] ?? 'mute'}`)}>{label ?? labelOf(value)}</span>
}
