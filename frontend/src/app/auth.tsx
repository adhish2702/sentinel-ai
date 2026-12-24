import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSyncExternalStore, type ReactNode } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router'
import { q } from '@/api/queries'
import { tokenStore } from '@/api/token'
import { ErrorNote } from '@/components/ui/States'
import type { TokenOut } from '@/types/api'

export const useToken = () => useSyncExternalStore(tokenStore.subscribe, tokenStore.get)

export function useSession() {
  const token = useToken()
  const client = useQueryClient()
  const { data: user, error, refetch } = useQuery({ ...q.me(), enabled: !!token })
  return {
    token,
    user,
    error,
    refetch,
    isAdmin: user?.role === 'admin',
    signIn(result: TokenOut) {
      client.clear()
      client.setQueryData(q.me().queryKey, result.user)
      tokenStore.set(result.access_token)
    },
    /** Same person, new token: a password change invalidates every earlier one. */
    replaceToken(result: TokenOut) {
      tokenStore.set(result.access_token)
      client.setQueryData(q.me().queryKey, result.user)
    },
    signOut() {
      tokenStore.clear('signed_out')
      client.clear()
    },
  }
}

export const signInPath = (pathname: string, search = '') =>
  `/sign-in?next=${encodeURIComponent(`${pathname}${search}`)}`

/** Sends signed-out visitors to the sign-in page and remembers where they were going. */
export function RequireAuth({ children }: { children?: ReactNode }) {
  const { token, user, error, refetch } = useSession()
  const location = useLocation()
  if (!token) {
    const left = tokenStore.endedBecause() === 'signed_out'
    return <Navigate to={left ? '/' : signInPath(location.pathname, location.search)} replace />
  }
  if (!user && error)
    return (
      <div className="mx-auto max-w-xl p-8">
        <ErrorNote error={error} what="your account" onRetry={() => void refetch()} />
      </div>
    )
  return children ?? <Outlet />
}

export const ADMIN_ONLY = 'Only administrators can do this.'
