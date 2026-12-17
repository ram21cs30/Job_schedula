import { motion } from 'framer-motion'

interface Bar {
  label: string
  value: number
}

/** Horizontal bars. The numbers are written next to the bars, so colour is never the only signal. */
export function BarChart({ bars, caption }: { bars: Bar[]; caption: string }) {
  const max = Math.max(1, ...bars.map((b) => b.value))
  return (
    <div className="bars" role="img" aria-label={`${caption}: ${bars.map((b) => `${b.label} ${b.value}`).join(', ')}`}>
      {bars.map((bar, i) => (
        <div className="bar-row" key={`${bar.label}-${i}`}>
          <span className="bar-label" title={bar.label}>{bar.label}</span>
          <div className="bar-track">
            <motion.div className="bar-fill" initial={{ width: 0 }} animate={{ width: `${(bar.value / max) * 100}%` }} transition={{ duration: 0.5, delay: i * 0.04, ease: 'easeOut' }} />
          </div>
          <span className="num">{bar.value.toLocaleString('en-IN')}</span>
        </div>
      ))}
    </div>
  )
}
