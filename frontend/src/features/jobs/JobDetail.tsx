import { ExternalLink, Sparkles, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useDeleteJob, useSetJobStatus, useUpdateJob } from '@/api/hooks'
import type { Job } from '@/api/types'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Field, Select } from '@/components/ui/Fields'
import { Banner } from '@/components/ui/Feedback'
import { ConfirmDialog, Modal } from '@/components/ui/Modal'
import { Tabs } from '@/components/ui/Tabs'
import { useAppConfig } from '@/context/AppConfigContext'
import { useToast } from '@/hooks/useToast'
import { useAppDispatch } from '@/store'
import { selectJob, setGenerator } from '@/store/uiSlice'
import { formToPayload, JobForm, jobToForm } from './JobForm'

export const JOB_STATUSES = ['new', 'reviewed', 'posted', 'expired', 'rejected', 'duplicate']

export function JobDetail({ job }: { job: Job }) {
  const [tab, setTab] = useState('details')
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [status, setStatus] = useState(job.status)
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const toast = useToast()
  const { dateTime } = useAppConfig()
  const update = useUpdateJob()
  const setJobStatus = useSetJobStatus()
  const remove = useDeleteJob()

  const close = () => dispatch(selectJob(null))

  return (
    <Modal open wide title={`${job.title} at ${job.company}`} onClose={close}>
      <div className="stack">
        <div className="row">
          <Badge value={job.status} />
          <Badge value={job.verification_status} />
          <span className="muted">Source: {job.source}</span>
          <span className="muted">Collected {dateTime(job.collected_at)}</span>
        </div>
        {job.duplicate_of_id ? <Banner kind="warning">Possible duplicate of job #{job.duplicate_of_id}.</Banner> : null}

        <Tabs label="Job" value={tab} onChange={setTab} items={[{ value: 'details', label: 'Details' }, { value: 'edit', label: 'Edit' }, { value: 'delete', label: 'Delete' }]} />

        {tab === 'details' && (
          <div className="stack">
            <dl className="grid grid-2" style={{ margin: 0 }}>
              {[
                ['Location', job.location], ['Work mode', job.work_mode], ['Experience', job.experience], ['Salary', job.salary],
                ['Skills', job.skills.join(', ')], ['Application email', job.application_email], ['Recruiter email', job.recruiter_email],
                ['Expires', job.expires_at ? dateTime(job.expires_at) : null],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="muted" style={{ fontSize: '0.85rem' }}>{label}</dt>
                  <dd style={{ margin: 0 }}>{value || <span className="muted">not given</span>}</dd>
                </div>
              ))}
            </dl>
            {job.description ? <div className="codebox" style={{ paddingRight: 14, maxHeight: 240 }}>{job.description}</div> : null}
            {job.missing.length > 0 && <p className="muted">The post will leave out: {job.missing.join(', ')}.</p>}
            <div className="row">
              <Button
                variant="primary"
                icon={Sparkles}
                onClick={() => {
                  dispatch(setGenerator({ jobId: job.id }))
                  close()
                  navigate('/ai-content')
                }}
              >
                Write a post
              </Button>
              {job.application_link ? (
                <a className="btn btn-secondary" href={job.application_link} target="_blank" rel="noreferrer noopener">
                  <ExternalLink size={18} aria-hidden /> Open the listing
                </a>
              ) : null}
            </div>
            <div className="row" style={{ alignItems: 'flex-end' }}>
              <Field label="Change status">
                <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                  {JOB_STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                </Select>
              </Field>
              <Button
                disabled={status === job.status}
                loading={setJobStatus.isPending}
                onClick={() => setJobStatus.mutate({ id: job.id, status }, { onSuccess: () => toast.success('Status saved') })}
              >
                Save status
              </Button>
            </div>
          </div>
        )}

        {tab === 'edit' && (
          <JobForm
            initial={jobToForm(job)}
            submitLabel="Save changes"
            busy={update.isPending}
            error={update.error}
            onSubmit={(values) => update.mutate({ id: job.id, changes: formToPayload(values) }, { onSuccess: () => toast.success('Job updated') })}
          />
        )}

        {tab === 'delete' && (
          <div className="stack">
            <p>
              Posted jobs, and jobs that other jobs point to as duplicates, cannot be deleted. Use status &quot;rejected&quot; or &quot;expired&quot; for
              those. Deleting cannot be undone.
            </p>
            <div className="row">
              <Button variant="danger" icon={Trash2} onClick={() => setConfirmDelete(true)}>Delete this job</Button>
            </div>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmDelete}
        danger
        title="Delete this job?"
        message={<p>{job.title} at {job.company} will be removed for good.</p>}
        confirmLabel="Delete"
        loading={remove.isPending}
        onCancel={() => setConfirmDelete(false)}
        onConfirm={() =>
          remove.mutate(job.id, {
            onSuccess: () => {
              toast.success('Job deleted')
              setConfirmDelete(false)
              close()
            },
            onError: () => setConfirmDelete(false),
          })
        }
      />
    </Modal>
  )
}
