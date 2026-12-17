import { AnimatePresence, motion } from 'framer-motion'
import { CheckCircle2, Info, X, XCircle } from 'lucide-react'
import { useEffect } from 'react'
import { useAppDispatch, useAppSelector } from '@/store'
import { dismissToast, type Toast } from '@/store/toastsSlice'
import { Button } from './Button'

const ICON = { success: CheckCircle2, error: XCircle, info: Info }

function ToastItem({ toast }: { toast: Toast }) {
  const dispatch = useAppDispatch()
  const Icon = ICON[toast.kind]

  useEffect(() => {
    const timer = setTimeout(() => dispatch(dismissToast(toast.id)), toast.kind === 'error' ? 9000 : 4500)
    return () => clearTimeout(timer)
  }, [dispatch, toast.id, toast.kind])

  return (
    <motion.div
      layout
      className={`toast toast-${toast.kind}`}
      role={toast.kind === 'error' ? 'alert' : 'status'}
      initial={{ opacity: 0, x: 40 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 40, transition: { duration: 0.15 } }}
    >
      <Icon size={20} aria-hidden style={{ marginTop: 2, color: toast.kind === 'error' ? 'var(--danger)' : toast.kind === 'success' ? 'var(--accent)' : 'var(--primary)' }} />
      <div className="toast-body">
        <div className="toast-title">{toast.title}</div>
        {toast.message ? <div className="toast-msg">{toast.message}</div> : null}
      </div>
      <Button variant="ghost" size="sm" icon={X} aria-label="Dismiss" onClick={() => dispatch(dismissToast(toast.id))} />
    </motion.div>
  )
}

export function Toasts() {
  const toasts = useAppSelector((s) => s.toasts)
  return (
    <div className="toast-host" aria-live="polite">
      <AnimatePresence initial={false}>
        {toasts.map((toast) => (
          <ToastItem key={toast.id} toast={toast} />
        ))}
      </AnimatePresence>
    </div>
  )
}
