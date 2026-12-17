import clsx from 'clsx'
import type { LucideIcon } from 'lucide-react'
import { Loader2 } from 'lucide-react'
import type { ButtonHTMLAttributes, ReactNode } from 'react'

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  size?: 'md' | 'sm'
  icon?: LucideIcon
  loading?: boolean
  children?: ReactNode
}

export function Button({ variant = 'secondary', size = 'md', icon: Icon, loading, children, className, disabled, type = 'button', ...rest }: Props) {
  const iconOnly = !children
  return (
    <button
      type={type}
      className={clsx('btn', `btn-${variant}`, size === 'sm' && 'btn-sm', iconOnly && 'btn-icon', className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <Loader2 size={18} className="spinner-icon" aria-hidden style={{ animation: 'spin 700ms linear infinite' }} /> : Icon ? <Icon size={18} aria-hidden /> : null}
      {children}
    </button>
  )
}
