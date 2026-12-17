import { DatabaseBackup, HeartPulse, Trash } from 'lucide-react'
import { useState } from 'react'
import { useBackup, useIntegrity, useMaintenanceStats, usePruneLogs } from '@/api/hooks'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader, Stat } from '@/components/ui/Card'
import { Banner, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Field, Input } from '@/components/ui/Fields'
import { useToast } from '@/hooks/useToast'
import { bytes } from '@/lib/format'

export function MaintenancePanel() {
  const stats = useMaintenanceStats()
  const backup = useBackup()
  const integrity = useIntegrity()
  const prune = usePruneLogs()
  const toast = useToast()
  const [days, setDays] = useState('90')

  if (stats.isPending) return <LoadingBlock rows={4} />
  if (stats.error) return <ErrorState error={stats.error} onRetry={() => stats.refetch()} />
  const s = stats.data

  return (
    <div className="stack">
      <div className="grid grid-5">
        <Stat label="Database size" value={bytes(s.size_bytes)} />
        <Stat label="Jobs" value={s.jobs} />
        <Stat label="Posts" value={s.posts} />
        <Stat label="Published" value={s.published} />
        <Stat label="Log rows" value={s.logs} />
      </div>
      <Card>
        <CardHeader title="Backup and health">The last 14 backups are kept in data/backups. A backup is a safe copy made while the app runs.</CardHeader>
        <div className="row">
          <Button icon={DatabaseBackup} loading={backup.isPending} onClick={() => backup.mutate(undefined, { onSuccess: (r) => toast.success('Backup saved', r.path) })}>Back up the database now</Button>
          <Button icon={HeartPulse} loading={integrity.isPending} onClick={() => integrity.mutate()}>Check database health</Button>
        </div>
        <div style={{ marginTop: 12 }}>
          <FormError error={backup.error ?? integrity.error} />
          {integrity.data && <Banner kind={integrity.data.result === 'ok' ? 'success' : 'error'}>Integrity check: {integrity.data.result}</Banner>}
        </div>
      </Card>
      <Card>
        <CardHeader title="Clean old logs">Only log rows are removed. Jobs, posts and history are never touched.</CardHeader>
        <form className="row" style={{ alignItems: 'flex-end' }} onSubmit={(e) => { e.preventDefault(); prune.mutate(Number(days), { onSuccess: (r) => toast.success('Logs cleaned', `${r.removed} row(s) removed`) }) }}>
          <Field label="Delete logs older than (days)"><Input type="number" min={7} max={3650} value={days} onChange={(e) => setDays(e.target.value)} /></Field>
          <Button type="submit" icon={Trash} loading={prune.isPending}>Clean old logs</Button>
        </form>
        <div style={{ marginTop: 12 }}><FormError error={prune.error} /></div>
      </Card>
    </div>
  )
}
