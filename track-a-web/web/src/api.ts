// Same-origin JSON client for /api/v1. Handles CSRF, idempotency keys and the error envelope.

export class ApiError extends Error {
  status: number
  code: string
  fieldErrors?: Record<string, string>
  correlationId?: string
  extra: Record<string, unknown>

  constructor(status: number, code: string, message: string, body: Record<string, unknown> = {}) {
    super(message)
    this.status = status
    this.code = code
    this.fieldErrors = body.field_errors as Record<string, string> | undefined
    this.correlationId = body.correlation_id as string | undefined
    this.extra = body
  }

  get isConflict() {
    return this.status === 409
  }
  get isNetwork() {
    return this.status === 0
  }
}

let csrfToken = ''
export function setCsrf(token: string) {
  csrfToken = token
}

export function newId(): string {
  const c = globalThis.crypto as Crypto & { randomUUID?: () => string }
  if (typeof c.randomUUID === 'function') return c.randomUUID()
  // RFC 4122 v4 fallback (randomUUID needs a secure context; local networks may use plain HTTP)
  const b = c.getRandomValues(new Uint8Array(16))
  b[6] = (b[6] & 0x0f) | 0x40
  b[8] = (b[8] & 0x3f) | 0x80
  const h = [...b].map((x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

interface Opts {
  idempotencyKey?: string
  signal?: AbortSignal
  query?: Record<string, string | number | boolean | undefined | null>
}

export async function request<T>(method: string, path: string, body?: unknown, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET' && csrfToken) headers['X-CSRF-Token'] = csrfToken
  if (opts.idempotencyKey) headers['Idempotency-Key'] = opts.idempotencyKey
  let url = `/api/v1${path}`
  if (opts.query) {
    const q = new URLSearchParams()
    for (const [k, v] of Object.entries(opts.query)) if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
    const s = q.toString()
    if (s) url += `?${s}`
  }
  let resp: Response
  try {
    resp = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
      signal: opts.signal,
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, 'network', 'network unreachable')
  }
  const text = await resp.text()
  let data: unknown = undefined
  try {
    data = text ? JSON.parse(text) : undefined
  } catch {
    data = undefined
  }
  if (resp.status === 401 && csrfToken && path !== '/auth/login') {
    window.dispatchEvent(new Event('session-ended'))
  }
  if (!resp.ok) {
    const b = (data ?? {}) as Record<string, unknown>
    throw new ApiError(resp.status, (b.code as string) ?? 'http_error', (b.message as string) ?? resp.statusText, b)
  }
  return data as T
}

export const api = {
  get: <T>(path: string, query?: Opts['query'], signal?: AbortSignal) => request<T>('GET', path, undefined, { query, signal }),
  post: <T>(path: string, body?: unknown, opts?: Opts) => request<T>('POST', path, body ?? {}, opts),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
}
