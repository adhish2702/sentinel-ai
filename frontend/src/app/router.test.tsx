import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { createMemoryRouter, Outlet, RouterProvider, type RouteObject } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { tokenStore } from '@/api/token'
import { RouteError } from './RouteError'
import { page, routes } from './router'

const show = (tree: RouteObject[], path: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={createMemoryRouter(tree, { initialEntries: [path] })} />
    </QueryClientProvider>,
  )

const Frame = () => (
  <>
    <nav>Navigation</nav>
    <Outlet />
  </>
)

beforeEach(() => {
  sessionStorage.clear()
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => vi.unstubAllGlobals())

test('a page that cannot be downloaded shows an error inside the navigation', async () => {
  const broken = () => Promise.reject(new TypeError('Failed to fetch dynamically imported module: /x.js'))
  show(
    [
      {
        element: <Outlet />,
        children: [
          {
            lazy: page(() => Promise.resolve({ default: Frame })),
            children: [{ path: 'x', lazy: page(broken), errorElement: <RouteError /> }],
          },
        ],
      },
    ],
    '/x',
  )
  expect(await screen.findByText('This page stopped working')).toBeInTheDocument()
  expect(screen.getByText('Navigation')).toBeInTheDocument()
})

test('the start page leads signed-out visitors to the sign-in form', async () => {
  show(routes, '/')
  expect(await screen.findByLabelText('Password')).toBeInTheDocument()
})

test('every address leads to a page that loads', async () => {
  const lazy = (tree: RouteObject[]): RouteObject[] => tree.flatMap((route) => [...(route.lazy ? [route] : []), ...lazy(route.children ?? [])])
  const pages = lazy(routes)
  expect(pages.length).toBeGreaterThan(20)
  for (const route of pages) {
    const module = await (route.lazy as () => Promise<{ Component: { name: string } }>)()
    // `page` swaps a module that cannot be loaded for an unnamed component that throws.
    expect(module.Component.name, route.path).toMatch(/^[A-Z]/)
  }
}, 30_000)

test('a signed-in visitor sees the page inside the navigation', async () => {
  const user = { id: 1, email: 'a@example.com', display_name: 'A', role: 'analyst', is_active: true, preferences: {}, created_at: '2026-01-01T00:00:00Z' }
  vi.stubGlobal('fetch', () => Promise.resolve(Response.json(user)))
  tokenStore.set('token')
  show(routes, '/settings')
  expect(await screen.findByRole('heading', { name: 'Settings' })).toBeInTheDocument()
  expect(screen.getAllByText('Match Intelligence').length).toBeGreaterThan(0)
})
