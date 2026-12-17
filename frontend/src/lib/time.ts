// Dates are stored in UTC. You work in your own timezone (from Settings), which may differ from the
// browser's. These helpers convert between the two without any extra library.

function partsIn(date: Date, timeZone: string): Record<string, number> {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).formatToParts(date)
  const out: Record<string, number> = {}
  for (const p of parts) if (p.type !== 'literal') out[p.type] = Number(p.value)
  return out
}

/** Minutes the timezone is ahead of UTC at this moment (India is +330). */
export function zoneOffsetMinutes(date: Date, timeZone: string): number {
  const p = partsIn(date, timeZone)
  const asUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second)
  return Math.round((asUtc - Math.floor(date.getTime() / 1000) * 1000) / 60000)
}

/** A wall-clock time in a timezone ("2026-12-01", "11:00", "Asia/Kolkata") as a UTC ISO string. */
export function zonedToIso(day: string, time: string, timeZone: string): string {
  const [y, m, d] = day.split('-').map(Number)
  const [h, mi] = time.split(':').map(Number)
  const guess = Date.UTC(y, m - 1, d, h, mi)
  let result = guess - zoneOffsetMinutes(new Date(guess), timeZone) * 60000
  result = guess - zoneOffsetMinutes(new Date(result), timeZone) * 60000 // settles daylight-saving edges
  return new Date(result).toISOString()
}

/** The date and time a UTC moment has on the wall clock of a timezone. */
export function isoToZoned(iso: string, timeZone: string): { day: string; time: string } {
  const p = partsIn(new Date(iso), timeZone)
  const two = (n: number) => String(n).padStart(2, '0')
  return { day: `${p.year}-${two(p.month)}-${two(p.day)}`, time: `${two(p.hour)}:${two(p.minute)}` }
}

function safeZone(timeZone: string): string {
  try {
    new Intl.DateTimeFormat('en', { timeZone })
    return timeZone
  } catch {
    return 'UTC'
  }
}

export function formatDateTime(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return ''
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: safeZone(timeZone), day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: true,
  }).format(new Date(iso))
}

export function formatDate(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return ''
  return new Intl.DateTimeFormat('en-IN', { timeZone: safeZone(timeZone), day: '2-digit', month: 'short', year: 'numeric' }).format(new Date(iso))
}

export function formatTime(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return ''
  return new Intl.DateTimeFormat('en-IN', { timeZone: safeZone(timeZone), hour: '2-digit', minute: '2-digit', hour12: true }).format(new Date(iso))
}

/** "in 3 hours", "2 days ago". */
export function relative(iso: string, now: number = Date.now()): string {
  const diff = new Date(iso).getTime() - now
  const abs = Math.abs(diff)
  const units: [number, string][] = [[86_400_000, 'day'], [3_600_000, 'hour'], [60_000, 'minute']]
  for (const [size, name] of units) {
    if (abs >= size) {
      const n = Math.round(abs / size)
      const text = `${n} ${name}${n === 1 ? '' : 's'}`
      return diff >= 0 ? `in ${text}` : `${text} ago`
    }
  }
  return diff >= 0 ? 'in under a minute' : 'just now'
}
