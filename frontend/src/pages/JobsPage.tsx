import { ExternalLink, SearchX, X } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { useDuplicates, useJobs, useJobSources } from '@/api/hooks'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Field, Input, Select } from '@/components/ui/Fields'
import { EmptyState, ErrorState, LoadingBlock } from '@/components/ui/Feedback'
import { Tabs } from '@/components/ui/Tabs'
import { useAppConfig } from '@/context/AppConfigContext'
import { Discovery } from '@/features/jobs/Discovery'
import { Duplicates } from '@/features/jobs/Duplicates'
import { JOB_STATUSES, JobDetail } from '@/features/jobs/JobDetail'
import { useAppDispatch, useAppSelector } from '@/store'
import { resetJobFilters, selectJob, setJobFilter } from '@/store/uiSlice'

export function JobsPage() {
  const dispatch = useAppDispatch()
  const filters = useAppSelector((s) => s.ui.jobFilters)
  const selectedId = useAppSelector((s) => s.ui.selectedJobId)
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'jobs'
  const { date } = useAppConfig()

  const jobs = useJobs(filters)
  const sources = useJobSources()
  const duplicates = useDuplicates()
  const selected = jobs.data?.find((j) => j.id === selectedId) ?? null
  const anyFilter = Object.values(filters).some(Boolean)

  return (
    <>
      <PageHeader title="Job Finder" description="Collected and added jobs. Filter, open, edit and write posts." />
      <Tabs
        label="Job sections"
        value={tab}
        onChange={(value) => setParams(value === 'jobs' ? {} : { tab: value })}
        items={[
          { value: 'jobs', label: 'All jobs', count: undefined },
          { value: 'duplicates', label: 'Possible duplicates', count: duplicates.data?.length },
          { value: 'discovery', label: 'Find new jobs' },
        ]}
      />

      {tab === 'duplicates' && <Duplicates />}
      {tab === 'discovery' && <Discovery />}

      {tab === 'jobs' && (
        <div className="stack">
          <div className="grid grid-5" role="search" aria-label="Filter jobs">
            <Field label="Company"><Input value={filters.company} onChange={(e) => dispatch(setJobFilter({ company: e.target.value }))} /></Field>
            <Field label="Job title"><Input value={filters.title} onChange={(e) => dispatch(setJobFilter({ title: e.target.value }))} /></Field>
            <Field label="Location"><Input value={filters.location} onChange={(e) => dispatch(setJobFilter({ location: e.target.value }))} /></Field>
            <Field label="Source">
              <Select value={filters.source} onChange={(e) => dispatch(setJobFilter({ source: e.target.value }))}>
                <option value="">All</option>
                {sources.data?.map((s) => <option key={s} value={s}>{s}</option>)}
              </Select>
            </Field>
            <Field label="Status">
              <Select value={filters.status} onChange={(e) => dispatch(setJobFilter({ status: e.target.value }))}>
                <option value="">All</option>
                {JOB_STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
              </Select>
            </Field>
          </div>
          {anyFilter && <div><Button size="sm" icon={X} onClick={() => dispatch(resetJobFilters())}>Clear filters</Button></div>}

          {jobs.isPending ? <LoadingBlock rows={6} /> : jobs.error ? <ErrorState error={jobs.error} onRetry={() => jobs.refetch()} /> : jobs.data.length === 0 ? (
            <EmptyState icon={SearchX} title="No jobs match">{anyFilter ? 'Try clearing the filters.' : 'Add a job on the Add Job page, or run discovery from the "Find new jobs" tab.'}</EmptyState>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr><th>Company</th><th>Job title</th><th>Location</th><th>Experience</th><th>Source</th><th>Collected</th><th>Status</th><th><span className="sr-only">Link</span></th></tr>
                </thead>
                <tbody>
                  {jobs.data.map((job) => (
                    <tr
                      key={job.id}
                      className={`clickable${job.id === selectedId ? ' selected' : ''}`}
                      tabIndex={0}
                      onClick={() => dispatch(selectJob(job.id))}
                      onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), dispatch(selectJob(job.id)))}
                      aria-label={`Open ${job.title} at ${job.company}`}
                    >
                      <td>{job.company}</td>
                      <td className="cell-title">{job.title}</td>
                      <td>{job.location ?? ''}</td>
                      <td>{job.experience ?? ''}</td>
                      <td>{job.source}</td>
                      <td className="nowrap">{date(job.collected_at)}</td>
                      <td><Badge value={job.status} /></td>
                      <td>
                        {job.application_link ? (
                          <a href={job.application_link} target="_blank" rel="noreferrer noopener" aria-label={`Open the listing for ${job.title}`} onClick={(e) => e.stopPropagation()}>
                            <ExternalLink size={18} aria-hidden />
                          </a>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {selected ? <JobDetail key={selected.id} job={selected} /> : null}
    </>
  )
}
