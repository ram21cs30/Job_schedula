import { motion } from 'framer-motion'
import { CalendarClock, LogIn } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Field, Input } from '@/components/ui/Fields'
import { FormError } from '@/components/ui/Feedback'
import { useAuth } from '@/context/AuthContext'

export function LoginPage() {
  const { login, error } = useAuth()
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    try {
      await login(password)
    } catch {
      setPassword('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login">
      <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} style={{ width: '100%', display: 'grid', placeItems: 'center' }}>
        <Card>
          <form className="stack" onSubmit={submit}>
            <div className="row">
              <span className="brand-mark"><CalendarClock size={20} aria-hidden /></span>
              <div>
                <h1 style={{ fontSize: '1.4rem' }}>Job Scheduler</h1>
                <p className="muted">Sign in to continue.</p>
              </div>
            </div>
            <Field label="Password" required>
              <Input type="password" autoComplete="current-password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            {error ? <FormError error={new Error(error)} /> : null}
            <Button type="submit" variant="primary" icon={LogIn} loading={busy} disabled={!password}>
              Sign in
            </Button>
          </form>
        </Card>
      </motion.div>
    </div>
  )
}
