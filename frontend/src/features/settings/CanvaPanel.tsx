import { Link2Off, LogIn, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useAddCanvaTemplate, useCanva, useDisconnectCanva, useRemoveCanvaTemplate } from '@/api/hooks'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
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

export function CanvaPanel() {
  const { data, isPending, error, refetch } = useCanva()
  const save = useAddCanvaTemplate()
  const remove = useRemoveCanvaTemplate()
  const disconnect = useDisconnectCanva()
  const toast = useToast()
  const [templateId, setTemplateId] = useState('')
  const [name, setName] = useState('')
  const [confirm, setConfirm] = useState(false)

  if (isPending) return <LoadingBlock rows={5} />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />

  return (
    <div className="stack">
      <Card>
        <CardHeader title="Canva">
          Fills your own Canva Brand Template with each job&apos;s title, company and details, then exports it as the post image. If your template
          has a &quot;photo&quot; image field, a brand-new AI image (Canva MCP) is generated and placed there first -- turn on &quot;Canva MCP&quot;
          under Outside Canva &gt; Configuration &gt; Integration methods in the developer portal to enable this. AI video is not available yet
          (Canva has no video-generation API). If anything here is not set up or fails, posts fall back to the built-in local card.
        </CardHeader>
        <ul className="stack-sm" style={{ listStyle: 'none', padding: 0, margin: '0 0 16px' }}>
          <Status label="App keys in .env" ok={data.app_keys_set} />
          <Status label="Token encryption key in .env" ok={data.encryption_key_set} />
          <Status label="Logged in to Canva" ok={data.connected} />
          <Status label="Brand Template id saved" ok={data.brand_templates.length > 0} />
        </ul>
        {data.scope && <p className="muted" style={{ marginBottom: 12 }}>Granted permissions: <span className="mono">{data.scope}</span></p>}
        <div className="row">
          {data.can_login ? (
            <a className="btn btn-primary" href={data.login_url}>
              <LogIn size={18} aria-hidden /> Log in to Canva
            </a>
          ) : (
            <Button variant="primary" icon={LogIn} disabled>Log in to Canva</Button>
          )}
          {!data.can_login && <span className="muted">Set CANVA_CLIENT_ID, CANVA_CLIENT_SECRET and TOKEN_ENCRYPTION_KEY in .env first.</span>}
        </div>
      </Card>

      {data.connected && (
        <Card>
          <CardHeader title="Brand Templates">
            Save several, and one is picked at random for each post, for variety.
          </CardHeader>
          <div className="stack">
            {data.brand_templates.length > 0 && (
              <ul className="stack-sm" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {data.brand_templates.map((t) => (
                  <li key={t.template_id} className="row-between">
                    <span>{t.name ? `${t.name} ` : ''}<span className="mono">{t.template_id}</span></span>
                    <Button
                      icon={Trash2}
                      loading={remove.isPending}
                      onClick={() => remove.mutate(t.template_id, { onSuccess: () => toast.info('Removed') })}
                    >
                      Remove
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            <form
              className="row"
              style={{ alignItems: 'flex-end' }}
              onSubmit={(e) => {
                e.preventDefault()
                save.mutate(
                  { template_id: templateId, name: name || undefined },
                  { onSuccess: () => { toast.success('Brand Template added'); setTemplateId(''); setName('') } },
                )
              }}
            >
              <Field label="Brand Template id" hint="From the template's Canva share link, the part after /design/ and before /view or /edit.">
                <Input value={templateId} onChange={(e) => setTemplateId(e.target.value)} />
              </Field>
              <Field label="Name (optional, just a label)"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
              <Button type="submit" variant="primary" loading={save.isPending} disabled={!templateId}>Add</Button>
            </form>
            <FormError error={save.error} />
            <p className="hint">Each template needs text placeholders named exactly: title, company, details, brand (and optionally an image field named photo).</p>
            <div><Button icon={Link2Off} onClick={() => setConfirm(true)}>Disconnect</Button></div>
          </div>
        </Card>
      )}

      <ConfirmDialog
        open={confirm}
        danger
        title="Remove the saved Canva login?"
        message={<p>Posts fall back to the local card until you log in again.</p>}
        confirmLabel="Disconnect"
        loading={disconnect.isPending}
        onCancel={() => setConfirm(false)}
        onConfirm={() => disconnect.mutate(undefined, { onSuccess: () => { setConfirm(false); toast.info('Disconnected') }, onError: () => setConfirm(false) })}
      />
    </div>
  )
}
