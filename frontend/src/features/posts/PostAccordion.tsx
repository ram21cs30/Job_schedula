import { AnimatePresence, motion } from 'framer-motion'
import { ChevronDown } from 'lucide-react'
import { useState } from 'react'
import type { Post } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Card } from '@/components/ui/Card'
import { truncate } from '@/lib/format'
import { PostEditor } from './PostEditor'

interface Props {
  posts: Post[]
  /** Ids that start open. */
  openIds?: number[]
}

/** A list of posts. Each row opens into the full editor. */
export function PostAccordion({ posts, openIds = [] }: Props) {
  const [open, setOpen] = useState<Set<number>>(new Set(openIds))
  const toggle = (id: number) =>
    setOpen((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  return (
    <div className="stack-sm">
      {posts.map((post) => {
        const isOpen = open.has(post.id)
        return (
          <Card key={post.id} style={{ padding: 0 }}>
            <button
              type="button"
              aria-expanded={isOpen}
              aria-controls={`post-panel-${post.id}`}
              onClick={() => toggle(post.id)}
              style={{ display: 'flex', width: '100%', alignItems: 'center', gap: 12, padding: '14px 20px', background: 'none', border: 0, cursor: 'pointer', textAlign: 'left', minHeight: 56 }}
            >
              <span className="mono muted">#{post.id}</span>
              <Badge value={post.status} />
              <Badge value={post.platform} kind="info" />
              <span style={{ flex: 1, minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{truncate(post.content, 120)}</span>
              {post.warnings.length > 0 && <Badge value="warn" kind={post.has_errors ? 'bad' : 'warn'} label={`${post.warnings.length} fact-check`} />}
              <motion.span animate={{ rotate: isOpen ? 180 : 0 }} transition={{ duration: 0.15 }} style={{ display: 'flex' }}>
                <ChevronDown size={20} aria-hidden />
              </motion.span>
            </button>
            <AnimatePresence initial={false}>
              {isOpen && (
                <motion.div
                  id={`post-panel-${post.id}`}
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: 'auto', opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={{ duration: 0.2 }}
                  style={{ overflow: 'hidden' }}
                >
                  <div style={{ padding: '4px 20px 20px', borderTop: '1px solid var(--border)', paddingTop: 20 }}>
                    <PostEditor post={post} />
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </Card>
        )
      })}
    </div>
  )
}
