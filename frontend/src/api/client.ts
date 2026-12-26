import { ApiError, errorFromResponse } from './error'
import { onServer } from './server'
import { tokenStore } from './token'

export const API_BASE = '/api/v1'

export type QueryValue = string | number | boolean | null | undefined | (string | number)[]

export function buildUrl(path: string, query?: Record<string, QueryValue>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) {
      if (value.length) params.set(key, value.join(','))
    } else {
      params.set(key, String(value))
    }
  }
  const text = params.toString()
  return onServer(`${API_BASE}${path}${text ? `?${text}` : ''}`)
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  query?: Record<string, QueryValue>
  body?: unknown
  signal?: AbortSignal
}

function parse(text: string): unknown {
  if (!text) return undefined
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

/** A rejected credential on the sign-in form is a form error, not an expired session. */
function handleUnauthorised(path: string, status: number) {
  if (status === 401 && path !== '/auth/login') tokenStore.clear('expired')
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const token = tokenStore.get()
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    })
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'AbortError') throw cause
    throw new ApiError('network', 0)
  }

  const body = parse(await response.text())
  if (!response.ok) {
    handleUnauthorised(path, response.status)
    // The dev proxy answers 500 or 502 with no JSON when the API process is down.
    if (response.status >= 500 && body === undefined) throw new ApiError('network', response.status)
    throw errorFromResponse(response.status, body)
  }
  return body as T
}

/** Multipart upload with progress. fetch cannot report upload progress, XMLHttpRequest can. */
export function upload<T>(path: string, file: File, onProgress: (share: number) => void, signal?: AbortSignal) {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', buildUrl(path))
    const token = tokenStore.get()
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total)
    }
    xhr.onload = () => {
      const body = parse(xhr.responseText)
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T)
      else {
        handleUnauthorised(path, xhr.status)
        reject(errorFromResponse(xhr.status, body))
      }
    }
    xhr.onerror = () => reject(new ApiError('network', 0))
    xhr.onabort = () => reject(new DOMException('Upload cancelled', 'AbortError'))
    signal?.addEventListener('abort', () => xhr.abort(), { once: true })
    const form = new FormData()
    form.append('file', file)
    xhr.send(form)
  })
}
