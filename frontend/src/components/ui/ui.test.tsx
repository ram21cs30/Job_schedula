import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter } from 'react-router-dom'
import { makeStore } from '@/store'
import { pushToast } from '@/store/toastsSlice'
import { renderApp } from '@/test/utils'
import { Badge } from './Badge'
import { Banner } from './Feedback'
import { Button } from './Button'
import { CopyBox } from './CopyBox'
import { Check, Field, Input, Toggle } from './Fields'
import { Markdown } from './Markdown'
import { ConfirmDialog, Modal } from './Modal'
import { Tabs } from './Tabs'
import { Toasts } from './Toasts'

describe('Badge', () => {
  it('uses the same colour for the same meaning', () => {
    render(<><Badge value="published" /><Badge value="failed" /><Badge value="pending_approval" /><Badge value="whatever" /></>)
    expect(screen.getByText('published')).toHaveClass('badge-ok')
    expect(screen.getByText('failed')).toHaveClass('badge-bad')
    expect(screen.getByText('pending approval')).toHaveClass('badge-warn')
    expect(screen.getByText('whatever')).toHaveClass('badge-mute')
  })
})

describe('Button', () => {
  it('does nothing while loading and tells assistive tech it is busy', async () => {
    const onClick = vi.fn()
    render(<Button loading onClick={onClick}>Save</Button>)
    const button = screen.getByRole('button', { name: 'Save' })
    expect(button).toBeDisabled()
    expect(button).toHaveAttribute('aria-busy', 'true')
    await userEvent.click(button)
    expect(onClick).not.toHaveBeenCalled()
  })
})

describe('Field', () => {
  it('connects label, hint and error to the control', () => {
    render(<Field label="Email" hint="We never share it" error="Not valid" required><Input /></Field>)
    const input = screen.getByLabelText(/Email/)
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input).toHaveAccessibleDescription('We never share it Not valid')
    expect(screen.getByRole('alert')).toHaveTextContent('Not valid')
  })

  it('has no error markup when all is fine', () => {
    render(<Field label="Name"><Input /></Field>)
    expect(screen.getByLabelText('Name')).not.toHaveAttribute('aria-invalid')
    expect(screen.queryByRole('alert')).toBeNull()
  })
})

describe('Check and Toggle', () => {
  it('report the new value', async () => {
    const onCheck = vi.fn()
    const onToggle = vi.fn()
    render(<><Check label="Agree" checked={false} onChange={onCheck} /><Toggle label="Auto" checked={false} onChange={onToggle} hint="Careful" /></>)
    await userEvent.click(screen.getByLabelText('Agree'))
    await userEvent.click(screen.getByText('Auto'))
    expect(onCheck).toHaveBeenCalledWith(true)
    expect(onToggle).toHaveBeenCalledWith(true)
    expect(screen.getByRole('switch')).toBeInTheDocument()
  })
})

describe('Tabs', () => {
  function Demo() {
    const [value, setValue] = useState('a')
    return <Tabs label="Demo" value={value} onChange={setValue} items={[{ value: 'a', label: 'First' }, { value: 'b', label: 'Second', count: 3 }, { value: 'c', label: 'Third' }]} />
  }

  it('marks one tab selected and moves with the arrow keys, wrapping around', async () => {
    render(<Demo />)
    const first = screen.getByRole('tab', { name: 'First' })
    expect(first).toHaveAttribute('aria-selected', 'true')
    first.focus()
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: /Second/ })).toHaveAttribute('aria-selected', 'true')
    await userEvent.keyboard('{End}')
    expect(screen.getByRole('tab', { name: 'Third' })).toHaveAttribute('aria-selected', 'true')
    await userEvent.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: 'First' })).toHaveAttribute('aria-selected', 'true')
    await userEvent.keyboard('{ArrowLeft}')
    expect(screen.getByRole('tab', { name: 'Third' })).toHaveFocus()
  })

  it('only the selected tab is in the tab order, and a count is shown', () => {
    render(<Demo />)
    expect(screen.getByRole('tab', { name: 'First' })).toHaveAttribute('tabindex', '0')
    expect(screen.getByRole('tab', { name: /Second/ })).toHaveAttribute('tabindex', '-1')
    expect(screen.getByRole('tab', { name: /Second/ })).toHaveTextContent('3')
  })
})

describe('Modal', () => {
  it('closes with Escape, traps Tab, hides the page behind and gives focus back', async () => {
    const root = document.createElement('div')
    root.id = 'root'
    document.body.appendChild(root)
    function Demo() {
      const [open, setOpen] = useState(false)
      return (
        <>
          <button onClick={() => setOpen(true)}>Open</button>
          <Modal open={open} title="Details" onClose={() => setOpen(false)} footer={<Button>Last</Button>}>
            <input aria-label="First field" />
          </Modal>
        </>
      )
    }
    const { unmount } = render(<Demo />, { container: root.appendChild(document.createElement('div')) })
    const opener = screen.getByRole('button', { name: 'Open' })
    await userEvent.click(opener)

    const dialog = await screen.findByRole('dialog', { name: 'Details' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(root).toHaveAttribute('inert')
    expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus()

    await userEvent.tab()
    await userEvent.tab()
    expect(screen.getByRole('button', { name: 'Last' })).toHaveFocus()
    await userEvent.tab() // wraps to the first control instead of leaving the dialog
    expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus()

    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(root).not.toHaveAttribute('inert')
    expect(opener).toHaveFocus()
    unmount()
    root.remove()
  })

  it('with two dialogs open, Escape closes only the top one', async () => {
    const onOuter = vi.fn()
    const onInner = vi.fn()
    render(
      <>
        <Modal open title="Outer" onClose={onOuter}><p>outer</p></Modal>
        <Modal open title="Inner" onClose={onInner}><p>inner</p></Modal>
      </>,
    )
    await screen.findAllByRole('dialog')
    await userEvent.keyboard('{Escape}')
    expect(onInner).toHaveBeenCalledTimes(1)
    expect(onOuter).not.toHaveBeenCalled()
  })

  it('a click on the dark backdrop closes it, a click inside does not', async () => {
    const onClose = vi.fn()
    render(<Modal open title="Hi" onClose={onClose}><p>inside</p></Modal>)
    await userEvent.click(screen.getByText('inside'))
    expect(onClose).not.toHaveBeenCalled()
    await userEvent.pointer({ keys: '[MouseLeft>]', target: document.querySelector('.modal-backdrop')! })
    expect(onClose).toHaveBeenCalled()
  })

  it('ConfirmDialog calls the right callback', async () => {
    const onConfirm = vi.fn()
    const onCancel = vi.fn()
    render(<ConfirmDialog open title="Delete?" message="Sure?" confirmLabel="Delete" danger onConfirm={onConfirm} onCancel={onCancel} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Cancel' }))
    expect(onCancel).toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(onConfirm).toHaveBeenCalled()
  })
})

describe('Banner', () => {
  it('errors are announced as alerts and a link can be shown', () => {
    render(<MemoryRouter><Banner kind="error" to="/settings">Broken</Banner><Banner kind="info">FYI</Banner></MemoryRouter>)
    expect(screen.getByRole('alert')).toHaveTextContent('Broken')
    expect(screen.getByRole('link', { name: 'Open' })).toHaveAttribute('href', '/settings')
    expect(screen.getByText('FYI').closest('.banner')).toHaveAttribute('role', 'status')
  })
})

describe('Markdown', () => {
  it('shows headings, lists, quotes and tables from the weekly report', () => {
    const text = '# Weekly report\n\n## Summary\n\n- Posts: **3**\n- By hand: 1\n\n> Data limits apply.\n\n| Group | Posts |\n|---|---|\n| Backend | 2 |\n'
    render(<Markdown text={text} />)
    expect(screen.getByRole('heading', { level: 1, name: 'Weekly report' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'Summary' })).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
    expect(screen.getByText('3').tagName).toBe('STRONG')
    expect(screen.getByText('Data limits apply.').closest('blockquote')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Group' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'Backend' })).toBeInTheDocument()
  })

  it('never runs HTML that is inside the text', () => {
    const { container } = render(<Markdown text={'<img src=x onerror="alert(1)">\n\n**<script>alert(2)</script>**'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('script')).toBeNull()
    expect(container).toHaveTextContent('<img src=x onerror="alert(1)">')
  })
})

describe('CopyBox', () => {
  it('copies the text and says so, then goes back', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    renderApp(<CopyBox text="Hello post" />)
    await userEvent.click(screen.getByRole('button', { name: 'Copy' }))
    expect(writeText).toHaveBeenCalledWith('Hello post')
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
  })

  it('tells the user when copying is blocked', async () => {
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: vi.fn().mockRejectedValue(new Error('blocked')) }, configurable: true })
    document.execCommand = vi.fn().mockReturnValue(false)
    const store = makeStore()
    render(<Provider store={store}><CopyBox text="x" /></Provider>)
    await userEvent.click(screen.getByRole('button', { name: 'Copy' }))
    await waitFor(() => expect(store.getState().toasts[0]?.title).toBe('Could not copy'))
  })
})

describe('Toasts', () => {
  it('shows messages from the store and removes them after a while', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const store = makeStore()
    render(<Provider store={store}><Toasts /></Provider>)
    act(() => { store.dispatch(pushToast('success', 'Saved', 'All good')) })
    expect(await screen.findByText('Saved')).toBeInTheDocument()
    expect(screen.getByText('All good')).toBeInTheDocument()
    await act(async () => { vi.advanceTimersByTime(5000) })
    await waitFor(() => expect(store.getState().toasts).toHaveLength(0))
    vi.useRealTimers()
  })

  it('errors stay longer than good news and can be dismissed by hand', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const store = makeStore()
    render(<Provider store={store}><Toasts /></Provider>)
    act(() => { store.dispatch(pushToast('error', 'Broken')) })
    expect(await screen.findByRole('alert')).toHaveTextContent('Broken')
    await act(async () => { vi.advanceTimersByTime(5000) })
    expect(store.getState().toasts).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Dismiss' }))
    await waitFor(() => expect(store.getState().toasts).toHaveLength(0))
    vi.useRealTimers()
  })
})
