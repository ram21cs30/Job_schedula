import { CheckCircle2, Search, XCircle } from 'lucide-react'
import { useState } from 'react'
import { useCheckMeta, useDiscoverMeta, useMeta, useSelectMeta } from '@/api/hooks'
import type { MetaDiscovery } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { Banner, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Field, Input } from '@/components/ui/Fields'
import { useToast } from '@/hooks/useToast'

// What the token must be allowed to do. The names are Meta's.
export const REQUIRED_PERMISSIONS = [
  'instagram_basic', 'instagram_content_publish', 'pages_show_list', 'pages_read_engagement', 'pages_manage_posts',
]

function Row({ label, ok, detail }: { label: string; ok: boolean; detail?: string }) {
  return (
    <li className="row-between">
      <span>
        {label}
        {detail ? <span className="muted"> {detail}</span> : null}
      </span>
      <Badge value={ok ? 'ready' : 'not set'} kind={ok ? 'ok' : 'warn'} />
    </li>
  )
}

function Found({ found, onUse, busy }: { found: MetaDiscovery; onUse: (pageId: string, pageName: string, igId: string, igName: string) => void; busy: boolean }) {
  const [page, setPage] = useState(found.pages[0]?.id ?? '')
  const chosenPage = found.pages.find((p) => p.id === page)
  const [ig, setIg] = useState('')
  const options = found.instagram_accounts
  const igId = ig || chosenPage?.instagram?.id || options[0]?.id || ''
  const igName = options.find((a) => a.id === igId)?.username ?? ''
  const missing = found.permissions ? REQUIRED_PERMISSIONS.filter((p) => !found.permissions!.includes(p)) : []

  return (
    <div className="stack">
      {found.identity && (
        <p>
          This token belongs to <strong>{found.identity.name || 'a system user'}</strong> <span className="mono muted">{found.identity.id}</span>.
        </p>
      )}
      {found.permissions ? (
        <div className="stack-sm">
          <h3>Permissions this token has</h3>
          <div className="chips" aria-label="Granted permissions">
            {REQUIRED_PERMISSIONS.map((p) => {
              const has = found.permissions!.includes(p)
              return (
                <span key={p} className={`badge ${has ? 'badge-ok' : 'badge-bad'}`}>
                  {has ? <CheckCircle2 size={14} aria-hidden /> : <XCircle size={14} aria-hidden />} {p}
                </span>
              )
            })}
          </div>
          {missing.length > 0 && (
            <Banner kind="warning">
              Missing: {missing.join(', ')}. Make a new token in Business Settings and tick these permissions, or posting will be refused.
            </Banner>
          )}
        </div>
      ) : (
        <Banner kind="info">Meta did not list this token&apos;s permissions. That is normal for system user tokens. Posting tells you if one is missing.</Banner>
      )}

      {found.pages.length > 0 && (
        <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="stack-sm">
          <legend className="label">Facebook Page</legend>
          {found.pages.map((p) => (
            <label key={p.id} className="check">
              <input type="radio" name="meta-page" checked={page === p.id} onChange={() => { setPage(p.id); setIg('') }} />
              <span>
                <strong>{p.name || p.id}</strong> <span className="mono muted">{p.id}</span>
                {p.instagram ? <span className="muted"> · Instagram @{p.instagram.username}</span> : <span className="muted"> · no Instagram linked</span>}
              </span>
            </label>
          ))}
        </fieldset>
      )}

      {options.length > 0 && (
        <fieldset style={{ border: 0, padding: 0, margin: 0 }} className="stack-sm">
          <legend className="label">Instagram account</legend>
          {options.map((a) => (
            <label key={a.id} className="check">
              <input type="radio" name="meta-ig" checked={igId === a.id} onChange={() => setIg(a.id)} />
              <span><strong>@{a.username || a.id}</strong> <span className="mono muted">{a.id}</span></span>
            </label>
          ))}
        </fieldset>
      )}

      {found.notes.length > 0 && (
        <div className="stack-sm">
          {found.notes.map((n, i) => <Banner key={i} kind="info">{n}</Banner>)}
        </div>
      )}

      <div>
        <Button variant="primary" disabled={!page} loading={busy} onClick={() => onUse(page, chosenPage?.name ?? '', igId, igName)}>
          Use this Page{igId ? ' and Instagram account' : ''}
        </Button>
      </div>
    </div>
  )
}

export function MetaPanel() {
  const { data, isPending, error, refetch } = useMeta()
  const discover = useDiscoverMeta()
  const check = useCheckMeta()
  const select = useSelectMeta()
  const toast = useToast()
  const [page, setPage] = useState<string | null>(null)
  const [ig, setIg] = useState<string | null>(null)

  if (isPending) return <LoadingBlock rows={5} />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />
  const pageValue = page ?? data.page_id
  const igValue = ig ?? data.instagram_id

  const save = (page_id: string, page_name = '', instagram_id = '', instagram_username = '') =>
    select.mutate({ page_id, page_name, instagram_id, instagram_username }, { onSuccess: () => toast.success('Saved', 'Facebook and Instagram will use these accounts.') })

  return (
    <div className="stack">
      <Card>
        <CardHeader title="Instagram and Facebook">
          Posts go out through Meta&apos;s official Graph API. You need a token from Business Settings, kept only in the <span className="mono">.env</span> file as
          META_ACCESS_TOKEN. Never paste it into a chat or a screenshot.
        </CardHeader>
        <ul className="stack-sm" style={{ listStyle: 'none', padding: 0, margin: '0 0 16px' }}>
          <Row label="META_ACCESS_TOKEN in .env" ok={data.token_set} />
          <Row label="Facebook Page id saved" ok={!!data.page_id} detail={data.page_name ? `(${data.page_name})` : data.page_id ? `(${data.page_id})` : ''} />
          <Row label="Instagram account id saved" ok={!!data.instagram_id} detail={data.instagram_username ? `(@${data.instagram_username})` : data.instagram_id ? `(${data.instagram_id})` : ''} />
        </ul>
        <div className="row">
          <Badge value={data.facebook_ready ? 'ready' : 'not ready'} kind={data.facebook_ready ? 'ok' : 'warn'} label={`Facebook: ${data.facebook_ready ? 'ids saved' : 'not set up'}`} />
          <Badge value={data.instagram_ready ? 'ready' : 'not ready'} kind={data.instagram_ready ? 'ok' : 'warn'} label={`Instagram: ${data.instagram_ready ? 'ids saved' : 'not set up'}`} />
        </div>
        {data.token_set && (data.facebook_ready || data.instagram_ready) && (
          <p className="hint" style={{ marginTop: 12 }}>
            &quot;ids saved&quot; only means they are stored here. Meta has not confirmed them yet. Press &quot;Check these ids&quot; below to confirm.
          </p>
        )}
        {!data.token_set && <div style={{ marginTop: 14 }}><Banner kind="warning">Add META_ACCESS_TOKEN to .env, then restart the app (python run.py all).</Banner></div>}
      </Card>

      <Card>
        <CardHeader title="Find my accounts">
          Asks Meta which Pages and Instagram accounts your token can reach. This only reads, it never posts.
        </CardHeader>
        <div className="row">
          <Button icon={Search} variant="primary" loading={discover.isPending} disabled={!data.token_set} onClick={() => discover.mutate()}>
            Find my accounts
          </Button>
        </div>
        <div style={{ marginTop: 12 }}><FormError error={discover.error} /></div>
        {discover.data && (
          <div style={{ marginTop: 16 }}>
            <Found found={discover.data} busy={select.isPending} onUse={(p, pn, i, iu) => save(p, pn, i, iu)} />
          </div>
        )}
        <div style={{ marginTop: 12 }}><FormError error={select.error} /></div>
      </Card>

      <Card>
        <CardHeader title="Or type the ids">
          Page id and Instagram account id are numbers (Business Settings shows them under Pages and Instagram accounts). Ids set in .env win over these.
          With a system user token, typing the ids is the reliable way, because such tokens often cannot list their accounts.
        </CardHeader>
        <form className="row" style={{ alignItems: 'flex-end' }} onSubmit={(e) => { e.preventDefault(); save(pageValue, data.page_name, igValue, data.instagram_username) }}>
          <Field label="Facebook Page id"><Input inputMode="numeric" value={pageValue} onChange={(e) => setPage(e.target.value)} disabled={data.ids_from_env.page} /></Field>
          <Field label="Instagram account id"><Input inputMode="numeric" value={igValue} onChange={(e) => setIg(e.target.value)} disabled={data.ids_from_env.instagram} /></Field>
          <Button loading={check.isPending} disabled={!data.token_set || (!pageValue && !igValue)} onClick={() => check.mutate({ page_id: pageValue, instagram_id: igValue })}>
            Check these ids
          </Button>
          <Button type="submit" variant="primary" loading={select.isPending} disabled={!pageValue}>Save ids</Button>
        </form>
        <div style={{ marginTop: 12 }}><FormError error={check.error} /></div>
        {check.data && (
          <div className="stack-sm" style={{ marginTop: 12 }} aria-label="Result of the check">
            {check.data.page && <Banner kind="success">Page found: <strong>{check.data.page.name}</strong> <span className="mono">{check.data.page.id}</span>{check.data.can_post_to_page ? '. The token can post as this Page.' : '.'}</Banner>}
            {check.data.instagram && <Banner kind="success">Instagram found: <strong>@{check.data.instagram.username}</strong> <span className="mono">{check.data.instagram.id}</span></Banner>}
            {check.data.instagram_from_page && !check.data.instagram && (
              <Banner kind="info">
                Instagram linked to this Page: <strong>@{check.data.instagram_from_page.username}</strong> <span className="mono">{check.data.instagram_from_page.id}</span>{' '}
                <Button size="sm" onClick={() => setIg(check.data!.instagram_from_page!.id)}>Use this one</Button>
              </Banner>
            )}
            {check.data.notes.map((n, i) => <Banner key={i} kind="warning">{n}</Banner>)}
          </div>
        )}
      </Card>

      <Card>
        <CardHeader title="Good to know" />
        <ul className="stack-sm" style={{ margin: 0, paddingLeft: 20 }}>
          <li>Instagram posts need an <strong>image</strong> (the image card). A text-only Instagram post is not possible.</li>
          <li>Instagram has no clickable links in captions. The apply link is written as plain text.</li>
          <li>Instagram allows 2200 characters and 30 hashtags. The fact check warns you before approving.</li>
          <li>The image is uploaded to your Facebook Page as a hidden helper photo so Instagram can fetch it, then that photo is deleted. Nobody sees it.</li>
          <li>For your own account, Meta&apos;s Standard Access is enough. No App Review is needed.</li>
        </ul>
      </Card>
    </div>
  )
}
