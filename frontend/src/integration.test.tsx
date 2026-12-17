import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { Route, Routes } from 'react-router-dom'
import { useSchedulePost, usePosts } from '@/api/hooks'
import type { Overview, QueueEntry } from '@/api/types'
import { AppShell } from '@/components/layout/AppShell'
import { AppConfigProvider } from '@/context/AppConfigContext'
import { AuthProvider } from '@/context/AuthContext'
import { PostEditor } from '@/features/posts/PostEditor'
import { JobForm, formToPayload } from '@/features/jobs/JobForm'
import { LoginPage } from '@/pages/LoginPage'
import { QueuePage } from '@/pages/QueuePage'
import { SchedulePanel } from '@/features/settings/SchedulePanel'
import { Root } from '@/Root'
import { setDraft } from '@/store/draftsSlice'
import { server } from '@/test/server'
import { makeJob, makePost, renderApp } from '@/test/utils'
import { setAuthToken } from '@/api/client'

const scheduleSettings = { timezone: 'Asia/Kolkata', slots: ['11:00', '16:00'], days: [0, 1, 2, 3, 4], max_posts_per_day: 2, min_interval_minutes: 120 }

const overview = (over: Partial<Overview['counts']> = {}): Overview => ({
  counts: { jobs_total: 2, jobs_new: 1, posts_generated: 2, pending_approval: 2, scheduled: 0, published: 0, failed: 0, ...over },
  upcoming: [], banners: [],
  services: { ollama: true, models: ['qwen2.5:3b'], worker: true, images: true, linkedin_keys: false, linkedin_connected: false, telegram: false, facebook: false, instagram: false },
})

const entry = (over: Partial<QueueEntry> = {}): QueueEntry => ({
  id: 3, post_id: 7, platform: 'linkedin', scheduled_for: '2026-11-30T05:30:00+00:00', status: 'scheduled', attempts: 0, max_attempts: 3,
  next_attempt_at: null, last_error: null, outcome_unknown: false, content: 'Acme Tech is hiring.', post_status: 'scheduled',
  approval_status: 'approved', image_url: null, jobs: [], publisher_ready: true, due: false, ...over,
})

function mockCommon() {
  server.use(
    http.get('*/api/settings/schedule', () => HttpResponse.json(scheduleSettings)),
    http.get('*/api/overview', () => HttpResponse.json(overview())),
    http.get('*/api/settings/options', () => HttpResponse.json({ platforms: ['linkedin', 'telegram'], styles: [{ key: 'professional', label: 'Professional recruitment' }], timezones: ['Asia/Kolkata', 'UTC'], day_names: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'] })),
    http.get('*/api/posts/styles', () => HttpResponse.json([{ key: 'professional', label: 'Professional recruitment', per_job: true }])),
  )
}

// ---------- React Query: changes and refreshes ----------

describe('a success message survives the refresh that removes its own list row', () => {
  function Probe({ onDone }: { onDone: () => void }) {
    const approved = usePosts({ status: 'approved' })
    const schedule = useSchedulePost()
    return (
      <div>
        {approved.data?.map((p) => (
          <button key={p.id} onClick={() => schedule.mutate({ post_id: p.id }, { onSuccess: onDone })}>Schedule {p.id}</button>
        ))}
        {approved.data?.length === 0 && <p>list is empty</p>}
      </div>
    )
  }

  it('calls the per-call success handler even though the item left the list', async () => {
    let scheduled = false
    server.use(
      http.get('*/api/posts', () => HttpResponse.json(scheduled ? [] : [makePost({ status: 'approved', approval_status: 'approved' })])),
      http.post('*/api/queue', () => { scheduled = true; return HttpResponse.json(entry(), { status: 201 }) }),
      http.get('*/api/overview', () => HttpResponse.json(overview())),
    )
    const done = vi.fn()
    renderApp(<Probe onDone={done} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Schedule 7' }))
    await screen.findByText('list is empty') // the list refreshed and the button is gone
    expect(done).toHaveBeenCalledTimes(1)
  })
})

// ---------- Post editor ----------

describe('PostEditor', () => {
  beforeEach(mockCommon)

  it('shows the text, the fact check and where the post is for', async () => {
    const post = makePost({ warnings: [{ level: 'warning', code: 'x', message: 'Mentions a deadline.' }], missing_info: ['salary'] })
    renderApp(<PostEditor post={post} />)
    expect(screen.getByLabelText(/Post text/)).toHaveValue(post.content)
    expect(screen.getByText('Mentions a deadline.')).toBeInTheDocument()
    expect(screen.getByText(/Missing in the job data.*salary/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /React Developer at Acme Tech/ })).toHaveAttribute('href', 'https://acme.example/1')
  })

  it('Approve waits for you to save edits, then sends the saved text', async () => {
    let patched: unknown
    let approved = false
    server.use(
      http.patch('*/api/posts/7', async ({ request }) => { patched = await request.json(); return HttpResponse.json(makePost({ content: 'My new words', edited: true })) }),
      http.post('*/api/posts/7/approve', () => { approved = true; return HttpResponse.json(makePost({ status: 'approved' })) }),
    )
    const { store } = renderApp(<PostEditor post={makePost()} />)
    const approve = screen.getByRole('button', { name: 'Approve' })
    const save = screen.getByRole('button', { name: 'Save edits' })
    expect(approve).toBeEnabled()
    expect(save).toBeDisabled()

    const box = screen.getByLabelText(/Post text/)
    await userEvent.clear(box)
    await userEvent.type(box, 'My new words')
    expect(save).toBeEnabled()
    expect(approve).toBeDisabled()
    expect(store.getState().drafts[7]).toBe('My new words')

    await userEvent.click(save)
    await waitFor(() => expect(patched).toEqual({ content: 'My new words' }))
    await waitFor(() => expect(store.getState().drafts[7]).toBeUndefined())
    expect(store.getState().toasts.some((t) => t.title === 'Saved')).toBe(true)
    expect(approved).toBe(false)
  })

  it('a fact-check error blocks approval until you tick the box', async () => {
    const calls: unknown[] = []
    server.use(http.post('*/api/posts/7/approve', async ({ request }) => { calls.push(await request.json()); return HttpResponse.json(makePost({ status: 'approved' })) }))
    renderApp(<PostEditor post={makePost({ has_errors: true, warnings: [{ level: 'error', code: 'salary_not_in_data', message: 'Pay figure is not in the job data: 99 LPA' }] })} />)
    const approve = screen.getByRole('button', { name: 'Approve' })
    expect(screen.getByRole('alert')).toHaveTextContent('Pay figure is not in the job data')
    expect(approve).toBeDisabled()
    await userEvent.click(screen.getByLabelText(/still want to approve/))
    expect(approve).toBeEnabled()
    await userEvent.click(approve)
    await waitFor(() => expect(calls).toEqual([{ override: true }]))
  })

  it('shows the reason when the server refuses to approve', async () => {
    server.use(http.post('*/api/posts/7/approve', () => HttpResponse.json({ detail: 'Fix these first, or approve with override: Pay figure', code: 'ApprovalBlocked' }, { status: 409 })))
    renderApp(<PostEditor post={makePost()} />)
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    expect(await screen.findByText(/Fix these first/)).toBeInTheDocument()
  })

  it('rejecting needs a confirmation and does nothing on Cancel', async () => {
    let rejected = 0
    server.use(http.post('*/api/posts/7/reject', () => { rejected++; return HttpResponse.json(makePost({ status: 'cancelled', approval_status: 'rejected' })) }))
    renderApp(<PostEditor post={makePost()} />)
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reject this post?' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(rejected).toBe(0)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull()) // wait for the closing animation
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }))
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Reject this post?' })).getByRole('button', { name: 'Reject' }))
    await waitFor(() => expect(rejected).toBe(1))
  })

  it('keeps your unsaved text when the editor is closed and opened again', () => {
    const post = makePost()
    const first = renderApp(<PostEditor post={post} />)
    first.store.dispatch(setDraft({ postId: 7, text: 'Half-finished edit' }))
    first.unmount()
    // a new screen with the same store would show the draft: it lives in Redux, not in the component
    expect(first.store.getState().drafts[7]).toBe('Half-finished edit')
  })

  it('a scheduled post cannot be edited', () => {
    renderApp(<PostEditor post={makePost({ status: 'scheduled', approval_status: 'approved' })} />)
    expect(screen.getByLabelText(/Post text/)).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
    expect(screen.getByText(/so it cannot be changed here/)).toBeInTheDocument()
  })

  it('asks before a rewrite replaces your own edits', async () => {
    let calls = 0
    server.use(http.post('*/api/posts/7/regenerate', () => { calls++; return HttpResponse.json(makePost({ content: 'New AI text' })) }))
    renderApp(<PostEditor post={makePost({ edited: true })} />)
    await userEvent.click(screen.getByText(/More: rewrite/))
    await userEvent.click(screen.getByRole('button', { name: 'Regenerate' }))
    expect(calls).toBe(0)
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Rewrite and lose your edits?' })).getByRole('button', { name: 'Rewrite' }))
    await waitFor(() => expect(calls).toBe(1))
  })
})

// ---------- Job form ----------

describe('JobForm', () => {
  it('asks for company and title before sending anything', async () => {
    const onSubmit = vi.fn()
    renderApp(<JobForm submitLabel="Save job" onSubmit={onSubmit} />)
    await userEvent.click(screen.getByRole('button', { name: 'Save job' }))
    expect(screen.getByText('Company name is required.')).toBeInTheDocument()
    expect(screen.getByText('Job title is required.')).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('sends the values and turns an empty expiry date into null', async () => {
    const onSubmit = vi.fn()
    renderApp(<JobForm submitLabel="Save job" onSubmit={onSubmit} />)
    await userEvent.type(screen.getByLabelText(/Company name/), 'Acme')
    await userEvent.type(screen.getByLabelText(/Job title/), 'Dev')
    await userEvent.click(screen.getByRole('button', { name: 'Save job' }))
    expect(onSubmit).toHaveBeenCalledTimes(1)
    expect(formToPayload(onSubmit.mock.calls[0][0])).toMatchObject({ company: 'Acme', title: 'Dev', expiration_date: null })
  })

  it('shows the server problem next to the field it belongs to', async () => {
    const { ApiError } = await import('@/api/client')
    const error = new ApiError('recruiter_email: is not a valid email address', 422, 'ValidationError', { recruiter_email: 'is not a valid email address' })
    renderApp(<JobForm submitLabel="Save" onSubmit={() => undefined} error={error} initial={{ ...(await import('./features/jobs/JobForm')).emptyJobForm, company: 'A', title: 'B' }} />)
    expect(screen.getByLabelText('Recruiter email')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('is not a valid email address')).toBeInTheDocument()
  })
})

// ---------- Login, session, shell ----------

describe('signing in', () => {
  it('shows the app straight away when no password is set', async () => {
    mockCommon()
    server.use(http.get('*/api/auth/status', () => HttpResponse.json({ password_required: false, authenticated: true })))
    renderApp(<Root />, { route: '/' })
    // Root has no routes of its own in tests, but the gate lets the app through
    await waitFor(() => expect(screen.queryByText('Sign in to continue.')).toBeNull())
  })

  it('asks for the password, rejects a wrong one, accepts the right one and keeps the token', async () => {
    server.use(
      http.get('*/api/auth/status', ({ request }) => HttpResponse.json({ password_required: true, authenticated: request.headers.get('authorization') === 'Bearer good.token' })),
      http.post('*/api/auth/login', async ({ request }) => {
        const body = (await request.json()) as { password: string }
        return body.password === 's3cret' ? HttpResponse.json({ token: 'good.token', expires_in: 43200 }) : HttpResponse.json({ detail: 'Wrong password.' }, { status: 401 })
      }),
    )
    renderApp(<AuthProvider><LoginPage /></AuthProvider>)
    const field = await screen.findByLabelText(/Password/)
    const submit = screen.getByRole('button', { name: 'Sign in' })
    expect(submit).toBeDisabled()
    await userEvent.type(field, 'wrong')
    await userEvent.click(submit)
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong password.')
    expect(sessionStorage.getItem('auth.token')).toBeNull()

    await userEvent.type(screen.getByLabelText(/Password/), 's3cret')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => expect(sessionStorage.getItem('auth.token')).toBe('good.token'))
    setAuthToken(null)
  })

  it('explains when the server cannot be reached and can try again', async () => {
    let up = false
    server.use(http.get('*/api/auth/status', () => (up ? HttpResponse.json({ password_required: false, authenticated: true }) : HttpResponse.error())))
    mockCommon()
    renderApp(<Root />)
    expect(await screen.findByText('Cannot reach the server')).toBeInTheDocument()
    up = true
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(screen.queryByText('Cannot reach the server')).toBeNull())
  })
})

describe('AppShell', () => {
  function Shell() {
    return (
      <AuthProvider>
        <AppConfigProvider>
          <Routes>
            <Route element={<AppShell />}>
              <Route index element={<h1>Home page</h1>} />
              <Route path="jobs" element={<h1>Jobs page</h1>} />
            </Route>
          </Routes>
        </AppConfigProvider>
      </AuthProvider>
    )
  }

  beforeEach(() => {
    mockCommon()
    server.use(
      http.get('*/api/overview', () => HttpResponse.json(overview({ pending_approval: 2, failed: 1 }))),
      http.get('*/api/auth/status', () => HttpResponse.json({ password_required: false, authenticated: true })),
    )
  })

  it('has the three groups of pages and shows how many posts need you on the queue link', async () => {
    renderApp(<Shell />)
    const nav = await screen.findByRole('navigation', { name: 'Pages' })
    for (const name of ['Overview', 'Job Finder', 'Add Job', 'AI Content', 'Post Queue', 'Published', 'Analytics', 'Settings']) {
      expect(within(nav).getByRole('link', { name: new RegExp(name) })).toBeInTheDocument()
    }
    await waitFor(() => expect(within(nav).getByLabelText('3 need attention')).toBeInTheDocument())
  })

  it('marks the page you are on', async () => {
    renderApp(<Shell />, { route: '/jobs' })
    expect(await screen.findByRole('heading', { name: 'Jobs page' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Job Finder/ })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: /Overview/ })).not.toHaveAttribute('aria-current')
  })

  it('switches between light and dark and remembers it', async () => {
    const { store } = renderApp(<Shell />)
    await userEvent.click(await screen.findByRole('button', { name: /Dark mode/ }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem('theme')).toBe('dark')
    await userEvent.click(screen.getByRole('button', { name: /Light mode/ }))
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(store.getState().ui.sidebarCollapsed).toBe(false)
  })

  it('collapsing the menu keeps every control reachable by name', async () => {
    const { store } = renderApp(<Shell />)
    await userEvent.click(await screen.findByRole('button', { name: /Collapse menu/ }))
    expect(store.getState().ui.sidebarCollapsed).toBe(true)
    expect(screen.getByRole('link', { name: /Job Finder/ })).toHaveAttribute('title', 'Job Finder')
    expect(screen.getByRole('button', { name: /Dark mode/ })).toBeInTheDocument()
  })

  it('has a skip link and a single main area', async () => {
    renderApp(<Shell />)
    expect(await screen.findByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main')
    expect(screen.getAllByRole('main')).toHaveLength(1)
  })
})

// ---------- Queue page ----------

describe('QueuePage', () => {
  beforeEach(() => {
    mockCommon()
    server.use(
      http.get('*/api/posts', ({ request }) => {
        const status = new URL(request.url).searchParams.get('status')
        return HttpResponse.json(status === 'pending_approval' ? [makePost(), makePost({ id: 8 })] : status === 'approved' ? [makePost({ id: 9, status: 'approved', approval_status: 'approved' })] : [])
      }),
      http.get('*/api/queue/next-slot', () => HttpResponse.json({ when: '2026-12-01T05:30:00+00:00' })),
      http.get('*/api/queue', ({ request }) => {
        const status = new URL(request.url).searchParams.get('status')
        const all = [entry({ id: 1 }), entry({ id: 2, post_id: 8, status: 'failed', last_error: 'timeout', outcome_unknown: true }), entry({ id: 4, post_id: 11, due: true, publisher_ready: false })]
        return HttpResponse.json(status === 'scheduled,publishing' ? [all[0], all[2]] : all)
      }),
    )
  })

  it('opens the tab named in the address and shows the counts on every tab', async () => {
    renderApp(<QueuePage />, { route: '/queue?tab=scheduled' })
    expect(await screen.findByRole('tab', { name: /Scheduled/ })).toHaveAttribute('aria-selected', 'true')
    await waitFor(() => expect(screen.getByRole('tab', { name: /Needs approval/ })).toHaveTextContent('2'))
    expect(screen.getByRole('tab', { name: /Ready to schedule/ })).toHaveTextContent('1')
    expect(screen.getByRole('tab', { name: /Needs attention/ })).toHaveTextContent('2') // one failed, one due by hand
  })

  it('falls back to the first tab for an unknown address', async () => {
    renderApp(<QueuePage />, { route: '/queue?tab=nonsense' })
    expect(await screen.findByRole('tab', { name: /Needs approval/ })).toHaveAttribute('aria-selected', 'true')
  })

  it('the attention tab lists failed and hand-publish posts, and warns when the outcome is unknown', async () => {
    renderApp(<QueuePage />, { route: '/queue?tab=attention' })
    expect(await screen.findByText('timeout')).toBeInTheDocument()
    expect(screen.getByText(/may have published this post even though an error came back/)).toBeInTheDocument()
    expect(screen.getByText(/is due on linkedin, but linkedin is not connected/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'I published it myself' })).toHaveLength(2)
  })

  it('marking a post published by hand sends the link you typed', async () => {
    let body: unknown
    server.use(http.post('*/api/posts/8/mark-published', async ({ request }) => { body = await request.json(); return HttpResponse.json(makePost({ id: 8, status: 'published' })) }))
    renderApp(<QueuePage />, { route: '/queue?tab=attention' })
    await screen.findByText('timeout')
    const failedCard = screen.getByText('Post #8').closest('.card') as HTMLElement
    await userEvent.type(within(failedCard).getByLabelText(/Link to the live post/), 'https://www.linkedin.com/feed/update/x/')
    await userEvent.click(within(failedCard).getByRole('button', { name: 'I published it myself' }))
    await waitFor(() => expect(body).toEqual({ url: 'https://www.linkedin.com/feed/update/x/' }))
  })

  it('shows the next free slot on the schedule tab in your timezone', async () => {
    renderApp(<AppConfigProvider><QueuePage /></AppConfigProvider>, { route: '/queue?tab=schedule' })
    expect(await screen.findByRole('button', { name: /Use the next free slot \(01 Dec 2026, 11:00 am\)/i })).toBeInTheDocument()
  })

  it('scheduling by a picked time sends it as UTC, converted from your timezone', async () => {
    let body: { when: string; ignore_limits: boolean } | undefined
    server.use(http.post('*/api/queue', async ({ request }) => { body = (await request.json()) as typeof body; return HttpResponse.json(entry(), { status: 201 }) }))
    renderApp(<AppConfigProvider><QueuePage /></AppConfigProvider>, { route: '/queue?tab=schedule' })
    await userEvent.click(await screen.findByRole('button', { name: 'Pick a time myself' }))
    const date = screen.getByLabelText('Date', { exact: true })
    const time = screen.getByLabelText(/^Time/)
    await userEvent.clear(date)
    await userEvent.type(date, '2026-12-10')
    await userEvent.clear(time)
    await userEvent.type(time, '14:00')
    await userEvent.click(screen.getByLabelText(/Ignore the daily limit/))
    await userEvent.click(screen.getByRole('button', { name: 'Schedule at this time' }))
    await waitFor(() => expect(body).toBeDefined())
    expect(body).toEqual({ post_id: 9, when: '2026-12-10T08:30:00.000Z', ignore_limits: true }) // 14:00 India
  })

  it('shows why the server refused a time', async () => {
    server.use(http.post('*/api/queue', () => HttpResponse.json({ detail: 'Too close to another post. The minimum gap is 120 minutes.', code: 'ScheduleError' }, { status: 409 })))
    renderApp(<AppConfigProvider><QueuePage /></AppConfigProvider>, { route: '/queue?tab=schedule' })
    await userEvent.click(await screen.findByRole('button', { name: /Use the next free slot/ }))
    expect(await screen.findByText(/Too close to another post/)).toBeInTheDocument()
  })
})

// ---------- Settings ----------

describe('SchedulePanel', () => {
  beforeEach(mockCommon)

  it('saves what you typed and keeps the days you picked', async () => {
    let body: unknown
    server.use(http.put('*/api/settings/schedule', async ({ request }) => { body = await request.json(); return HttpResponse.json(body as Record<string, unknown>) }))
    renderApp(<SchedulePanel />)
    const slots = await screen.findByLabelText('Posting times')
    expect(slots).toHaveValue('11:00, 16:00')
    await userEvent.clear(slots)
    await userEvent.type(slots, '09:00, 14:30')
    await userEvent.click(screen.getByRole('button', { name: 'Saturday' }))
    await userEvent.click(screen.getByRole('button', { name: 'Monday' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(body).toBeDefined())
    expect(body).toEqual({ ...scheduleSettings, slots: ['09:00', '14:30'], days: [1, 2, 3, 4, 5] })
  })

  it('shows the server message and keeps what you typed when the values are wrong', async () => {
    server.use(http.put('*/api/settings/schedule', () => HttpResponse.json({ detail: [{ loc: ['slots'], msg: 'Value error, slots must look like 11:00 or 16:30, got ["25:00"]' }], code: 'ValidationError' }, { status: 422 })))
    renderApp(<SchedulePanel />)
    const slots = await screen.findByLabelText('Posting times')
    await userEvent.clear(slots)
    await userEvent.type(slots, '25:00')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('slots must look like')
    expect(screen.getByLabelText('Posting times')).toHaveValue('25:00')
  })
})

// ---------- jobs list uses the Redux filters ----------

describe('jobs filters', () => {
  it('sends the filters kept in Redux to the server', async () => {
    const seen: string[] = []
    server.use(
      http.get('*/api/jobs/sources', () => HttpResponse.json(['Manual'])),
      http.get('*/api/jobs/duplicates', () => HttpResponse.json([])),
      http.get('*/api/jobs', ({ request }) => { seen.push(new URL(request.url).search); return HttpResponse.json([makeJob()]) }),
    )
    const { JobsPage } = await import('@/pages/JobsPage')
    renderApp(<AppConfigProvider><JobsPage /></AppConfigProvider>)
    expect(await screen.findByRole('row', { name: /Open React Developer at Acme Tech/ })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Company'), 'acme')
    await waitFor(() => expect(seen.some((q) => q.includes('company=acme'))).toBe(true))
    await userEvent.click(await screen.findByRole('button', { name: 'Clear filters' }))
    expect(screen.getByLabelText('Company')).toHaveValue('')
  })
})
