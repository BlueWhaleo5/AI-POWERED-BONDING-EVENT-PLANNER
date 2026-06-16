"use client"

import { createContext, useContext, useState, useEffect, useCallback, ReactNode } from "react"
import { storeAuth, clearAuth, getStoredToken, getStoredUser } from "@/lib/api"
import { useRouter } from "next/navigation"

interface User {
  id: string
  email: string
  full_name: string | null
  role: string
  org_id: string
  avatar_url: string | null
}

interface AuthContextType {
  user: User | null
  token: string | null
  isLoading: boolean
  signIn: (tokenData: any) => void
  signOut: () => void
}

const AuthContext = createContext<AuthContextType | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [token, setToken] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const router = useRouter()

  useEffect(() => {
    // Load from localStorage on mount
    const storedToken = getStoredToken()
    const storedUser = getStoredUser()
    if (storedToken && storedUser) {
      setToken(storedToken)
      setUser(storedUser)
    }
    setIsLoading(false)
  }, [])

  const signIn = useCallback((tokenData: any) => {
    const userData: User = {
      id: tokenData.user_id,
      email: tokenData.email || "",
      full_name: tokenData.full_name || null,
      role: tokenData.role,
      org_id: tokenData.org_id,
      avatar_url: tokenData.avatar_url || null,
    }
    storeAuth(tokenData.access_token, userData)
    setToken(tokenData.access_token)
    setUser(userData)
  }, [])

  const signOut = useCallback(() => {
    clearAuth()
    setToken(null)
    setUser(null)
    router.push("/login")
  }, [router])

  return (
    <AuthContext.Provider value={{ user, token, isLoading, signIn, signOut }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider")
  return ctx
}
