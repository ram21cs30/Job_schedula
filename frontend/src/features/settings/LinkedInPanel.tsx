import { Link2Off, LogIn, Search } from 'lucide-react'
import { useState } from 'react'
import { useChoosePage, useDisconnectLinkedIn, useFindPages, useLinkedIn, useTelegram } from '@/api/hooks'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { Banner, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Field, Input } from '@/components/ui/Fields'
import { ConfirmDialog } from '@/components/ui/Modal'
import { useToast } from '@/hooks/useToast'

function Status({ label, ok }: { label: string; ok: boolean }) {
  return (
    <li className="row-between">
      <span>{label}</span>
      <Badge value={ok ? 'ready' : 'not set'} kind={ok ? 'ok' : 'warn'} />
    </li>
  )
}

export function LinkedInPanel() {
  const { data, isPending, error, refetch } = useLinkedIn()
  const telegram = useTelegram()
  const find = useFindPages()
  const choose = useChoosePage()
  const disconnect = useDisconnectLinkedIn()
  const toast = useToast()
  const [org, setOrg] = useState<string | null>(null)
  const [name, setName] = useState<string | null>(null)
  const [confirm, setConfirm] = useState(false)

  if (isPending) return <LoadingBlock rows={5} />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />
  const pages = find.data?.pages ?? []
  const orgValue = org ?? data.organization_id ?? pages[0] ?? ''
  const nameValue = name ?? data.organization_name ?? ''

  return (
    <div className="stack">
      <Card>
        <CardHeader title="LinkedIn">
          Publishing uses LinkedIn&apos;s official API only. It needs a LinkedIn developer app linked to your Company Page, and LinkedIn must approve the Community
          Management API (w_organization_social) for it. Approval is not guaranteed. Without it, everything else still works and you copy approved posts by hand.
        </CardHeader>
        <ul className="stack-sm" style={{ listStyle: 'none', padding: 0, margin: '0 0 16px' }}>
          <Status label="App keys in .env" ok={data.app_keys_set} />
          <Status label="Token encryption key in .env" ok={data.encryption_key_set} />
          <Status label="Logged in to LinkedIn" ok={data.connected} />
          <Status label="Page selected" ok={!!data.organization_id} />
        </ul>
        {data.expired && <Banner kind="warning">The saved login has expired. Log in again.</Banner>}
        {data.connected && data.days_left !== null && (
          <p className="muted" style={{ marginBottom: 12 }}>
            Login valid for about {data.days_left} more day(s). {data.has_refresh_token ? 'It can renew itself.' : 'LinkedIn then asks you to log in again.'}
          </p>
        )}
        {data.scope && <p className="muted" style={{ marginBottom: 12 }}>Granted permissions: <span className="mono">{data.scope}</span></p>}
        <div className="row">
          {data.can_login ? (
            <a className="btn btn-primary" href={data.login_url}>
              <LogIn size={18} aria-hidden /> Log in to LinkedIn
            </a>
          ) : (
            <Button variant="primary" icon={LogIn} disabled>Log in to LinkedIn</Button>
          )}
          {!data.can_login && <span className="muted">Set LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET and TOKEN_ENCRYPTION_KEY in .env first.</span>}
        </div>
        <p className="hint" style={{ marginTop: 10 }}>Requested permissions: <span className="mono">{data.requested_scopes}</span> · API version {data.api_version}</p>
      </Card>

      {data.connected && (
        <Card>
          <CardHeader title="Page to post as" />
          <div className="stack">
            <div className="row">
              <Button icon={Search} loading={find.isPending} onClick={() => find.mutate(undefined, { onSuccess: (r) => !r.pages.length && toast.info('LinkedIn returned no Pages', 'Type your Page id below.') })}>
                Find the Pages I administer
              </Button>
              {pages.length > 0 && <span className="muted">Pages you administer: {pages.join(', ')}</span>}
            </div>
            <FormError error={find.error} />
            <form className="row" style={{ alignItems: 'flex-end' }} onSubmit={(e) => { e.preventDefault(); choose.mutate({ org_id: orgValue, name: nameValue || undefined }, { onSuccess: () => toast.success('Page saved') }) }}>
              <Field label="Page id" hint="The numbers in your Page admin address."><Input inputMode="numeric" value={orgValue} onChange={(e) => setOrg(e.target.value)} /></Field>
              <Field label="Page name (optional)"><Input value={nameValue} onChange={(e) => setName(e.target.value)} /></Field>
              <Button type="submit" variant="primary" loading={choose.isPending} disabled={!orgValue}>Use this Page</Button>
            </form>
            <FormError error={choose.error} />
            <div><Button icon={Link2Off} onClick={() => setConfirm(true)}>Disconnect</Button></div>
          </div>
        </Card>
      )}

      <Card>
        <CardHeader title="Telegram (optional, free)" />
        <ul className="stack-sm" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          <Status label="TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env" ok={!!telegram.data?.configured} />
        </ul>
        <p className="hint" style={{ marginTop: 10 }}>
          WhatsApp groups, Instagram, Facebook and Threads are not connected: WhatsApp has no posting API for groups, and the others need a Meta developer app.
          Use the copy boxes in the post editor for WhatsApp.
        </p>
      </Card>

      <ConfirmDialog
        open={confirm}
        danger
        title="Remove the saved LinkedIn login?"
        message={<p>Publishing stops until you log in again. Your posts and history are not touched.</p>}
        confirmLabel="Disconnect"
        loading={disconnect.isPending}
        onCancel={() => setConfirm(false)}
        onConfirm={() => disconnect.mutate(undefined, { onSuccess: () => { setConfirm(false); toast.info('Disconnected') }, onError: () => setConfirm(false) })}
      />
    </div>
  )
}
