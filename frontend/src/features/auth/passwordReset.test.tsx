import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { tokenStore } from '@/api/token'
import { ToastProvider } from '@/components/ui/Toast'
import ForgotPasswordPage from './ForgotPasswordPage'
import ResetPasswordPage from './ResetPasswordPage'
import SignInPage from './SignInPage'

const user = { id: 1, email: 'a@example.com', display_name: 'A', role: 'analyst', is_active: true, preferences: {}, created_at: '2026-01-01T00:00:00Z' }

/** Shows the page at `path` and answers every request with `body`. Returns the requests that were sent. */
function open(path: string, status = 200, body: unknown = {}) {
  const sent: { url: string; body: unknown }[] = []
  vi.stubGlobal('fetch', (url: string, init: RequestInit) => {
    sent.push({ url, body: JSON.parse(init.body as string) })
    return Promise.resolve(Response.json(body, { status }))
  })
  const routes = [
    { path: '/sign-in', element: <SignInPage /> },
    { path: '/forgot-password', element: <ForgotPasswordPage /> },
    { path: '/reset-password', element: <ResetPasswordPage /> },
    { path: '/dashboard', element: <p>The dashboard</p> },
  ]
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </QueryClientProvider>,
  )
  return { sent, router }
}
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
const press = (name: string) => fireEvent.click(screen.getByRole('button', { name }))

beforeEach(() => sessionStorage.clear())
afterEach(() => vi.unstubAllGlobals())

test('the address typed on the sign-in form is taken along and a link is asked for it', async () => {
  const { sent } = open('/sign-in', 202, { sends_email: true, valid_minutes: 30 })
  type('Email', 'a@example.com')
  fireEvent.click(screen.getByRole('link', { name: 'Forgot your password?' }))
  expect(await screen.findByLabelText('Email')).toHaveValue('a@example.com')
  press('Send reset link')
  const answer = await screen.findByRole('group', { name: 'Request sent' })
  expect(answer).toHaveTextContent('a link is on its way')
  expect(answer).toHaveFocus()
  expect(sent).toEqual([{ url: '/api/v1/auth/forgot-password', body: { email: 'a@example.com' } }])
})

test('without a mail server the page says where the link is instead of promising a message', async () => {
  open('/forgot-password', 202, { sends_email: false, valid_minutes: 30 })
  type('Email', 'a@example.com')
  press('Send reset link')
  const answer = await screen.findByRole('group', { name: 'Request sent' })
  expect(answer).toHaveTextContent('not set up to send email')
  expect(answer).toHaveTextContent('outbox')
})

test('a new password is checked, sent with the token of the link and signs in', async () => {
  const { sent, router } = open('/reset-password#token=abc.def', 200, { access_token: 'fresh', token_type: 'bearer', expires_in: 60, user })
  type('New password', 'short')
  type('New password again', 'other')
  press('Change password')
  expect(screen.getByText('Use at least 10 characters.')).toBeInTheDocument()
  expect(screen.getByText('The two passwords differ.')).toBeInTheDocument()
  expect(sent).toEqual([])

  type('New password', 'long-enough-now')
  type('New password again', 'long-enough-now')
  press('Change password')
  expect(await screen.findByText('The dashboard')).toBeInTheDocument()
  expect(sent).toEqual([{ url: '/api/v1/auth/reset-password', body: { token: 'abc.def', new_password: 'long-enough-now' } }])
  expect(tokenStore.get()).toBe('fresh')
  expect(router.state.location.hash).toBe('')
})

test('a used link and an incomplete link both lead to a new one', async () => {
  open('/reset-password#token=old', 422, { detail: 'This link has expired or was already used.' })
  type('New password', 'long-enough-now')
  type('New password again', 'long-enough-now')
  press('Change password')
  expect(await screen.findByRole('alert')).toHaveTextContent('already used')
  expect(screen.getByRole('link', { name: 'Get a new link' })).toHaveAttribute('href', '/forgot-password')
})

test('a link without its token says so and offers no form', () => {
  open('/reset-password')
  expect(screen.getByRole('alert')).toHaveTextContent('incomplete')
  expect(screen.queryByRole('button', { name: 'Change password' })).toBeNull()
})
