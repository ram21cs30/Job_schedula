import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, ApiError, setAuthToken, setUnauthorizedHandler } from '@/api/client'
import type { AuthStatus } from '@/api/types'

// Context API: who is signed in. Only matters when DASHBOARD_PASSWORD is set in .env.

type Phase = 'checking' | 'login' | 'ready' | 'unreachable'
interface AuthValue {
  phase: Phase
  passwordRequired: boolean
  error: string | null
  login: (password: string) => Promise<void>
  logout: () => void
  retry: () => void
}

const TOKEN_KEY = 'auth.token'
const AuthContext = createContext<AuthValue | null>(null)

function savedToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [phase, setPhase] = useState<Phase>('checking')
  const [passwordRequired, setPasswordRequired] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)

  const logout = useCallback(() => {
    setAuthToken(null)
    try {
      sessionStorage.removeItem(TOKEN_KEY)
    } catch {
      /* nothing to remove */
    }
    queryClient.clear()
    setPhase('login')
  }, [queryClient])

  useEffect(() => {
    setUnauthorizedHandler(logout)
    return () => setUnauthorizedHandler(null)
  }, [logout])

  useEffect(() => {
    let cancelled = false
    setAuthToken(savedToken())
    setPhase('checking')
    api
      .get<AuthStatus>('/api/auth/status')
      .then((status) => {
        if (cancelled) return
        setPasswordRequired(status.password_required)
        setPhase(status.authenticated ? 'ready' : 'login')
      })
      .catch(() => !cancelled && setPhase('unreachable'))
    return () => {
      cancelled = true
    }
  }, [attempt])

  const login = useCallback(async (password: string) => {
    setError(null)
    try {
      const { token } = await api.post<{ token: string }>('/api/auth/login', { password })
      setAuthToken(token)
      try {
        sessionStorage.setItem(TOKEN_KEY, token)
      } catch {
        /* the session lasts until the tab is closed or reloaded */
      }
      setPhase('ready')
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not sign in.')
      throw e
    }
  }, [])

  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  const value = useMemo(
    () => ({ phase, passwordRequired, error, login, logout, retry }),
    [phase, passwordRequired, error, login, logout, retry],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}
