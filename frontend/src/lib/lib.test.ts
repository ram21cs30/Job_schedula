import { bytes, labelOf, listToText, plural, textToList, truncate } from './format'
import { formatDate, formatDateTime, formatTime, isoToZoned, relative, zonedToIso, zoneOffsetMinutes } from './time'

describe('time helpers', () => {
  it('knows India is 5.5 hours ahead of UTC', () => {
    expect(zoneOffsetMinutes(new Date('2026-11-30T00:00:00Z'), 'Asia/Kolkata')).toBe(330)
    expect(zoneOffsetMinutes(new Date('2026-11-30T00:00:00Z'), 'UTC')).toBe(0)
  })

  it('turns a wall-clock time in India into the right UTC moment', () => {
    expect(zonedToIso('2026-12-01', '11:00', 'Asia/Kolkata')).toBe('2026-12-01T05:30:00.000Z')
    expect(zonedToIso('2026-12-01', '00:15', 'Asia/Kolkata')).toBe('2026-11-30T18:45:00.000Z') // the day before in UTC
  })

  it('follows daylight saving time', () => {
    expect(zonedToIso('2026-07-01', '09:00', 'America/New_York')).toBe('2026-07-01T13:00:00.000Z')
    expect(zonedToIso('2026-12-01', '09:00', 'America/New_York')).toBe('2026-12-01T14:00:00.000Z')
  })

  it('round trips', () => {
    for (const zone of ['Asia/Kolkata', 'UTC', 'America/New_York', 'Pacific/Auckland']) {
      const iso = zonedToIso('2026-12-24', '17:45', zone)
      expect(isoToZoned(iso, zone)).toEqual({ day: '2026-12-24', time: '17:45' })
    }
  })

  it('shows a UTC moment on the wall clock of the chosen timezone', () => {
    expect(isoToZoned('2026-12-01T05:30:00+00:00', 'Asia/Kolkata')).toEqual({ day: '2026-12-01', time: '11:00' })
    expect(formatTime('2026-12-01T05:30:00Z', 'Asia/Kolkata')).toMatch(/11:00\s?am/i)
    expect(formatTime('2026-12-01T05:30:00Z', 'UTC')).toMatch(/05:30\s?am/i)
    expect(formatDate('2026-12-01T20:00:00Z', 'Asia/Kolkata')).toMatch(/02 Dec 2026/) // already tomorrow in India
    expect(formatDateTime('2026-12-01T05:30:00Z', 'Asia/Kolkata')).toMatch(/01 Dec 2026/)
  })

  it('does not crash on an unknown timezone or empty value', () => {
    expect(formatDateTime('2026-12-01T05:30:00Z', 'Mars/Base')).toMatch(/2026/)
    expect(formatDateTime(null, 'UTC')).toBe('')
    expect(formatDate(undefined, 'UTC')).toBe('')
  })

  it('describes time in plain words', () => {
    const now = Date.parse('2026-11-30T12:00:00Z')
    expect(relative('2026-11-30T15:00:00Z', now)).toBe('in 3 hours')
    expect(relative('2026-11-28T12:00:00Z', now)).toBe('2 days ago')
    expect(relative('2026-11-30T12:01:00Z', now)).toBe('in 1 minute')
    expect(relative('2026-11-30T12:00:10Z', now)).toBe('in under a minute')
    expect(relative('2026-11-30T11:59:50Z', now)).toBe('just now')
  })
})

describe('format helpers', () => {
  it('shortens text on a word boundary-safe way', () => {
    expect(truncate('short', 10)).toBe('short')
    expect(truncate('a  long\n text here', 9)).toBe('a long t…')
    expect(truncate('x'.repeat(50), 10)).toHaveLength(10)
  })
  it('pluralises', () => {
    expect(plural(1, 'job')).toBe('1 job')
    expect(plural(3, 'job')).toBe('3 jobs')
    expect(plural(2, 'person', 'people')).toBe('2 people')
  })
  it('formats sizes and labels', () => {
    expect(bytes(null)).toBe('n/a')
    expect(bytes(2_500_000)).toBe('2.5 MB')
    expect(bytes(4_000)).toBe('4 KB')
    expect(labelOf('pending_approval')).toBe('pending approval')
  })
  it('converts between lines and lists', () => {
    expect(textToList('react, java\n  python ,,\n')).toEqual(['react', 'java', 'python'])
    expect(listToText(['a', 'b'])).toBe('a\nb')
    expect(textToList('')).toEqual([])
  })
})
