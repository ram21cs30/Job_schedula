import { AppRoutes } from './App'
import { Button } from './components/ui/Button'
import { Card } from './components/ui/Card'
import { Spinner } from './components/ui/Feedback'
import { Toasts } from './components/ui/Toasts'
import { AppConfigProvider } from './context/AppConfigContext'
import { AuthProvider, useAuth } from './context/AuthContext'
import { LoginPage } from './pages/LoginPage'

function Gate() {
  const { phase, retry } = useAuth()
  if (phase === 'checking') {
    return (
      <div className="login">
        <Spinner label="Connecting" />
      </div>
    )
  }
  if (phase === 'unreachable') {
    return (
      <div className="login">
        <Card className="stack">
          <h1 style={{ fontSize: '1.4rem' }}>Cannot reach the server</h1>
          <p className="muted">The Python server is not answering. Start it with <span className="mono">python run.py all</span>, then try again.</p>
          <Button variant="primary" onClick={retry}>Try again</Button>
        </Card>
      </div>
    )
  }
  if (phase === 'login') return <LoginPage />
  return (
    <AppConfigProvider>
      <AppRoutes />
    </AppConfigProvider>
  )
}

export function Root() {
  return (
    <AuthProvider>
      <Gate />
      <Toasts />
    </AuthProvider>
  )
}
