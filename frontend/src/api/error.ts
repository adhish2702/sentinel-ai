export type ErrorKind =
  | 'network'
  | 'unauthenticated'
  | 'forbidden'
  | 'not_found'
  | 'conflict'
  | 'too_large'
  | 'wrong_type'
  | 'invalid'
  | 'unavailable'
  | 'server'

const KIND_BY_STATUS: Record<number, ErrorKind> = {
  400: 'invalid',
  401: 'unauthenticated',
  403: 'forbidden',
  404: 'not_found',
  409: 'conflict',
  413: 'too_large',
  415: 'wrong_type',
  422: 'invalid',
  503: 'unavailable',
}

const FALLBACK_TEXT: Record<ErrorKind, string> = {
  network: 'The server did not answer. Check that the API is running, then try again.',
  unauthenticated: 'Your session has ended. Sign in again.',
  forbidden: 'Your account does not have access to this action.',
  not_found: 'Nothing exists at this address.',
  conflict: 'This conflicts with something that already exists.',
  too_large: 'The file is larger than the server accepts.',
  wrong_type: 'The server does not accept this file type.',
  invalid: 'Some of the values were not accepted.',
  unavailable: 'This part of the platform is not ready yet.',
  server: 'The server hit an error while handling this request.',
}

/** The only error type that leaves the API layer. */
export class ApiError extends Error {
  readonly kind: ErrorKind
  readonly status: number
  /** Field name to message, from FastAPI validation errors. */
  readonly fields: Record<string, string>

  constructor(kind: ErrorKind, status: number, message?: string, fields: Record<string, string> = {}) {
    super(message || FALLBACK_TEXT[kind])
    this.name = 'ApiError'
    this.kind = kind
    this.status = status
    this.fields = fields
  }
}

interface ValidationItem {
  loc?: (string | number)[]
  msg?: string
}

export function errorFromResponse(status: number, body: unknown): ApiError {
  const kind = KIND_BY_STATUS[status] ?? (status >= 500 ? 'server' : 'invalid')
  const detail = typeof body === 'object' && body !== null && 'detail' in body ? body.detail : undefined
  if (typeof detail === 'string') return new ApiError(kind, status, detail)
  if (Array.isArray(detail)) {
    const fields: Record<string, string> = {}
    for (const item of detail as ValidationItem[]) {
      const name = String(item.loc?.at(-1) ?? 'form')
      fields[name] ??= (item.msg ?? 'Not accepted').replace(/^Value error, /, '')
    }
    const summary = Object.entries(fields)
      .map(([name, message]) => `${name.replaceAll('_', ' ')}: ${message}`)
      .join('. ')
    return new ApiError(kind, status, summary, fields)
  }
  return new ApiError(kind, status)
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error
  return new ApiError('server', 0, error instanceof Error ? error.message : undefined)
}
