export function truncate(text: string, max: number): string {
  const flat = text.replace(/\s+/g, ' ').trim()
  return flat.length <= max ? flat : `${flat.slice(0, max - 1).trimEnd()}…`
}

export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n} ${n === 1 ? word : many}`
}

export function bytes(n: number | null | undefined): string {
  if (!n) return 'n/a'
  return n > 1_000_000 ? `${(n / 1_000_000).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1000))} KB`
}

export function labelOf(value: string): string {
  return value.replace(/_/g, ' ')
}

export function listToText(list: string[]): string {
  return list.join('\n')
}

/** Lines or comma separated text -> clean list. */
export function textToList(text: string): string[] {
  return text
    .split(/[\n,]/)
    .map((s) => s.trim())
    .filter(Boolean)
}
