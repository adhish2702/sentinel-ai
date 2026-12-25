import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { SearchDialog } from './Search'

const messi = { id: 530, name: 'Lionel Messi', position: 'Right Wing', position_group: 'FW', team: { id: 153, name: 'Barcelona' } }

function show(props: { onClose?: () => void; onPick?: (name: string) => void } = {}, status = 200) {
  vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
    const url = String(input instanceof Request ? input.url : input)
    if (status !== 200) return Promise.resolve(Response.json({ detail: 'Unavailable' }, { status }))
    return Promise.resolve(Response.json(url.includes('/players') ? { items: [messi], total: 1, page: 1, page_size: 5 } : []))
  })
  const router = createMemoryRouter(
    [
      { path: '/', element: <SearchDialog onClose={props.onClose ?? (() => {})} onPick={props.onPick} /> },
      { path: '*', element: <p>Opened</p> },
    ],
    { initialEntries: ['/'] },
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}
const box = () => screen.getByRole('combobox', { hidden: true })

afterEach(() => vi.unstubAllGlobals())

test('finds a page by name and opens it with Enter', async () => {
  const onClose = vi.fn()
  const router = show({ onClose })
  fireEvent.change(box(), { target: { value: 'scout' } })
  expect(screen.getByRole('option', { name: /Scouting Centre/, hidden: true })).toHaveAttribute('aria-selected', 'true')
  fireEvent.keyDown(box(), { key: 'Enter' })
  expect(await screen.findByText('Opened')).toBeInTheDocument()
  expect(router.state.location.pathname).toBe('/scouting')
  expect(onClose).toHaveBeenCalledOnce()
})

test('hands over a name instead of opening a page when the caller asks for it', async () => {
  const onPick = vi.fn()
  const router = show({ onPick })
  expect(screen.queryAllByRole('option', { hidden: true })).toHaveLength(0)
  fireEvent.change(box(), { target: { value: 'messi' } })
  fireEvent.click(await screen.findByRole('option', { name: /Lionel Messi/, hidden: true }))
  expect(onPick).toHaveBeenCalledWith('Lionel Messi')
  expect(router.state.location.pathname).toBe('/')
})

test('says that the search failed instead of claiming that nothing matches', async () => {
  show({}, 503)
  fireEvent.change(box(), { target: { value: 'messi' } })
  expect(await screen.findByText(/not available right now/)).toBeInTheDocument()
  expect(screen.queryByText(/Nothing matches/)).not.toBeInTheDocument()
})
