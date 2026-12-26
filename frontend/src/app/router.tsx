import type { ComponentType } from 'react'
import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'
import { isNativeApp } from '@/lib/device'
import { RequireAuth } from './auth'
import { NotFound, RouteError } from './RouteError'

type Module = { default: ComponentType }

/**
 * A rejected `lazy` leaves its mark on the route, and React Router then draws nothing below the first
 * such route: the whole app goes blank. So a failed download becomes a page that throws while drawing,
 * which the nearest `errorElement` shows inside the navigation.
 */
export const page = (load: () => Promise<Module>) => async () => {
  try {
    return { Component: (await load()).default }
  } catch (error) {
    return {
      Component: () => {
        throw error
      },
    }
  }
}

function LoadingPage() {
  return (
    <p role="status" className="p-8 text-sm text-ink-3">
      Loading
    </p>
  )
}

const app: RouteObject[] = [
  { path: 'dashboard', lazy: page(() => import('@/features/dashboard/DashboardPage')) },
  { path: 'matches', lazy: page(() => import('@/features/matches/MatchListPage')) },
  { path: 'matches/:id', lazy: page(() => import('@/features/matches/MatchPage')) },
  { path: 'teams/:id', lazy: page(() => import('@/features/teams/TeamPage')) },
  { path: 'predict', lazy: page(() => import('@/features/predict/PredictPage')) },
  { path: 'players', lazy: page(() => import('@/features/players/PlayersPage')) },
  { path: 'players/:id', lazy: page(() => import('@/features/players/PlayerPage')) },
  { path: 'compare', lazy: page(() => import('@/features/compare/ComparePage')) },
  { path: 'scouting', lazy: page(() => import('@/features/scouting/ScoutingPage')) },
  { path: 'video', lazy: page(() => import('@/features/video/VideoListPage')) },
  { path: 'video/:id', lazy: page(() => import('@/features/video/VideoPage')) },
  { path: 'analyst', lazy: page(() => import('@/features/analyst/AnalystPage')) },
  { path: 'analyst/:id', lazy: page(() => import('@/features/analyst/AnalystPage')) },
  { path: 'explainability', lazy: page(() => import('@/features/explain/ExplainPage')) },
  { path: 'outliers', lazy: page(() => import('@/features/anomalies/OutliersPage')) },
  { path: 'models', lazy: page(() => import('@/features/models/ModelsPage')) },
  { path: 'monitoring', lazy: page(() => import('@/features/monitoring/MonitoringPage')) },
  { path: 'datasets', lazy: page(() => import('@/features/datasets/DatasetsPage')) },
  { path: 'datasets/:id', lazy: page(() => import('@/features/datasets/DatasetPage')) },
  { path: 'settings', lazy: page(() => import('@/features/settings/SettingsPage')) },
  { path: 'anomalies', element: <Navigate to="/outliers" replace /> },
]

export const routes: RouteObject[] = [
  { path: '/', lazy: page(() => import('@/features/landing/LandingPage')) },
  { path: '/sign-in', lazy: page(() => import('@/features/auth/SignInPage')) },
  { path: '/forgot-password', lazy: page(() => import('@/features/auth/ForgotPasswordPage')) },
  { path: '/reset-password', lazy: page(() => import('@/features/auth/ResetPasswordPage')) },
  { path: '/register', lazy: page(() => import('@/features/auth/RegisterPage')) },
  { path: '/phone', lazy: page(() => import('@/features/phone/PhonePage')) },
  {
    element: <RequireAuth />,
    children: [
      {
        lazy: page(() => import('./Shell')),
        children: app.map((route) => ({ ...route, errorElement: <RouteError /> }) as RouteObject),
      },
    ],
  },
  { path: '*', element: <NotFound /> },
].map((route) => ({ errorElement: <RouteError />, HydrateFallback: LoadingPage, ...route }) as RouteObject)

/** The Android app brings its pages along, so it first has to find the computer that answers. */
export const nativeRoutes: RouteObject[] = [
  {
    lazy: page(() => import('@/features/phone/ServerGate')),
    HydrateFallback: LoadingPage,
    errorElement: <RouteError />,
    children: [{ path: '/connect', lazy: page(() => import('@/features/phone/ConnectPage')), errorElement: <RouteError /> }, ...routes],
  },
]

export const createRouter = () => createBrowserRouter(isNativeApp() ? nativeRoutes : routes)
