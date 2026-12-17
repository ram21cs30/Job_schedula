import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import type { MetaDiscovery, MetaState } from '@/api/types'
import { server } from '@/test/server'
import { renderApp } from '@/test/utils'
import { MetaPanel, REQUIRED_PERMISSIONS } from './MetaPanel'

const state = (over: Partial<MetaState> = {}): MetaState => ({
  token_set: true, app_secret_set: false, api_version: 'v27.0', page_id: '', page_name: '', instagram_id: '', instagram_username: '',
  ids_from_env: { page: false, instagram: false }, facebook_ready: false, instagram_ready: false, ...over,
})

const found = (over: Partial<MetaDiscovery> = {}): MetaDiscovery => ({
  identity: { id: '61597008817176', name: 'Ram' },
  pages: [
    { id: '100', name: 'Demo Page', instagram: { id: '200', username: 'demo_ig' } },
    { id: '101', name: 'Other Page', instagram: null },
  ],
  instagram_accounts: [{ id: '200', username: 'demo_ig' }, { id: '300', username: 'second_ig' }],
  permissions: [...REQUIRED_PERMISSIONS], notes: [], ...over,
})

describe('MetaPanel', () => {
  it('shows what is set up and what is not, without any token', async () => {
    server.use(http.get('*/api/settings/meta/status', () => HttpResponse.json(state({ page_id: '100', page_name: 'Demo Page', facebook_ready: true }))))
    renderApp(<MetaPanel />)
    expect(await screen.findByText('META_ACCESS_TOKEN in .env')).toBeInTheDocument()
    expect(screen.getByText('Facebook: ids saved')).toBeInTheDocument()
    expect(screen.getByText('Instagram: not set up')).toBeInTheDocument()
    expect(screen.getByText(/\(Demo Page\)/)).toBeInTheDocument()
    expect(screen.getByText(/Never paste it into a chat/)).toBeInTheDocument()
  })

  it('without a token the search is disabled and the fix is explained', async () => {
    server.use(http.get('*/api/settings/meta/status', () => HttpResponse.json(state({ token_set: false }))))
    renderApp(<MetaPanel />)
    expect(await screen.findByRole('button', { name: 'Find my accounts' })).toBeDisabled()
    expect(screen.getByText(/Add META_ACCESS_TOKEN to .env, then restart/)).toBeInTheDocument()
  })

  it('finds accounts, warns about a missing permission, and saves the chosen Page and Instagram', async () => {
    let saved: unknown
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state())),
      http.post('*/api/settings/meta/discover', () => HttpResponse.json(found({ permissions: REQUIRED_PERMISSIONS.filter((p) => p !== 'pages_manage_posts') }))),
      http.post('*/api/settings/meta/select', async ({ request }) => { saved = await request.json(); return HttpResponse.json(state({ page_id: '100', instagram_id: '200', facebook_ready: true, instagram_ready: true })) }),
    )
    const { store } = renderApp(<MetaPanel />)
    await userEvent.click(await screen.findByRole('button', { name: 'Find my accounts' }))
    expect(await screen.findByText(/Missing: pages_manage_posts/)).toBeInTheDocument()
    const perms = screen.getByLabelText('Granted permissions')
    expect(within(perms).getAllByText(/instagram_basic|instagram_content_publish|pages_/)).toHaveLength(5)
    expect(screen.getByLabelText(/Demo Page/)).toBeChecked() // the first Page is pre-selected
    expect(screen.getByRole('radio', { name: /^@demo_ig/ })).toBeChecked() // and the Instagram linked to it
    await userEvent.click(screen.getByRole('button', { name: 'Use this Page and Instagram account' }))
    await waitFor(() => expect(saved).toEqual({ page_id: '100', page_name: 'Demo Page', instagram_id: '200', instagram_username: 'demo_ig' }))
    await waitFor(() => expect(store.getState().toasts.some((t) => t.title === 'Saved')).toBe(true))
  })

  it('another Page and another Instagram account can be picked', async () => {
    let saved: unknown
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state())),
      http.post('*/api/settings/meta/discover', () => HttpResponse.json(found())),
      http.post('*/api/settings/meta/select', async ({ request }) => { saved = await request.json(); return HttpResponse.json(state()) }),
    )
    renderApp(<MetaPanel />)
    await userEvent.click(await screen.findByRole('button', { name: 'Find my accounts' }))
    await userEvent.click(await screen.findByLabelText(/Other Page/))
    await userEvent.click(screen.getByLabelText(/@second_ig/))
    await userEvent.click(screen.getByRole('button', { name: /Use this Page/ }))
    await waitFor(() => expect(saved).toEqual({ page_id: '101', page_name: 'Other Page', instagram_id: '300', instagram_username: 'second_ig' }))
  })

  it('shows the hints when nothing is found, and says so when Meta hides the permissions', async () => {
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state())),
      http.post('*/api/settings/meta/discover', () => HttpResponse.json({ pages: [], instagram_accounts: [], permissions: null, notes: ['No Page was found. In Business Settings, assign your Page to the system user.'] })),
    )
    renderApp(<MetaPanel />)
    await userEvent.click(await screen.findByRole('button', { name: 'Find my accounts' }))
    expect(await screen.findByText(/No Page was found/)).toBeInTheDocument()
    expect(screen.getByText(/did not list this token/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Use this Page/ })).toBeDisabled()
  })

  it('shows the reason when Meta refuses', async () => {
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state())),
      http.post('*/api/settings/meta/discover', () => HttpResponse.json({ detail: 'Meta answered 400. The Meta token is invalid or expired.', code: 'GraphError' }, { status: 502 })),
    )
    renderApp(<MetaPanel />)
    await userEvent.click(await screen.findByRole('button', { name: 'Find my accounts' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('invalid or expired')
  })

  it('ids can be typed, and ids from .env are locked', async () => {
    let saved: unknown
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state({ instagram_id: '777', ids_from_env: { page: false, instagram: true } }))),
      http.post('*/api/settings/meta/select', async ({ request }) => { saved = await request.json(); return HttpResponse.json(state()) }),
    )
    renderApp(<MetaPanel />)
    const pageField = await screen.findByLabelText('Facebook Page id')
    expect(screen.getByLabelText('Instagram account id')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Save ids' })).toBeDisabled()
    await userEvent.type(pageField, '555')
    await userEvent.click(screen.getByRole('button', { name: 'Save ids' }))
    await waitFor(() => expect(saved).toMatchObject({ page_id: '555', instagram_id: '777' }))
  })

  it('shows the server message for a bad id', async () => {
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state())),
      http.post('*/api/settings/meta/select', () => HttpResponse.json({ detail: [{ loc: ['page_id'], msg: 'Value error, an id is a number, for example 17841400000000000' }], code: 'ValidationError' }, { status: 422 })),
    )
    renderApp(<MetaPanel />)
    await userEvent.type(await screen.findByLabelText('Facebook Page id'), 'abc')
    await userEvent.click(screen.getByRole('button', { name: 'Save ids' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('an id is a number')
  })

  it('shows who the token belongs to after finding accounts', async () => {
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state())),
      http.post('*/api/settings/meta/discover', () => HttpResponse.json(found())),
    )
    renderApp(<MetaPanel />)
    await userEvent.click(await screen.findByRole('button', { name: 'Find my accounts' }))
    expect(await screen.findByText(/This token belongs to/)).toHaveTextContent('Ram')
    expect(screen.getByText('61597008817176')).toBeInTheDocument()
  })

  it('checks typed ids, confirms the Page, and offers the Instagram linked to it', async () => {
    const asked: unknown[] = []
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state())),
      http.post('*/api/settings/meta/check', async ({ request }) => {
        asked.push(await request.json())
        return HttpResponse.json({ page: { id: '100', name: 'SmartVidhya' }, instagram: null, instagram_from_page: { id: '200', username: 'kalkisofthub' }, can_post_to_page: true, notes: [] })
      }),
    )
    renderApp(<MetaPanel />)
    const check = await screen.findByRole('button', { name: 'Check these ids' })
    expect(check).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Facebook Page id'), '100')
    await userEvent.click(check)
    const result = await screen.findByLabelText('Result of the check')
    expect(within(result).getByText(/Page found/)).toHaveTextContent('SmartVidhya')
    expect(within(result).getByText(/The token can post as this Page/)).toBeInTheDocument()
    expect(asked).toEqual([{ page_id: '100', instagram_id: '' }])
    await userEvent.click(within(result).getByRole('button', { name: 'Use this one' }))
    expect(screen.getByLabelText('Instagram account id')).toHaveValue('200')
  })

  it('explains why a check failed', async () => {
    server.use(
      http.get('*/api/settings/meta/status', () => HttpResponse.json(state())),
      http.post('*/api/settings/meta/check', () => HttpResponse.json({ page: null, instagram: null, instagram_from_page: null, can_post_to_page: null, notes: ['Page 100: Meta answered 400. Unsupported get request.'] })),
    )
    renderApp(<MetaPanel />)
    await userEvent.type(await screen.findByLabelText('Facebook Page id'), '100')
    await userEvent.click(screen.getByRole('button', { name: 'Check these ids' }))
    expect(await screen.findByText(/Unsupported get request/)).toBeInTheDocument()
  })
})
