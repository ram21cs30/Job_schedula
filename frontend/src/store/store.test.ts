import { clearDraft, setDraft } from './draftsSlice'
import { makeStore } from './index'
import { dismissToast, pushToast } from './toastsSlice'
import { emptyJobFilters, resetJobFilters, selectJob, setGenerator, setJobFilter, setMobileNav, toggleSidebar } from './uiSlice'

describe('ui slice', () => {
  it('starts with no filters and nothing selected', () => {
    const { ui } = makeStore().getState()
    expect(ui.jobFilters).toEqual(emptyJobFilters)
    expect(ui.selectedJobId).toBeNull()
    expect(ui.generator.platform).toBe('linkedin')
  })

  it('keeps job filters between changes and can reset them', () => {
    const store = makeStore()
    store.dispatch(setJobFilter({ company: 'acme' }))
    store.dispatch(setJobFilter({ status: 'new' }))
    expect(store.getState().ui.jobFilters).toMatchObject({ company: 'acme', status: 'new', title: '' })
    store.dispatch(resetJobFilters())
    expect(store.getState().ui.jobFilters).toEqual(emptyJobFilters)
  })

  it('remembers the sidebar choice in storage', () => {
    const store = makeStore()
    store.dispatch(toggleSidebar())
    expect(store.getState().ui.sidebarCollapsed).toBe(true)
    expect(localStorage.getItem('ui.sidebarCollapsed')).toBe('1')
    expect(makeStore().getState().ui.sidebarCollapsed).toBe(true) // a new visit starts collapsed
    store.dispatch(toggleSidebar())
    expect(localStorage.getItem('ui.sidebarCollapsed')).toBe('0')
  })

  it('tracks the open job, the phone menu and the generator choices', () => {
    const store = makeStore()
    store.dispatch(selectJob(5))
    store.dispatch(setMobileNav(true))
    store.dispatch(setGenerator({ jobId: 9, style: 'referral' }))
    store.dispatch(setGenerator({ roundupJobIds: [1, 2] }))
    const { ui } = store.getState()
    expect(ui.selectedJobId).toBe(5)
    expect(ui.mobileNavOpen).toBe(true)
    expect(ui.generator).toEqual({ jobId: 9, style: 'referral', platform: 'linkedin', roundupJobIds: [1, 2] })
  })
})

describe('drafts slice', () => {
  it('keeps unsaved text per post and drops it when asked', () => {
    const store = makeStore()
    store.dispatch(setDraft({ postId: 1, text: 'one' }))
    store.dispatch(setDraft({ postId: 2, text: 'two' }))
    store.dispatch(setDraft({ postId: 1, text: 'one again' }))
    expect(store.getState().drafts).toEqual({ 1: 'one again', 2: 'two' })
    store.dispatch(clearDraft(1))
    expect(store.getState().drafts).toEqual({ 2: 'two' })
  })
})

describe('toasts slice', () => {
  it('adds, dismisses and limits messages', () => {
    const store = makeStore()
    for (let i = 0; i < 6; i++) store.dispatch(pushToast('info', `message ${i}`))
    const toasts = store.getState().toasts
    expect(toasts).toHaveLength(4) // the oldest are dropped
    expect(toasts[0].title).toBe('message 2')
    store.dispatch(dismissToast(toasts[0].id))
    expect(store.getState().toasts).toHaveLength(3)
  })

  it('gives every message its own id and keeps the kind and text', () => {
    const store = makeStore()
    store.dispatch(pushToast('error', 'Could not finish that', 'Server said no'))
    store.dispatch(pushToast('success', 'Saved'))
    const [a, b] = store.getState().toasts
    expect(a.id).not.toBe(b.id)
    expect(a).toMatchObject({ kind: 'error', message: 'Server said no' })
    expect(b.message).toBeUndefined()
  })
})
