// Shapes of the JSON the Python API sends. Times are ISO strings in UTC.

export type WarningItem = { level: 'error' | 'warning'; code: string; message: string }

export interface JobBrief {
  id: number
  title: string
  company: string
  location: string | null
  application_link: string | null
  source: string | null
  status: string
}

export interface Job {
  id: number
  company: string
  title: string
  location: string | null
  work_mode: string | null
  experience: string | null
  salary: string | null
  skills: string[]
  description: string | null
  recruiter_email: string | null
  application_email: string | null
  application_link: string | null
  company_website: string | null
  source: string | null
  status: string
  verification_status: string
  duplicate_of_id: number | null
  missing: string[]
  collected_at: string
  expires_at: string | null
}

export interface JobInput {
  company: string
  title: string
  location?: string
  work_mode?: string
  experience?: string
  salary?: string
  skills?: string
  description?: string
  recruiter_email?: string
  application_email?: string
  application_link?: string
  company_website?: string
  expiration_date?: string | null
}

export type JobUpdate = Partial<Omit<JobInput, 'skills'>> & { skills?: string | string[] }

export interface JobFilters {
  company: string
  title: string
  location: string
  source: string
  status: string
}

export interface CreatedJob {
  job: Job
  possible_duplicates: number[]
}

export interface DuplicatePair {
  job: Job
  original: Job | null
}

export interface CsvResult {
  created: number
  skipped: { row: number; reason: string }[]
  errors: { row: number; problems: string[] }[]
}

export interface QueueBrief {
  id: number
  scheduled_for: string
  status: string
  attempts: number
  last_error: string | null
  outcome_unknown: boolean
}

export interface PublishedBrief {
  id: number
  method: 'api' | 'manual'
  external_id: string | null
  external_url: string | null
  published_at: string
}

export interface Post {
  id: number
  job_id: number | null
  job_ids: number[]
  platform: string
  style: string
  style_label: string
  cta_type: string | null
  content: string
  ai_content: string
  edited: boolean
  warnings: WarningItem[]
  has_errors: boolean
  missing_info: string[]
  model_name: string | null
  image_url: string | null
  image_alt: string | null
  status: string
  approval_status: string
  created_at: string
  updated_at: string
  approved_at: string | null
  whatsapp_text: string
  jobs: JobBrief[]
  queue: QueueBrief | null
  published: PublishedBrief | null
}

export interface PostFilters {
  status?: string
  platform?: string
  job_id?: number
}

export interface StyleInfo {
  key: string
  label: string
  per_job: boolean
}

export interface QueueEntry {
  id: number
  post_id: number
  platform: string
  scheduled_for: string
  status: string
  attempts: number
  max_attempts: number
  next_attempt_at: string | null
  last_error: string | null
  outcome_unknown: boolean
  content: string
  post_status: string
  approval_status: string
  image_url: string | null
  jobs: JobBrief[]
  publisher_ready: boolean
  due: boolean
}

export interface PublishNowResult {
  status: 'published' | 'retry_scheduled' | 'failed' | 'busy'
  message: string
  entry: QueueEntry
}

export interface Metrics {
  impressions: number | null
  unique_impressions: number | null
  clicks: number | null
  reactions: number | null
  comments: number | null
  shares: number | null
  engagement: number | null
  source: 'api' | 'manual'
  fetched_at: string
}

export interface PublishedPost {
  id: number
  post_id: number
  platform: string
  method: 'api' | 'manual'
  external_id: string | null
  external_url: string | null
  published_at: string
  result: string | null
  content: string
  style: string
  jobs: JobBrief[]
  metrics: Metrics | null
  can_fetch_metrics: boolean
}

export interface ManualMetrics {
  impressions?: number
  clicks?: number
  reactions?: number
  comments?: number
  shares?: number
}

export interface Banner {
  level: 'error' | 'warning' | 'info'
  code: string
  message: string
  to: string | null
}

export interface Overview {
  counts: {
    jobs_total: number
    jobs_new: number
    posts_generated: number
    pending_approval: number
    scheduled: number
    published: number
    failed: number
  }
  upcoming: { id: number; post_id: number; platform: string; scheduled_for: string; status: string; preview: string }[]
  banners: Banner[]
  services: {
    ollama: boolean
    models: string[]
    worker: boolean
    images: boolean
    linkedin_keys: boolean
    linkedin_connected: boolean
    telegram: boolean
    facebook: boolean
    instagram: boolean
  }
}

export interface AnalyticsPost {
  published_id: number
  published_at: string
  platform: string
  method: string
  title: string
  style: string
  cta_type: string | null
  category: string
  has_image: boolean
  impressions: number | null
  clicks: number | null
  reactions: number | null
  comments: number | null
  shares: number | null
  engagement: number | null
  metrics_source: string | null
}

export interface Analytics {
  days: number
  linkedin_connected: boolean
  totals: { posts: number; with_numbers: number; impressions: number; interactions: number }
  posts: AnalyticsPost[]
}

export interface CollectResult {
  checked: number
  saved: number
  no_data: number
  skipped_reason: string | null
  errors: string[]
}

export interface DiscoveryRun {
  source: string
  fetched: number
  new: number
  updated: number
  duplicates: number
  filtered_out: number
  invalid: number
  expired: number
  error: string | null
}

// ----- settings -----

export interface RssFeed {
  name: string
  url: string
  company_in_title: boolean
}

export interface DiscoverySettings {
  keywords: string[]
  locations: string[]
  experience_levels: string[]
  greenhouse_boards: string[]
  lever_companies: string[]
  rss_feeds: RssFeed[]
  max_jobs_per_run: number
  interval_hours: number
  max_age_days: number
  repost_after_days: number
  verify_links: boolean
}

export interface ScheduleSettings {
  timezone: string
  slots: string[]
  days: number[]
  max_posts_per_day: number
  min_interval_minutes: number
}

export interface AutomationSettings {
  auto_generate: boolean
  drafts_per_run: number
  platforms: string[]
  enabled_styles: string[]
  make_images: boolean
  auto_schedule_approved: boolean
  require_approval: boolean
  auto_publish_enabled: boolean
  trusted_sources: string[]
}

export interface AISettings {
  provider: string
  model: string
  timeout_seconds: number
}

export interface AIProviderInfo {
  id: string
  label: string
  needs_api_key: boolean
  has_api_key: boolean
  default_model: string
  hint: string
  docs_url: string
}

export interface SettingsMap {
  discovery: DiscoverySettings
  schedule: ScheduleSettings
  automation: AutomationSettings
  ai: AISettings
}

export interface SettingsOptions {
  platforms: string[]
  styles: { key: string; label: string }[]
  timezones: string[]
  day_names: string[]
}

export interface LinkedInState {
  app_keys_set: boolean
  encryption_key_set: boolean
  connected: boolean
  expired: boolean
  days_left: number | null
  has_refresh_token: boolean
  organization_id: string | null
  organization_name: string | null
  scope: string | null
  requested_scopes: string
  api_version: string
  login_url: string
  can_login: boolean
}

export interface CanvaState {
  app_keys_set: boolean
  encryption_key_set: boolean
  connected: boolean
  expired: boolean
  has_refresh_token: boolean
  brand_templates: { template_id: string; name: string | null }[]
  scope: string | null
  login_url: string
  can_login: boolean
}

export interface MediaLibraryImage {
  id: number
  filename: string
  url: string
}

export interface MetaState {
  token_set: boolean
  app_secret_set: boolean
  api_version: string
  page_id: string
  page_name: string
  instagram_id: string
  instagram_username: string
  ids_from_env: { page: boolean; instagram: boolean }
  facebook_ready: boolean
  instagram_ready: boolean
}

export interface MetaPage {
  id: string
  name: string
  instagram: { id: string; username: string } | null
}

export interface MetaDiscovery {
  identity: { id: string; name: string } | null
  pages: MetaPage[]
  instagram_accounts: { id: string; username: string }[]
  permissions: string[] | null
  notes: string[]
}

export interface MetaCheck {
  page: { id: string; name: string } | null
  instagram: { id: string; username: string } | null
  instagram_from_page: { id: string; username: string } | null
  can_post_to_page: boolean | null
  notes: string[]
}

export interface MaintenanceStats {
  size_bytes: number | null
  jobs: number
  posts: number
  queue: number
  published: number
  logs: number
}

export interface AuthStatus {
  password_required: boolean
  authenticated: boolean
}
