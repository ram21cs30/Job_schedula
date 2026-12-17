import { Check, Copy } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useAppDispatch } from '@/store'
import { pushToast } from '@/store/toastsSlice'
import { Button } from './Button'

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // Older browsers or a blocked clipboard: select the text in a hidden box and use the old command.
    const area = document.createElement('textarea')
    area.value = text
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    const ok = document.execCommand?.('copy') ?? false
    area.remove()
    return ok
  }
}

/** Text in a box with a copy button. Used for posts you publish by hand. */
export function CopyBox({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false)
  const dispatch = useAppDispatch()

  useEffect(() => {
    if (!copied) return
    const timer = setTimeout(() => setCopied(false), 2000)
    return () => clearTimeout(timer)
  }, [copied])

  const onCopy = async () => {
    if (await copyText(text)) setCopied(true)
    else dispatch(pushToast('error', 'Could not copy', 'Select the text and copy it yourself.'))
  }

  return (
    <div className="codebox">
      <Button className="copy" size="sm" variant="secondary" icon={copied ? Check : Copy} onClick={onCopy} aria-label={copied ? 'Copied' : label}>
        {copied ? 'Copied' : ''}
      </Button>
      {text}
    </div>
  )
}
