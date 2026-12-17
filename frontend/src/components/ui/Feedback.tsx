import clsx from 'clsx'
import { AlertTriangle, CheckCircle2, Info, Inbox, XCircle, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError } from '@/api/client'
import { Button } from './Button'

export function Spinner({ label = 'Loading' }: { label?: string }) {
  return <span className="spinner" role="status" aria-label={label} />
}

export function Skeleton({ height = 16, width = '100%' }: { height?: number; width?: number | string }) {
  return <div className="skeleton" style={{ height, width }} aria-hidden />
}

export function LoadingBlock({ rows = 3 }: { rows?: number }) {
  return (
    <div className="stack-sm" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} height={22} width={`${100 - i * 12}%`} />
      ))}
    </div>
  )
}

const ICONS: Record<string, LucideIcon> = { info: Info, warning: AlertTriangle, error: XCircle, success: CheckCircle2 }

interface BannerProps {
  kind?: 'info' | 'warning' | 'error' | 'success'
  children: ReactNode
  to?: string | null
  linkLabel?: string
  className?: string
}

export function Banner({ kind = 'info', children, to, linkLabel = 'Open', className }: BannerProps) {
  const Icon = ICONS[kind]
  return (
    <div className={clsx('banner', `banner-${kind}`, className)} role={kind === 'error' ? 'alert' : 'status'}>
      <Icon size={20} aria-hidden />
      <div style={{ flex: 1 }}>{children}</div>
      {to ? <Link to={to}>{linkLabel}</Link> : null}
    </div>
  )
}

export function EmptyState({ icon: Icon = Inbox, title, children, action }: { icon?: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <Icon size={36} aria-hidden />
      <h3>{title}</h3>
      {children ? <p>{children}</p> : null}
      {action}
    </div>
  )
}

/** Shown when a page cannot load its data. Explains what to do, with a retry button. */
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof ApiError ? error.message : 'Something went wrong while loading.'
  return (
    <Banner kind="error">
      <div className="row-between">
        <span>{message}</span>
        {onRetry ? <Button size="sm" onClick={onRetry}>Try again</Button> : null}
      </div>
    </Banner>
  )
}

/** Inline error under a form, from a failed save. */
export function FormError({ error }: { error: unknown }) {
  if (!error) return null
  const message = error instanceof Error && error.message ? error.message : 'Something went wrong.'
  return (
    <div className="banner banner-error" role="alert">
      <XCircle size={20} aria-hidden />
      <div style={{ overflowWrap: 'anywhere' }}>{message}</div>
    </div>
  )
}
