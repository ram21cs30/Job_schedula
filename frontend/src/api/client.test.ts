import { http, HttpResponse } from 'msw'
import { server } from '@/test/server'
import { api, ApiError, describeDetail, fetchBlob, request, setAuthToken, setUnauthorizedHandler } from './client'

afterEach(() => {
  setAuthToken(null)
  setUnauthorizedHandler(null)
})

describe('describeDetail', () => {
  it('uses text as it is', () => {
    expect(describeDetail('Job 5 not found', 'x')).toEqual({ message: 'Job 5 not found', fields: {} })
  })

  it('turns field problems into one message and a per-field map', () => {
    const detail = [
      { loc: ['body', 'recruiter_email'], msg: 'Value error, is not a valid email address' },
      { loc: ['body', 'skills', 3], msg: 'too long' },
    ]
    const { message, fields } = describeDetail(detail, 'x')
    expect(message).toBe('recruiter_email: is not a valid email address; skills.3: too long')
    expect(fields).toEqual({ recruiter_email: 'is not a valid email address', skills: 'too long' })
  })

  it('falls back when the server says nothing useful', () => {
    expect(describeDetail(undefined, 'Request failed (500).').message).toBe('Request failed (500).')
    expect(describeDetail([], 'fallback').message).toBe('fallback')
  })
})

describe('request', () => {
  it('sends JSON, the login token and reads the answer', async () => {
    let seen: Request | undefined
    server.use(http.post('*/api/things', async ({ request: r }) => { seen = r.clone(); return HttpResponse.json({ ok: true }) }))
    setAuthToken('abc.def')
    await expect(api.post<{ ok: boolean }>('/api/things', { a: 1 })).resolves.toEqual({ ok: true })
    expect(seen?.headers.get('authorization')).toBe('Bearer abc.def')
    expect(seen?.headers.get('content-type')).toBe('application/json')
    expect(await seen?.json()).toEqual({ a: 1 })
  })

  it('sends no token when signed out', async () => {
    let auth: string | null = 'unset'
    server.use(http.get('*/api/open', ({ request: r }) => { auth = r.headers.get('authorization'); return HttpResponse.json([]) }))
    await api.get('/api/open')
    expect(auth).toBeNull()
  })

  it('builds the query string and skips empty values', async () => {
    let url = ''
    server.use(http.get('*/api/jobs', ({ request: r }) => { url = r.url; return HttpResponse.json([]) }))
    await api.get('/api/jobs', { company: 'acme', title: '', limit: 300, status: undefined, flag: false })
    const params = new URL(url).searchParams
    expect(params.get('company')).toBe('acme')
    expect(params.get('limit')).toBe('300')
    expect(params.get('flag')).toBe('false')
    expect(params.has('title')).toBe(false)
    expect(params.has('status')).toBe(false)
  })

  it('turns an error answer into an ApiError with the code and the field problems', async () => {
    server.use(http.post('*/api/jobs', () => HttpResponse.json({ detail: [{ loc: ['body', 'company'], msg: 'Field required' }], code: 'ValidationError' }, { status: 422 })))
    const error = await api.post('/api/jobs', {}).catch((e: unknown) => e as ApiError)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 422, code: 'ValidationError', message: 'company: Field required', fieldErrors: { company: 'Field required' } })
  })

  it('explains an unreachable server in plain words', async () => {
    server.use(http.get('*/api/down', () => HttpResponse.error()))
    const error = await api.get<never>('/api/down').catch((e: unknown) => e as ApiError)
    expect(error).toMatchObject({ status: 0, code: 'Network' })
    expect(error.message).toMatch(/python run\.py all/)
  })

  it('calls the sign-out handler on 401, but not for the login call itself', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    server.use(http.get('*/api/secret', () => HttpResponse.json({ detail: 'Please sign in.' }, { status: 401 })))
    server.use(http.post('*/api/auth/login', () => HttpResponse.json({ detail: 'Wrong password.' }, { status: 401 })))
    await api.get('/api/secret').catch(() => undefined)
    expect(handler).toHaveBeenCalledTimes(1)
    const error = await api.post<never>('/api/auth/login', { password: 'x' }).catch((e: unknown) => e as ApiError)
    expect(error.message).toBe('Wrong password.')
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('handles empty answers', async () => {
    server.use(http.delete('*/api/gone', () => new HttpResponse(null, { status: 204 })))
    await expect(api.delete('/api/gone')).resolves.toBeUndefined()
  })

  it('gives up with a clear message when the server is too slow', async () => {
    server.use(http.get('*/api/slow', async () => { await new Promise((r) => setTimeout(r, 400)); return HttpResponse.json({}) }))
    const error = await request<never>('GET', '/api/slow', { timeoutMs: 50 }).catch((e: unknown) => e as ApiError)
    expect(error).toMatchObject({ code: 'Timeout' })
    expect(error.message).toMatch(/too long/)
  })

  it('uploads files as form data without forcing a content type', async () => {
    let type: string | null = ''
    server.use(http.post('*/api/jobs/import-csv', ({ request: r }) => { type = r.headers.get('content-type'); return HttpResponse.json({ created: 1, skipped: [], errors: [] }) }))
    const form = new FormData()
    form.append('file', new File(['company,title\nA,B'], 'jobs.csv', { type: 'text/csv' }))
    await api.upload('/api/jobs/import-csv', form)
    expect(type).toMatch(/^multipart\/form-data; boundary=/)
  })
})

describe('fetchBlob', () => {
  it('downloads with the token', async () => {
    let auth: string | null = null
    server.use(http.get('*/api/posts/1/image', ({ request: r }) => { auth = r.headers.get('authorization'); return new HttpResponse('PNGDATA', { headers: { 'content-type': 'image/png' } }) }))
    setAuthToken('tok.en')
    const blob = await fetchBlob('/api/posts/1/image')
    expect(auth).toBe('Bearer tok.en')
    expect(await blob.text()).toBe('PNGDATA')
  })

  it('throws on a missing file', async () => {
    server.use(http.get('*/api/posts/2/image', () => new HttpResponse(null, { status: 404 })))
    await expect(fetchBlob('/api/posts/2/image')).rejects.toMatchObject({ status: 404 })
  })
})
