import { useEffect, useState, type CSSProperties } from 'react'
import { fetchBlob } from '@/api/client'
import { Skeleton } from './Feedback'

/** An image from the API. It is downloaded with the login token, then shown from memory. */
export function AuthImage(
  { src, alt, className, style }: { src: string; alt: string; className?: string; style?: CSSProperties },
) {
  const [url, setUrl] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    let objectUrl: string | null = null
    setUrl(null)
    setFailed(false)
    fetchBlob(src, controller.signal)
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob)
        setUrl(objectUrl)
      })
      .catch((error) => {
        if (!(error instanceof DOMException && error.name === 'AbortError')) setFailed(true)
      })
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [src])

  if (failed) return <p className="muted">The image could not be loaded.</p>
  if (!url) return <Skeleton height={200} width={320} />
  return <img src={url} alt={alt} className={className ?? 'post-image'} style={style} />
}
