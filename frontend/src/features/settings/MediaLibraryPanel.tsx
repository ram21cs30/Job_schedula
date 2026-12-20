import { Trash2, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { useMediaLibrary, useRemoveLibraryImage, useUploadLibraryImage } from '@/api/hooks'
import { AuthImage } from '@/components/ui/AuthImage'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { useToast } from '@/hooks/useToast'

export function MediaLibraryPanel() {
  const { data, isPending, error, refetch } = useMediaLibrary()
  const upload = useUploadLibraryImage()
  const remove = useRemoveLibraryImage()
  const toast = useToast()
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)

  if (isPending) return <LoadingBlock rows={5} />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />

  const run = () => {
    if (!file) return
    upload.mutate(file, {
      onSuccess: () => {
        toast.success('Photo added')
        setFile(null)
        if (input.current) input.current.value = ''
      },
    })
  }

  return (
    <div className="stack">
      <Card>
        <CardHeader title="Image library">
          Your own background photos (from any source: a photo editor, Antigravity, a stock photo site ...). One is picked at random for each
          post&apos;s image card, text overlaid on top -- no AI image API, no cost, never expires. Used only when Canva is not set up, or has no Brand
          Template saved.
        </CardHeader>
        <div className="stack">
          <div className="row">
            <input
              ref={input} type="file" accept="image/png,image/jpeg,image/webp" aria-label="Photo"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            <Button variant="primary" icon={Upload} loading={upload.isPending} disabled={!file} onClick={run}>Add</Button>
          </div>
          <FormError error={upload.error} />
          <p className="hint">PNG, JPEG or WEBP. Up to 8 MB.</p>
        </div>
      </Card>

      {data.length > 0 && (
        <Card>
          <CardHeader title={`Saved photos (${data.length})`} />
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 12 }}>
            {data.map((img) => (
              <div key={img.id} className="stack-sm" style={{ textAlign: 'center' }}>
                <AuthImage
                  src={img.url} alt={img.filename}
                  style={{ width: '100%', aspectRatio: '1', objectFit: 'cover', borderRadius: 'var(--radius)', border: '1px solid var(--border)' }}
                />
                <Button
                  icon={Trash2}
                  loading={remove.isPending}
                  onClick={() => remove.mutate(img.id, { onSuccess: () => toast.info('Removed') })}
                >
                  Remove
                </Button>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  )
}
