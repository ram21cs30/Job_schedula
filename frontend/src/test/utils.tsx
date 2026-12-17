import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter } from 'react-router-dom'
import type { Job, Post } from '@/api/types'
import { ThemeProvider } from '@/context/ThemeContext'
import { makeStore } from '@/store'

export function renderApp(ui: ReactElement, { route = '/' }: { route?: string } = {}) {
  const store = makeStore()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })
  const result = render(
    <Provider store={store}>
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
        </ThemeProvider>
      </QueryClientProvider>
    </Provider>,
  )
  return { ...result, store, queryClient }
}

export const makeJob = (over: Partial<Job> = {}): Job => ({
  id: 1, company: 'Acme Tech', title: 'React Developer', location: 'Pune, India', work_mode: 'hybrid', experience: '2 to 4 years',
  salary: null, skills: ['React'], description: 'Build things.', recruiter_email: null, application_email: null,
  application_link: 'https://acme.example/1', company_website: null, source: 'Manual', status: 'new', verification_status: 'unverified',
  duplicate_of_id: null, missing: ['salary'], collected_at: '2026-11-30T05:00:00+00:00', expires_at: null, ...over,
})

export const makePost = (over: Partial<Post> = {}): Post => ({
  id: 7, job_id: 1, job_ids: [1], platform: 'linkedin', style: 'professional', style_label: 'Professional recruitment', cta_type: 'apply',
  content: 'Acme Tech is hiring a React Developer.', ai_content: 'Acme Tech is hiring a React Developer.', edited: false,
  warnings: [], has_errors: false, missing_info: [], model_name: 'qwen2.5:3b', image_url: null, image_alt: null,
  status: 'pending_approval', approval_status: 'pending', created_at: '2026-11-30T05:00:00+00:00', updated_at: '2026-11-30T05:00:00+00:00',
  approved_at: null, whatsapp_text: '*Acme Tech is hiring a React Developer.*',
  jobs: [{ id: 1, title: 'React Developer', company: 'Acme Tech', location: 'Pune, India', application_link: 'https://acme.example/1', source: 'Manual', status: 'new' }],
  queue: null, published: null, ...over,
})
