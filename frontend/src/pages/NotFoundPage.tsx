import { Compass } from 'lucide-react'
import { Link } from 'react-router-dom'
import { EmptyState } from '@/components/ui/Feedback'

export function NotFoundPage() {
  return (
    <EmptyState icon={Compass} title="Page not found" action={<Link className="btn btn-primary" to="/">Go to Overview</Link>}>
      That address does not exist in this app.
    </EmptyState>
  )
}
