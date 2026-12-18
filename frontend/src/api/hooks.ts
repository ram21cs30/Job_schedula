// React Query hooks: every read (useQuery) and every change (useMutation) of server data lives here.
// Changes refresh exactly the lists they affect, so every page stays correct without manual reloads.

import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { api, LONG } from './client'
import type {
  Analytics, AuthStatus, AutomationSettings, AISettings, AIProviderInfo, CanvaState, CollectResult, CreatedJob, CsvResult, DiscoveryRun,
  DiscoverySettings, DuplicatePair, Job, JobFilters, JobInput, JobUpdate, LinkedInState, MaintenanceStats, MediaLibraryImage,
  ManualMetrics, MetaCheck, MetaDiscovery, MetaState, Overview, PublishNowResult, Post, PostFilters, PublishedPost, QueueEntry, ScheduleSettings, SettingsMap,
  SettingsOptions, StyleInfo,
} from './types'

export const qk = {
  auth: ['auth'] as const,
  overview: ['overview'] as const,
  jobs: (filters?: JobFilters) => ['jobs', filters ?? {}] as const,
  jobSources: ['jobs', 'sources'] as const,
  duplicates: ['jobs', 'duplicates'] as const,
  posts: (filters?: PostFilters) => ['posts', filters ?? {}] as const,
  styles: ['posts', 'styles'] as const,
  queue: (statuses?: string) => ['queue', statuses ?? 'all'] as const,
  nextSlot: ['queue', 'next-slot'] as const,
  published: ['published'] as const,
  analytics: ['analytics'] as const,
  reports: ['analytics', 'reports'] as const,
  report: (name: string) => ['analytics', 'reports', name] as const,
  setting: (name: string) => ['settings', name] as const,
  options: ['settings', 'options'] as const,
  aiModels: ['settings', 'ai-models'] as const,
  aiProviders: ['settings', 'ai-providers'] as const,
  linkedin: ['settings', 'linkedin'] as const,
  canva: ['settings', 'canva'] as const,
  telegram: ['settings', 'telegram'] as const,
  meta: ['settings', 'meta'] as const,
  maintenance: ['maintenance'] as const,
  mediaLibrary: ['settings', 'media-library'] as const,
}

/**
 * After most changes these are stale: counts, lists and the overview banners.
 * It does NOT wait for the refetch. If it did, the screen that made the change could be removed
 * (for example an approved post leaves the 'needs approval' list) before the success message ran.
 */
function refresh(qc: QueryClient, ...roots: string[]): void {
  for (const root of new Set(['overview', ...roots])) void qc.invalidateQueries({ queryKey: [root] })
}

// ---------- auth ----------

export const useAuthStatus = () => useQuery({ queryKey: qk.auth, queryFn: () => api.get<AuthStatus>('/api/auth/status'), retry: false, staleTime: 0 })

// ---------- overview ----------

export const useOverview = () =>
  useQuery({ queryKey: qk.overview, queryFn: () => api.get<Overview>('/api/overview'), refetchInterval: 30_000 })

// ---------- jobs ----------

export const useJobs = (filters: JobFilters) =>
  useQuery({
    queryKey: qk.jobs(filters),
    queryFn: () => api.get<Job[]>('/api/jobs', { ...filters, limit: 300 }),
    placeholderData: keepPreviousData,
  })

export const useJobSources = () => useQuery({ queryKey: qk.jobSources, queryFn: () => api.get<string[]>('/api/jobs/sources') })
export const useDuplicates = () => useQuery({ queryKey: qk.duplicates, queryFn: () => api.get<DuplicatePair[]>('/api/jobs/duplicates') })

export function useCreateJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (input: JobInput) => api.post<CreatedJob>('/api/jobs', input),
    onSuccess: () => refresh(qc, 'jobs'),
    meta: { silent: true },
  })
}

export function useUpdateJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, changes }: { id: number; changes: JobUpdate }) => api.patch<Job>(`/api/jobs/${id}`, changes),
    onSuccess: () => refresh(qc, 'jobs', 'posts'),
    meta: { silent: true },
  })
}

export function useSetJobStatus() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) => api.patch<Job>(`/api/jobs/${id}/status`, { status }),
    onSuccess: () => refresh(qc, 'jobs'),
  })
}

export function useDeleteJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.delete<{ deleted: number }>(`/api/jobs/${id}`, { confirm: true }),
    onSuccess: () => refresh(qc, 'jobs'),
  })
}

export function useResolveDuplicate() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, isDuplicate }: { id: number; isDuplicate: boolean }) =>
      api.post<Job>(`/api/jobs/${id}/resolve-duplicate`, { is_duplicate: isDuplicate }),
    onSuccess: () => refresh(qc, 'jobs'),
  })
}

export function useImportCsv() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return api.upload<CsvResult>('/api/jobs/import-csv', form)
    },
    onSuccess: () => refresh(qc, 'jobs'),
    meta: { silent: true },
  })
}

export function useRunDiscovery() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<DiscoveryRun[]>('/api/discovery/run', {}, { timeoutMs: LONG }),
    onSuccess: () => refresh(qc, 'jobs'),
    meta: { silent: true },
  })
}

// ---------- posts ----------

export const usePosts = (filters: PostFilters = {}, enabled = true) =>
  useQuery({ queryKey: qk.posts(filters), queryFn: () => api.get<Post[]>('/api/posts', { ...filters }), enabled })

export const useStyles = () => useQuery({ queryKey: qk.styles, queryFn: () => api.get<StyleInfo[]>('/api/posts/styles'), staleTime: Infinity })

const postsChanged = (qc: QueryClient) => refresh(qc, 'posts', 'queue', 'jobs', 'published', 'analytics')

export function useGeneratePost() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { job_id: number; style?: string; platform: string }) => api.post<Post>('/api/posts', v, { timeoutMs: LONG }),
    onSuccess: () => postsChanged(qc),
    meta: { silent: true },
  })
}

export function useGenerateRoundup() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { job_ids: number[]; platform: string }) => api.post<Post>('/api/posts/roundup', v, { timeoutMs: LONG }),
    onSuccess: () => postsChanged(qc),
    meta: { silent: true },
  })
}

export function useEditPost() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, content }: { id: number; content: string }) => api.patch<Post>(`/api/posts/${id}`, { content }),
    onSuccess: () => postsChanged(qc),
    meta: { silent: true },
  })
}

export function useApprovePost() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, override }: { id: number; override?: boolean }) => api.post<Post>(`/api/posts/${id}/approve`, { override: !!override }),
    onSuccess: () => postsChanged(qc),
    meta: { silent: true },
  })
}

export function useRejectPost() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: (id: number) => api.post<Post>(`/api/posts/${id}/reject`), onSuccess: () => postsChanged(qc) })
}

export function useRegeneratePost() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, style }: { id: number; style?: string }) => api.post<Post>(`/api/posts/${id}/regenerate`, { style }, { timeoutMs: LONG }),
    onSuccess: () => postsChanged(qc),
    meta: { silent: true },
  })
}

export function useClonePost() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, platform }: { id: number; platform: string }) => api.post<Post>(`/api/posts/${id}/clone`, { platform }),
    onSuccess: () => postsChanged(qc),
    meta: { silent: true },
  })
}

export function useCreateImage() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: (id: number) => api.post<Post>(`/api/posts/${id}/image`, {}, { timeoutMs: 120_000 }), onSuccess: () => postsChanged(qc), meta: { silent: true } })
}

export function useRemoveImage() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: (id: number) => api.delete<Post>(`/api/posts/${id}/image`), onSuccess: () => postsChanged(qc), meta: { silent: true } })
}

export function useMarkPublished() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, url }: { id: number; url?: string }) => api.post<Post>(`/api/posts/${id}/mark-published`, { url: url || null }),
    onSuccess: () => postsChanged(qc),
    meta: { silent: true },
  })
}

// ---------- queue ----------

export const useQueue = (statuses?: string) =>
  useQuery({ queryKey: qk.queue(statuses), queryFn: () => api.get<QueueEntry[]>('/api/queue', { status: statuses }), refetchInterval: 30_000 })

export const useNextSlot = () => useQuery({ queryKey: qk.nextSlot, queryFn: () => api.get<{ when: string | null }>('/api/queue/next-slot') })

const queueChanged = (qc: QueryClient) => refresh(qc, 'queue', 'posts')

export function useSchedulePost() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { post_id: number; when?: string; ignore_limits?: boolean }) => api.post<QueueEntry>('/api/queue', v),
    onSuccess: () => queueChanged(qc),
    meta: { silent: true },
  })
}

export function useReschedule() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, when, ignore_limits }: { id: number; when: string; ignore_limits?: boolean }) =>
      api.patch<QueueEntry>(`/api/queue/${id}`, { when, ignore_limits: !!ignore_limits }),
    onSuccess: () => queueChanged(qc),
    meta: { silent: true },
  })
}

export function useCancelScheduled() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: (id: number) => api.post<QueueEntry>(`/api/queue/${id}/cancel`), onSuccess: () => queueChanged(qc) })
}

export function usePublishNow() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.post<PublishNowResult>(`/api/queue/${id}/publish-now`, {}, { timeoutMs: LONG }),
    onSuccess: () => {
      refresh(qc, 'queue', 'posts', 'published', 'jobs', 'analytics')
    },
    meta: { silent: true },
  })
}

export function useRetryQueue() {
  const qc = useQueryClient()
  return useMutation({ mutationFn: (id: number) => api.post<QueueEntry>(`/api/queue/${id}/retry`), onSuccess: () => queueChanged(qc) })
}

// ---------- published and analytics ----------

export const usePublished = () => useQuery({ queryKey: qk.published, queryFn: () => api.get<PublishedPost[]>('/api/published') })

export function useAddMetrics() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, values }: { id: number; values: ManualMetrics }) => api.post<PublishedPost>(`/api/published/${id}/metrics`, values),
    onSuccess: () => refresh(qc, 'published', 'analytics'),
    meta: { silent: true },
  })
}

export const useAnalytics = () => useQuery({ queryKey: qk.analytics, queryFn: () => api.get<Analytics>('/api/analytics') })

export function useCollectMetrics() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<CollectResult>('/api/analytics/collect', {}, { timeoutMs: 120_000 }),
    onSuccess: () => refresh(qc, 'published', 'analytics'),
    meta: { silent: true },
  })
}

export function useWriteReport() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<{ name: string; text: string }>('/api/analytics/report'),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.reports }),
  })
}

export const useReports = () => useQuery({ queryKey: qk.reports, queryFn: () => api.get<string[]>('/api/analytics/reports') })

export const useReport = (name: string | null) =>
  useQuery({
    queryKey: qk.report(name ?? ''),
    queryFn: () => api.get<{ name: string; text: string }>(`/api/analytics/reports/${name}`),
    enabled: !!name,
  })

// ---------- settings ----------

export function useSetting<K extends keyof SettingsMap>(name: K) {
  return useQuery({ queryKey: qk.setting(name), queryFn: () => api.get<SettingsMap[K]>(`/api/settings/${name}`) })
}

export function useSaveSetting<K extends keyof SettingsMap>(name: K) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (value: SettingsMap[K]) => api.put<SettingsMap[K]>(`/api/settings/${name}`, value),
    onSuccess: (saved) => {
      qc.setQueryData(qk.setting(name), saved)
      refresh(qc, 'settings', 'queue')
    },
    meta: { silent: true },
  })
}

export const useSettingsOptions = () =>
  useQuery({ queryKey: qk.options, queryFn: () => api.get<SettingsOptions>('/api/settings/options'), staleTime: Infinity })

export const useAiModels = () => useQuery({ queryKey: qk.aiModels, queryFn: () => api.get<{ installed: string[] }>('/api/settings/ai/models') })

export const useAiProviders = () =>
  useQuery({ queryKey: qk.aiProviders, queryFn: () => api.get<{ providers: AIProviderInfo[] }>('/api/settings/ai/providers') })

export const useTestAi = () =>
  useMutation({ mutationFn: () => api.post<{ text: string; seconds: number }>('/api/settings/ai/test', {}, { timeoutMs: LONG }), meta: { silent: true } })

export const useSaveAiKey = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { provider: string; api_key: string }) => api.post<{ saved: boolean }>('/api/settings/ai/key', body),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.aiProviders }),
    meta: { silent: true },
  })
}

export const useRemoveAiKey = () => {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (provider: string) => api.delete<{ saved: boolean }>(`/api/settings/ai/key/${provider}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.aiProviders }),
    meta: { silent: true },
  })
}

export const useLinkedIn = () => useQuery({ queryKey: qk.linkedin, queryFn: () => api.get<LinkedInState>('/api/settings/linkedin/status') })
export const useMeta = () => useQuery({ queryKey: qk.meta, queryFn: () => api.get<MetaState>('/api/settings/meta/status') })

export const useDiscoverMeta = () =>
  useMutation({ mutationFn: () => api.post<MetaDiscovery>('/api/settings/meta/discover', {}, { timeoutMs: 60_000 }), meta: { silent: true } })

export const useCheckMeta = () =>
  useMutation({
    mutationFn: (v: { page_id: string; instagram_id: string }) => api.post<MetaCheck>('/api/settings/meta/check', v, { timeoutMs: 60_000 }),
    meta: { silent: true },
  })

export function useSelectMeta() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { page_id: string; page_name?: string; instagram_id?: string; instagram_username?: string }) =>
      api.post<MetaState>('/api/settings/meta/select', v),
    onSuccess: (state) => {
      qc.setQueryData(qk.meta, state)
      refresh(qc, 'settings')
    },
    meta: { silent: true },
  })
}

export const useTelegram = () => useQuery({ queryKey: qk.telegram, queryFn: () => api.get<{ configured: boolean }>('/api/settings/telegram') })

export function useFindPages() {
  return useMutation({ mutationFn: () => api.post<{ pages: string[] }>('/api/settings/linkedin/find-pages'), meta: { silent: true } })
}

export function useChoosePage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { org_id: string; name?: string }) => api.post<LinkedInState>('/api/settings/linkedin/organization', v),
    onSuccess: (state) => {
      qc.setQueryData(qk.linkedin, state)
      refresh(qc, 'settings')
    },
    meta: { silent: true },
  })
}

export function useDisconnectLinkedIn() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<LinkedInState>('/api/settings/linkedin/disconnect'),
    onSuccess: (state) => {
      qc.setQueryData(qk.linkedin, state)
      refresh(qc, 'settings')
    },
  })
}

export const useCanva = () => useQuery({ queryKey: qk.canva, queryFn: () => api.get<CanvaState>('/api/settings/canva/status') })

export function useAddCanvaTemplate() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (v: { template_id: string; name?: string }) => api.post<CanvaState>('/api/settings/canva/brand-template', v),
    onSuccess: (state) => {
      qc.setQueryData(qk.canva, state)
      refresh(qc, 'settings')
    },
    meta: { silent: true },
  })
}

export function useRemoveCanvaTemplate() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (templateId: string) => api.delete<CanvaState>(`/api/settings/canva/brand-template/${encodeURIComponent(templateId)}`),
    onSuccess: (state) => {
      qc.setQueryData(qk.canva, state)
      refresh(qc, 'settings')
    },
  })
}

export const useMediaLibrary = () =>
  useQuery({ queryKey: qk.mediaLibrary, queryFn: () => api.get<MediaLibraryImage[]>('/api/media-library') })

export function useUploadLibraryImage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return api.upload<MediaLibraryImage>('/api/media-library', form)
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.mediaLibrary }),
  })
}

export function useRemoveLibraryImage() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.delete(`/api/media-library/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.mediaLibrary }),
  })
}

export function useDisconnectCanva() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<CanvaState>('/api/settings/canva/disconnect'),
    onSuccess: (state) => {
      qc.setQueryData(qk.canva, state)
      refresh(qc, 'settings')
    },
  })
}

// ---------- maintenance ----------

export const useMaintenanceStats = () => useQuery({ queryKey: qk.maintenance, queryFn: () => api.get<MaintenanceStats>('/api/maintenance/stats') })
export const useBackup = () => useMutation({ mutationFn: () => api.post<{ path: string }>('/api/maintenance/backup'), meta: { silent: true } })
export const useIntegrity = () => useMutation({ mutationFn: () => api.post<{ result: string }>('/api/maintenance/integrity'), meta: { silent: true } })

export function usePruneLogs() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (days: number) => api.post<{ removed: number }>('/api/maintenance/prune-logs', { days }),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.maintenance }),
    meta: { silent: true },
  })
}

export type { AISettings, AutomationSettings, DiscoverySettings, ScheduleSettings }
