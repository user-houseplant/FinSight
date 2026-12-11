import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { apiRequest, registerTokenObserver, setApiAccessToken } from '../lib/api'
import type { AuthResponse, DataMode, User } from '../types/api'

interface AuthContextValue {
  user: User | null
  isLoading: boolean
  login: (email: string, password: string) => Promise<void>
  register: (payload: {
    email: string
    password: string
    full_name: string
    preferred_currency: string
  }) => Promise<void>
  logout: () => Promise<void>
  switchDataMode: (mode: DataMode) => Promise<void>
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    registerTokenObserver((token) => {
      if (!token) setUser(null)
    })

    let cancelled = false
    async function restoreSession() {
      try {
        const res = await apiRequest<AuthResponse>('/auth/refresh', { method: 'POST' }, false)
        if (!cancelled) {
          setApiAccessToken(res.access_token)
          setUser(res.user)
        }
      } catch {
        if (!cancelled) {
          setApiAccessToken(null)
          setUser(null)
        }
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }

    void restoreSession()
    return () => {
      cancelled = true
    }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const res = await apiRequest<AuthResponse>(
      '/auth/login',
      {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      },
      false,
    )
    setApiAccessToken(res.access_token)
    setUser(res.user)
  }, [])

  const register = useCallback(
    async (payload: {
      email: string
      password: string
      full_name: string
      preferred_currency: string
    }) => {
      const res = await apiRequest<AuthResponse>(
        '/auth/register',
        {
          method: 'POST',
          body: JSON.stringify(payload),
        },
        false,
      )
      setApiAccessToken(res.access_token)
      setUser(res.user)
    },
    [],
  )

  const logout = useCallback(async () => {
    try {
      await apiRequest<void>('/auth/logout', { method: 'POST' }, false)
    } finally {
      setApiAccessToken(null)
      setUser(null)
    }
  }, [])

  const switchDataMode = useCallback(async (mode: DataMode) => {
    const updatedUser = await apiRequest<User>('/workspace/mode', {
      method: 'POST',
      body: JSON.stringify({ mode }),
    })
    setUser(updatedUser)
  }, [])

  const refreshUser = useCallback(async () => {
    const me = await apiRequest<User>('/auth/me')
    setUser(me)
  }, [])

  return (
    <AuthContext.Provider
      value={{ user, isLoading, login, register, logout, switchDataMode, refreshUser }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
