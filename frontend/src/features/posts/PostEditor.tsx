import { Check, ClipboardCheck, Copy, Image as ImageIcon, ImageOff, RefreshCw, Save, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  useApprovePost, useClonePost, useCreateImage, useEditPost, useRegeneratePost, useRejectPost, useRemoveImage,
  useSettingsOptions, useStyles,
} from '@/api/hooks'
import type { Post } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { AuthImage } from '@/components/ui/AuthImage'
import { CopyBox } from '@/components/ui/CopyBox'
import { Banner, FormError } from '@/components/ui/Feedback'
import { Check as Checkbox, Field, Select, Textarea } from '@/components/ui/Fields'
import { ConfirmDialog } from '@/components/ui/Modal'
import { useAppConfig } from '@/context/AppConfigContext'
import { useToast } from '@/hooks/useToast'
import { useAppDispatch, useAppSelector } from '@/store'
import { clearDraft, setDraft } from '@/store/draftsSlice'

const LOCKED = ['scheduled', 'publishing', 'published', 'failed']
const MAX_CHARS = 3000

export function PostWarnings({ post }: { post: Post }) {
  return (
    <div className="warn-list">
      {post.missing_info.length > 0 && <Banner kind="info">Missing in the job data (left out of the post): {post.missing_info.join(', ')}.</Banner>}
      {post.warnings.map((w, i) => (
        <Banner key={`${w.code}-${i}`} kind={w.level === 'error' ? 'error' : 'warning'}>{w.message}</Banner>
      ))}
      {post.warnings.length === 0 && <Banner kind="success">Fact check found nothing wrong.</Banner>}
    </div>
  )
}

export function PostEditor({ post }: { post: Post }) {
  const dispatch = useAppDispatch()
  const toast = useToast()
  const { dateTime } = useAppConfig()
  const draft = useAppSelector((s) => s.drafts[post.id])
  const text = draft ?? post.content
  const dirty = text !== post.content
  const locked = LOCKED.includes(post.status)

  const styles = useStyles()
  const options = useSettingsOptions()
  const [style, setStyle] = useState('')
  const [override, setOverride] = useState(false)
  const [confirm, setConfirm] = useState<null | 'reject' | 'regenerate'>(null)
  const [target, setTarget] = useState('')

  const edit = useEditPost()
  const approve = useApprovePost()
  const reject = useRejectPost()
  const regenerate = useRegeneratePost()
  const createImage = useCreateImage()
  const removeImage = useRemoveImage()
  const clone = useClonePost()

  const otherPlatforms = (options.data?.platforms ?? []).filter((p) => p !== post.platform)
  const cloneTo = target || otherPlatforms[0] || ''

  const save = () =>
    edit.mutate({ id: post.id, content: text }, { onSuccess: () => { dispatch(clearDraft(post.id)); toast.success('Saved', 'The post needs approval again.') } })

  const onApprove = () =>
    approve.mutate({ id: post.id, override }, { onSuccess: () => { setOverride(false); toast.success('Approved') } })

  return (
    <div className="stack">
      <div className="row">
        <Badge value={post.status} />
        <Badge value={post.approval_status} />
        <Badge value={post.platform} kind="info" />
        <Badge value={post.style} kind="mute" label={post.style_label} />
        {post.edited && <Badge value="edited" kind="mute" label="edited by you" />}
        <span className="muted">Written {dateTime(post.created_at)}{post.model_name ? ` by ${post.model_name}` : ''}</span>
      </div>

      {post.jobs.length > 0 && (
        <p className="muted">
          For:{' '}
          {post.jobs.map((j, i) => (
            <span key={j.id}>
              {i > 0 && ', '}
              {j.application_link ? <a href={j.application_link} target="_blank" rel="noreferrer noopener">{j.title} at {j.company}</a> : `${j.title} at ${j.company}`}
            </span>
          ))}
        </p>
      )}

      <div className="split">
        <div className="stack-sm">
          <Field label="Post text" hint={`${text.length} of ${MAX_CHARS} characters. You can change anything. The fact check runs again when you save.`}>
            <Textarea
              rows={14}
              value={text}
              disabled={locked}
              onChange={(e) => dispatch(setDraft({ postId: post.id, text: e.target.value }))}
              aria-invalid={text.length > MAX_CHARS || undefined}
            />
          </Field>
          {dirty && !locked && <p className="muted">You have changes that are not saved yet.</p>}
        </div>
        <div className="stack-sm">
          <h3>Fact check</h3>
          <PostWarnings post={post} />
          {post.image_url && (
            <div className="stack-sm">
              <h3>Image</h3>
              <AuthImage src={post.image_url} alt={post.image_alt ?? 'Post image'} />
            </div>
          )}
        </div>
      </div>

      {locked ? (
        <Banner kind="info" to="/queue" linkLabel="Open the queue">This post is &quot;{post.status}&quot;, so it cannot be changed here.</Banner>
      ) : (
        <>
          {post.has_errors && post.status !== 'approved' && !dirty && (
            <Checkbox label="I read the red messages and still want to approve this post" checked={override} onChange={setOverride} />
          )}
          <FormError error={edit.error ?? approve.error ?? regenerate.error ?? clone.error ?? createImage.error ?? removeImage.error} />
          <div className="row">
            <Button icon={Save} loading={edit.isPending} disabled={!dirty} onClick={save}>Save edits</Button>
            <Button
              variant="primary" icon={Check} loading={approve.isPending}
              disabled={dirty || post.status === 'approved' || (post.has_errors && !override)}
              onClick={onApprove}
              title={dirty ? 'Save your edits first' : undefined}
            >
              Approve
            </Button>
            <Button icon={X} onClick={() => setConfirm('reject')}>Reject</Button>
            {post.status === 'approved' && <Link className="btn btn-secondary" to="/queue?tab=schedule"><ClipboardCheck size={18} aria-hidden /> Schedule it</Link>}
          </div>

          <details>
            <summary style={{ cursor: 'pointer', fontWeight: 600, minHeight: 32 }}>More: rewrite, image, copy, other platforms</summary>
            <div className="stack" style={{ marginTop: 14 }}>
              {post.style !== 'roundup' && (
                <div className="row" style={{ alignItems: 'flex-end' }}>
                  <Field label="Style for the rewrite">
                    <Select value={style} onChange={(e) => setStyle(e.target.value)}>
                      <option value="">Automatic (rotates styles)</option>
                      {styles.data?.filter((s) => s.per_job).map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
                    </Select>
                  </Field>
                  <Button icon={RefreshCw} loading={regenerate.isPending} onClick={() => (post.edited || dirty ? setConfirm('regenerate') : regenerate.mutate({ id: post.id, style: style || undefined }, { onSuccess: () => toast.success('Rewritten', 'Review it again.') }))}>
                    Regenerate
                  </Button>
                  {regenerate.isPending && <span className="muted">The local AI can take up to a minute.</span>}
                </div>
              )}
              {post.style === 'roundup' && (
                <Button icon={RefreshCw} loading={regenerate.isPending} onClick={() => regenerate.mutate({ id: post.id }, { onSuccess: () => toast.success('Rewritten') })}>Rewrite the intro</Button>
              )}
              <div className="row">
                {post.image_url ? (
                  <Button icon={ImageOff} loading={removeImage.isPending} onClick={() => removeImage.mutate(post.id, { onSuccess: () => toast.info('Image removed') })}>Remove image</Button>
                ) : null}
                <Button icon={ImageIcon} loading={createImage.isPending} onClick={() => createImage.mutate(post.id, { onSuccess: () => toast.success('Image created') })}>
                  {post.image_url ? 'New image card' : 'Create image card'}
                </Button>
              </div>
              {otherPlatforms.length > 0 && (
                <div className="row" style={{ alignItems: 'flex-end' }}>
                  <Field label="Copy this post to another platform">
                    <Select value={cloneTo} onChange={(e) => setTarget(e.target.value)}>
                      {otherPlatforms.map((p) => <option key={p} value={p}>{p}</option>)}
                    </Select>
                  </Field>
                  <Button icon={Copy} loading={clone.isPending} onClick={() => clone.mutate({ id: post.id, platform: cloneTo }, { onSuccess: () => toast.success(`Copy for ${cloneTo} created`, 'It needs its own approval.') })}>Create copy</Button>
                </div>
              )}
              <div className="stack-sm">
                <h3>Copy the text</h3>
                <CopyBox text={text} />
                <h3>WhatsApp version</h3>
                <p className="muted">WhatsApp has no posting API for groups, so paste this one yourself.</p>
                <CopyBox text={post.whatsapp_text} />
              </div>
            </div>
          </details>
        </>
      )}

      <ConfirmDialog
        open={confirm === 'reject'}
        title="Reject this post?"
        message={<p>It will be closed and not published. You can write a new post for the job afterwards.</p>}
        confirmLabel="Reject"
        danger
        loading={reject.isPending}
        onCancel={() => setConfirm(null)}
        onConfirm={() => reject.mutate(post.id, { onSuccess: () => { setConfirm(null); dispatch(clearDraft(post.id)); toast.info('Post rejected') }, onError: () => setConfirm(null) })}
      />
      <ConfirmDialog
        open={confirm === 'regenerate'}
        title="Rewrite and lose your edits?"
        message={<p>The AI will write a new version. Your own changes to this post are replaced.</p>}
        confirmLabel="Rewrite"
        loading={regenerate.isPending}
        onCancel={() => setConfirm(null)}
        onConfirm={() =>
          regenerate.mutate({ id: post.id, style: style || undefined }, {
            onSuccess: () => { setConfirm(null); dispatch(clearDraft(post.id)); toast.success('Rewritten', 'Review it again.') },
            onError: () => setConfirm(null),
          })
        }
      />
    </div>
  )
}
