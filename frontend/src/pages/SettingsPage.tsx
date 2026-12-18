import { useSearchParams } from 'react-router-dom'
import { PageHeader } from '@/components/layout/PageHeader'
import { Tabs } from '@/components/ui/Tabs'
import { AiPanel } from '@/features/settings/AiPanel'
import { AutomationPanel } from '@/features/settings/AutomationPanel'
import { CanvaPanel } from '@/features/settings/CanvaPanel'
import { DiscoveryPanel } from '@/features/settings/DiscoveryPanel'
import { LinkedInPanel } from '@/features/settings/LinkedInPanel'
import { MediaLibraryPanel } from '@/features/settings/MediaLibraryPanel'
import { MetaPanel } from '@/features/settings/MetaPanel'
import { MaintenancePanel } from '@/features/settings/MaintenancePanel'
import { SchedulePanel } from '@/features/settings/SchedulePanel'

const TABS = [
  { value: 'discovery', label: 'Job discovery' },
  { value: 'schedule', label: 'Schedule' },
  { value: 'automation', label: 'Automation' },
  { value: 'ai', label: 'AI model' },
  { value: 'linkedin', label: 'LinkedIn' },
  { value: 'canva', label: 'Canva' },
  { value: 'media-library', label: 'Image library' },
  { value: 'meta', label: 'Instagram and Facebook' },
  { value: 'maintenance', label: 'Maintenance' },
]

export function SettingsPage() {
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab') ?? 'discovery'
  const tab = TABS.some((t) => t.value === requested) ? requested : 'discovery'

  return (
    <>
      <PageHeader title="Settings" description="Everything here can be changed without touching code." />
      <Tabs label="Settings sections" value={tab} onChange={(value) => setParams({ tab: value })} items={TABS} />
      {tab === 'discovery' && <DiscoveryPanel />}
      {tab === 'schedule' && <SchedulePanel />}
      {tab === 'automation' && <AutomationPanel />}
      {tab === 'ai' && <AiPanel />}
      {tab === 'linkedin' && <LinkedInPanel />}
      {tab === 'canva' && <CanvaPanel />}
      {tab === 'media-library' && <MediaLibraryPanel />}
      {tab === 'meta' && <MetaPanel />}
      {tab === 'maintenance' && <MaintenancePanel />}
    </>
  )
}
