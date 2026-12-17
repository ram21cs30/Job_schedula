import { Save } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { ApiError } from '@/api/client'
import type { Job, JobInput } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Field, Input, Select, Textarea } from '@/components/ui/Fields'
import { FormError } from '@/components/ui/Feedback'

export type JobFormValues = Required<Omit<JobInput, 'expiration_date'>> & { expiration_date: string }

export const emptyJobForm: JobFormValues = {
  company: '', title: '', location: '', work_mode: '', experience: '', salary: '', skills: '', description: '',
  application_link: '', company_website: '', application_email: '', recruiter_email: '', expiration_date: '',
}

export function jobToForm(job: Job): JobFormValues {
  return {
    company: job.company, title: job.title, location: job.location ?? '', work_mode: job.work_mode ?? '',
    experience: job.experience ?? '', salary: job.salary ?? '', skills: job.skills.join(', '),
    description: job.description ?? '', application_link: job.application_link ?? '',
    company_website: job.company_website ?? '', application_email: job.application_email ?? '',
    recruiter_email: job.recruiter_email ?? '',
    expiration_date: job.expires_at ? job.expires_at.slice(0, 10) : '',
  }
}

interface Props {
  initial?: JobFormValues
  submitLabel: string
  busy?: boolean
  error?: unknown
  onSubmit: (values: JobFormValues) => void
}

export function JobForm({ initial = emptyJobForm, submitLabel, busy, error, onSubmit }: Props) {
  const [values, setValues] = useState<JobFormValues>(initial)
  const [touched, setTouched] = useState(false)
  const set = <K extends keyof JobFormValues>(key: K) => (event: { target: { value: string } }) =>
    setValues((v) => ({ ...v, [key]: event.target.value }))

  const fieldErrors = error instanceof ApiError ? error.fieldErrors : {}
  const missingCompany = touched && !values.company.trim()
  const missingTitle = touched && !values.title.trim()

  const submit = (event: FormEvent) => {
    event.preventDefault()
    setTouched(true)
    if (!values.company.trim() || !values.title.trim()) return
    onSubmit(values)
  }

  const hasFieldErrors = Object.keys(fieldErrors).length > 0

  return (
    <form className="stack" onSubmit={submit} noValidate>
      <div className="grid grid-2">
        <Field label="Company name" required error={missingCompany ? 'Company name is required.' : fieldErrors.company}>
          <Input value={values.company} onChange={set('company')} autoComplete="organization" />
        </Field>
        <Field label="Job title" required error={missingTitle ? 'Job title is required.' : fieldErrors.title}>
          <Input value={values.title} onChange={set('title')} />
        </Field>
        <Field label="Location" error={fieldErrors.location}>
          <Input value={values.location} onChange={set('location')} placeholder="Pune, India" />
        </Field>
        <Field label="Work mode" error={fieldErrors.work_mode}>
          <Select value={values.work_mode} onChange={set('work_mode')}>
            <option value="">Not specified</option>
            <option value="onsite">Onsite</option>
            <option value="hybrid">Hybrid</option>
            <option value="remote">Remote</option>
          </Select>
        </Field>
        <Field label="Experience" error={fieldErrors.experience}>
          <Input value={values.experience} onChange={set('experience')} placeholder="2 to 4 years" />
        </Field>
        <Field label="Salary" hint="Only if the job states it. The AI never invents pay." error={fieldErrors.salary}>
          <Input value={values.salary} onChange={set('salary')} />
        </Field>
      </div>
      <Field label="Skills" hint="Separate with commas." error={fieldErrors.skills}>
        <Input value={values.skills} onChange={set('skills')} placeholder="React, TypeScript, REST APIs" />
      </Field>
      <Field label="Description" error={fieldErrors.description}>
        <Textarea rows={6} value={values.description} onChange={set('description')} />
      </Field>
      <div className="grid grid-2">
        <Field label="Application link" error={fieldErrors.application_link}>
          <Input type="url" value={values.application_link} onChange={set('application_link')} placeholder="https://..." />
        </Field>
        <Field label="Company website" error={fieldErrors.company_website}>
          <Input type="url" value={values.company_website} onChange={set('company_website')} placeholder="https://..." />
        </Field>
        <Field label="Application email" error={fieldErrors.application_email}>
          <Input type="email" value={values.application_email} onChange={set('application_email')} />
        </Field>
        <Field label="Recruiter email" error={fieldErrors.recruiter_email}>
          <Input type="email" value={values.recruiter_email} onChange={set('recruiter_email')} />
        </Field>
        <Field label="Expiration date" hint="Leave empty if unknown. Expired jobs are closed automatically." error={fieldErrors.expiration_date}>
          <Input type="date" value={values.expiration_date} onChange={set('expiration_date')} />
        </Field>
      </div>
      {error && !hasFieldErrors ? <FormError error={error} /> : null}
      <div className="row">
        <Button type="submit" variant="primary" icon={Save} loading={busy}>{submitLabel}</Button>
      </div>
    </form>
  )
}

/** Form values -> what the API expects. Empty text becomes "not given". */
export function formToPayload(values: JobFormValues): JobInput {
  return { ...values, expiration_date: values.expiration_date || null }
}
