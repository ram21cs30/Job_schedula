import { createContext, useContext, useMemo, type ReactNode } from 'react'
import { useSetting } from '@/api/hooks'
import { formatDate, formatDateTime, formatTime } from '@/lib/time'

// Context API: the timezone you chose in Settings is needed to show every time correctly.

interface AppConfigValue {
  timezone: string
  dateTime: (iso: string | null | undefined) => string
  date: (iso: string | null | undefined) => string
  time: (iso: string | null | undefined) => string
}

const DEFAULT_ZONE = 'Asia/Kolkata'
const AppConfigContext = createContext<AppConfigValue>({
  timezone: DEFAULT_ZONE,
  dateTime: (iso) => formatDateTime(iso, DEFAULT_ZONE),
  date: (iso) => formatDate(iso, DEFAULT_ZONE),
  time: (iso) => formatTime(iso, DEFAULT_ZONE),
})

export function AppConfigProvider({ children }: { children: ReactNode }) {
  const { data } = useSetting('schedule')
  const timezone = data?.timezone ?? DEFAULT_ZONE
  const value = useMemo<AppConfigValue>(
    () => ({
      timezone,
      dateTime: (iso) => formatDateTime(iso, timezone),
      date: (iso) => formatDate(iso, timezone),
      time: (iso) => formatTime(iso, timezone),
    }),
    [timezone],
  )
  return <AppConfigContext.Provider value={value}>{children}</AppConfigContext.Provider>
}

export const useAppConfig = () => useContext(AppConfigContext)
