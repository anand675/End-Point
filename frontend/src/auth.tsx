import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { get, post, setAuthLostHandler, tokens } from './api'
import type { User } from './types'

interface AuthCtx {
  user: User | null
  loading: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
}

const Ctx = createContext<AuthCtx | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(!!tokens.access)

  const logout = useCallback(() => { tokens.clear(); setUser(null) }, [])

  useEffect(() => {
    setAuthLostHandler(() => setUser(null))
    if (!tokens.access) return
    get<User>('/auth/me/').then(setUser).catch(() => tokens.clear()).finally(() => setLoading(false))
  }, [])

  const login = useCallback(async (username: string, password: string) => {
    const d = await post<{ access: string; refresh: string; user: User }>('/auth/login/', { username, password })
    tokens.set(d.access, d.refresh)
    setUser(d.user)
  }, [])

  const value = useMemo(() => ({ user, loading, login, logout }), [user, loading, login, logout])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuth() {
  const c = useContext(Ctx)
  if (!c) throw new Error('useAuth outside AuthProvider')
  return c
}
