import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import type { QueueEntry } from '@/api/types'
import { AppConfigProvider } from '@/context/AppConfigContext'
import { server } from '@/test/server'
import { renderApp } from '@/test/utils'
import { ScheduledTab } from './ScheduledTab'

const entry = (over: Partial<QueueEntry> = {}): QueueEntry => ({
  id: 3, post_id: 7, platform: 'instagram', scheduled_for: '2026-12-10T05:30:00+00:00', status: 'scheduled', attempts: 0, max_attempts: 3,
  next_attempt_at: null, last_error: null, outcome_unknown: false, content: 'Acme Tech is hiring a React Developer.', post_status: 'scheduled',
  approval_status: 'approved', image_url: null,
  jobs: [{ id: 1, title: 'React Developer', company: 'Acme Tech', location: null, application_link: null, source: 'Manual', status: 'reviewed' }],
  publisher_ready: true, due: false, ...over,
})

function setup(queue: QueueEntry[]) {
  server.use(
    http.get('*/api/settings/schedule', () => HttpResponse.json({ timezone: 'Asia/Kolkata', slots: ['11:00'], days: [0, 1, 2, 3, 4], max_posts_per_day: 2, min_interval_minutes: 120 })),
    http.get('*/api/overview', () => HttpResponse.json({ counts: {}, upcoming: [], banners: [], services: {} })),
    http.get('*/api/queue', () => HttpResponse.json(queue)),
  )
  return renderApp(<AppConfigProvider><ScheduledTab /></AppConfigProvider>)
}

async function openDialog() {
  await userEvent.click(await screen.findByRole('button', { name: 'Publish now' }))
  return screen.findByRole('dialog')
}

describe('Publish now', () => {
  it('asks first, says it is public, and does nothing on Cancel', async () => {
    let calls = 0
    server.use(http.post('*/api/queue/3/publish-now', () => { calls++; return HttpResponse.json({}) }))
    setup([entry()])
    const dialog = await openDialog()
    expect(dialog).toHaveAccessibleName('Publish now to instagram?')
    expect(within(dialog).getByText(/public on instagram immediately/)).toBeInTheDocument()
    expect(within(dialog).getByText(/Acme Tech is hiring/)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(calls).toBe(0)
  })

  it('publishes, shows the success message and a toast', async () => {
    server.use(http.post('*/api/queue/3/publish-now', () => HttpResponse.json({ status: 'published', message: '', entry: entry({ status: 'published' }) })))
    const { store } = setup([entry()])
    const dialog = await openDialog()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Publish now' }))
    expect(await within(dialog).findByText(/Published\./)).toHaveTextContent('React Developer at Acme Tech')
    await waitFor(() => expect(store.getState().toasts.some((t) => t.title === 'Published')).toBe(true))
    expect(within(dialog).getAllByRole('button', { name: 'Close' }).length).toBeGreaterThan(0)
    expect(within(dialog).queryByRole('button', { name: /Publish now|Try again/ })).toBeNull()
  })

  it('shows the real reason when it fails, and offers to try again', async () => {
    let calls = 0
    server.use(http.post('*/api/queue/3/publish-now', () => {
      calls++
      return HttpResponse.json({ status: 'failed', message: 'Meta answered 190. The Meta token is invalid or expired.', entry: entry({ status: 'failed' }) })
    }))
    setup([entry()])
    const dialog = await openDialog()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Publish now' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('token is invalid or expired')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(calls).toBe(2))
  })

  it('warns that the post may be live when the outcome is unknown', async () => {
    server.use(http.post('*/api/queue/3/publish-now', () => HttpResponse.json({ status: 'failed', message: 'The connection broke after sending.', entry: entry({ status: 'failed', outcome_unknown: true }) })))
    setup([entry()])
    const dialog = await openDialog()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Publish now' }))
    expect(await screen.findByText(/post may be live\. Check your account/)).toBeInTheDocument()
  })

  it('shows the server refusal, for example a platform that is not connected', async () => {
    server.use(http.post('*/api/queue/3/publish-now', () => HttpResponse.json({ detail: 'instagram is not connected, so it cannot be published from here.', code: 'ScheduleError' }, { status: 409 })))
    setup([entry()])
    const dialog = await openDialog()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Publish now' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('is not connected')
  })

  it('the button is disabled when the platform is not connected', async () => {
    setup([entry({ publisher_ready: false })])
    expect(await screen.findByRole('button', { name: 'Publish now' })).toBeDisabled()
  })
})
