// One small fetch wrapper for every call to the Python API.

export class ApiError extends Error {
  status: number
  code?: string
  /** Problems per field, when the server says which field is wrong (422). */
  fieldErrors: Record<string, string>

  constructor(message: string, status: number, code?: string, fieldErrors: Record<string, string> = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.fieldErrors = fieldErrors
  }
}

let authToken: string | null = null
let onUnauthorized: (() => void) | null = null

export function setAuthToken(token: string | null) {
  authToken = token
}

export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler
}

type Detail = string | { loc?: (string | number)[]; msg?: string }[] | undefined

/** Turns the server's `detail` (text, or a list of field problems) into one readable message. */
export function describeDetail(detail: Detail, fallback: string): { message: string; fields: Record<string, string> } {
  if (typeof detail === 'string' && detail) return { message: detail, fields: {} }
  if (Array.isArray(detail) && detail.length) {
    const fields: Record<string, string> = {}
    const lines = detail.map((item) => {
      const path = (item.loc ?? []).filter((p) => p !== 'body' && p !== 'query')
      const name = path.join('.') || 'input'
      const text = (item.msg ?? 'is not valid').replace(/^Value error, /, '')
      fields[String(path[0] ?? name)] = text
      return `${name}: ${text}`
    })
    return { message: lines.join('; '), fields }
  }
  return { message: fallback, fields: {} }
}

interface Options {
  body?: unknown
  form?: FormData
  query?: Record<string, string | number | boolean | undefined | null>
  signal?: AbortSignal
  /** Long calls (the local AI can take minutes). Default is 60 seconds. */
  timeoutMs?: number
}

export const LONG = 330_000

function withQuery(path: string, query?: Options['query']): string {
  if (!query) return path
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  }
  const text = params.toString()
  return text ? `${path}?${text}` : path
}

export async function request<T>(method: string, path: string, options: Options = {}): Promise<T> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(new DOMException('timeout', 'TimeoutError')), options.timeoutMs ?? 60_000)
  options.signal?.addEventListener('abort', () => controller.abort(options.signal?.reason))

  const headers: Record<string, string> = { Accept: 'application/json' }
  if (authToken) headers.Authorization = `Bearer ${authToken}`
  let body: BodyInit | undefined
  if (options.form) {
    body = options.form
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(withQuery(path, options.query), { method, headers, body, signal: controller.signal })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'TimeoutError') {
      throw new ApiError('The server took too long to answer. The local AI may still be working. Check again in a minute.', 0, 'Timeout')
    }
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('Cannot reach the server. Is it running? Start it with: python run.py all', 0, 'Network')
  } finally {
    clearTimeout(timer)
  }

  if (response.status === 204) return undefined as T
  const isJson = response.headers.get('content-type')?.includes('application/json')
  const data = isJson ? await response.json().catch(() => undefined) : undefined

  if (!response.ok) {
    if (response.status === 401 && path !== '/api/auth/login') onUnauthorized?.()
    const { message, fields } = describeDetail(data?.detail, `Request failed (${response.status}).`)
    throw new ApiError(message, response.status, data?.code, fields)
  }
  return data as T
}

export const api = {
  get: <T>(path: string, query?: Options['query'], extra?: Pick<Options, 'signal' | 'timeoutMs'>) =>
    request<T>('GET', path, { query, ...extra }),
  post: <T>(path: string, body?: unknown, extra?: Pick<Options, 'timeoutMs' | 'query'>) =>
    request<T>('POST', path, { body: body ?? {}, ...extra }),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, { body }),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, { body }),
  delete: <T>(path: string, query?: Options['query']) => request<T>('DELETE', path, { query }),
  upload: <T>(path: string, form: FormData) => request<T>('POST', path, { form }),
}

/** Downloads a file (an image) with the login token, because <img src> cannot send headers. */
export async function fetchBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  const headers: Record<string, string> = {}
  if (authToken) headers.Authorization = `Bearer ${authToken}`
  const response = await fetch(path, { headers, signal })
  if (!response.ok) {
    if (response.status === 401) onUnauthorized?.()
    throw new ApiError('Could not load the file.', response.status)
  }
  return response.blob()
}
