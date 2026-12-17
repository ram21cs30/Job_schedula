import { motion } from 'framer-motion'
import { useId, useRef, type KeyboardEvent, type ReactNode } from 'react'

export interface TabItem {
  value: string
  label: string
  count?: number
  icon?: ReactNode
}

interface Props {
  items: TabItem[]
  value: string
  onChange: (value: string) => void
  label: string
}

/** Accessible tabs: arrow keys move between them, the active one has an animated underline. */
export function Tabs({ items, value, onChange, label }: Props) {
  const groupId = useId()
  const refs = useRef<(HTMLButtonElement | null)[]>([])

  const onKeyDown = (event: KeyboardEvent, index: number) => {
    const last = items.length - 1
    const next = event.key === 'ArrowRight' ? (index === last ? 0 : index + 1) : event.key === 'ArrowLeft' ? (index === 0 ? last : index - 1) : event.key === 'Home' ? 0 : event.key === 'End' ? last : null
    if (next === null) return
    event.preventDefault()
    onChange(items[next].value)
    refs.current[next]?.focus()
  }

  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {items.map((item, index) => {
        const selected = item.value === value
        return (
          <button
            key={item.value}
            ref={(el) => { refs.current[index] = el }}
            role="tab"
            type="button"
            id={`${groupId}-${item.value}`}
            aria-selected={selected}
            aria-controls={`${groupId}-panel`}
            tabIndex={selected ? 0 : -1}
            className="tab"
            onClick={() => onChange(item.value)}
            onKeyDown={(e) => onKeyDown(e, index)}
          >
            {item.icon}
            {item.label}
            {item.count ? <span className="badge badge-info">{item.count}</span> : null}
            {selected ? <motion.span layoutId={`${groupId}-line`} className="tab-line" transition={{ type: 'spring', stiffness: 500, damping: 40 }} /> : null}
          </button>
        )
      })}
    </div>
  )
}

export function TabPanel({ children }: { children: ReactNode }) {
  return <div role="tabpanel">{children}</div>
}
