import { Download, FileUp } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useCreateJob, useImportCsv } from '@/api/hooks'
import type { CreatedJob } from '@/api/types'
import { PageHeader } from '@/components/layout/PageHeader'
import { Banner, FormError } from '@/components/ui/Feedback'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { Tabs } from '@/components/ui/Tabs'
import { formToPayload, JobForm } from '@/features/jobs/JobForm'
import { useToast } from '@/hooks/useToast'
import { setGenerator } from '@/store/uiSlice'
import { useAppDispatch } from '@/store'

const SAMPLE_CSV = `company,title,location,work_mode,experience,skills,application_link,recruiter_email,expiration_date
Acme Tech,React Developer,Pune,hybrid,2-4 years,React; TypeScript; REST APIs,https://example.com/careers/react,,31/12/2026
Beta Corp,Python Developer,Bengaluru,remote,3+ years,Python; FastAPI; SQL,https://example.com/careers/python,hr@beta.example,
`

function CsvImport() {
  const importCsv = useImportCsv()
  const toast = useToast()
  const input = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)

  const run = () => {
    if (!file) return
    importCsv.mutate(file, {
      onSuccess: (r) => {
        toast.success(`${r.created} job(s) imported`)
        setFile(null)
        if (input.current) input.current.value = ''
      },
    })
  }

  const result = importCsv.data
  return (
    <div className="stack">
      <p className="muted">
        Needs at least <span className="mono">company</span> and <span className="mono">title</span> columns. Other columns: location, work_mode,
        experience, salary, skills, description, application_link, application_email, recruiter_email, company_website, expiration_date.
        Rows that repeat a saved job are skipped. Limit: 500 rows, 1 MB.
      </p>
      <div className="row">
        <a className="btn btn-secondary" href={`data:text/csv;charset=utf-8,${encodeURIComponent(SAMPLE_CSV)}`} download="sample_jobs.csv">
          <Download size={18} aria-hidden /> Download a sample file
        </a>
      </div>
      <div className="row">
        <input ref={input} type="file" accept=".csv,text/csv" aria-label="CSV file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <Button variant="primary" icon={FileUp} loading={importCsv.isPending} disabled={!file} onClick={run}>Import</Button>
      </div>
      <FormError error={importCsv.error} />
      {result ? (
        <div className="stack-sm">
          <Banner kind="success">{result.created} job(s) imported.</Banner>
          {result.skipped.length > 0 && (
            <Banner kind="info">
              <strong>{result.skipped.length} row(s) skipped:</strong>
              <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>{result.skipped.map((s) => <li key={s.row}>Row {s.row}: {s.reason}</li>)}</ul>
            </Banner>
          )}
          {result.errors.length > 0 && (
            <Banner kind="error">
              <strong>{result.errors.length} row(s) have problems and were not imported:</strong>
              <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>{result.errors.map((e) => <li key={e.row}>Row {e.row}: {e.problems.join('; ')}</li>)}</ul>
            </Banner>
          )}
        </div>
      ) : null}
    </div>
  )
}

export function AddJobPage() {
  const [tab, setTab] = useState('one')
  const create = useCreateJob()
  const toast = useToast()
  const dispatch = useAppDispatch()
  const [saved, setSaved] = useState<CreatedJob | null>(null)
  const [formKey, setFormKey] = useState(0)

  return (
    <>
      <PageHeader title="Add Job" description="Type a job in by hand, or import many from a CSV file. Only company and title are required." />
      <Tabs label="Add jobs" value={tab} onChange={setTab} items={[{ value: 'one', label: 'One job' }, { value: 'csv', label: 'Import CSV' }]} />
      {tab === 'csv' ? (
        <Card><CsvImport /></Card>
      ) : (
        <div className="stack">
          {saved ? (
            <div className="stack-sm">
              <Banner kind="success">
                Saved as job #{saved.job.id}.{' '}
                <Link to="/ai-content" onClick={() => dispatch(setGenerator({ jobId: saved.job.id }))}>Write a post for it</Link>
              </Banner>
              {saved.possible_duplicates.length > 0 && (
                <Banner kind="warning" to="/jobs?tab=duplicates" linkLabel="Review">
                  A similar job already exists (job {saved.possible_duplicates.join(', ')}). Both are kept.
                </Banner>
              )}
              {saved.job.missing.length > 0 && (
                <Banner kind="info">Not given, so the post will leave these out: {saved.job.missing.join(', ')}.</Banner>
              )}
            </div>
          ) : null}
          <Card>
            <CardHeader title="Job details" />
            <JobForm
              key={formKey}
              submitLabel="Save job"
              busy={create.isPending}
              error={create.error}
              onSubmit={(values) =>
                create.mutate(formToPayload(values), {
                  onSuccess: (result) => {
                    setSaved(result)
                    setFormKey((k) => k + 1) // a fresh empty form for the next job
                    toast.success('Job saved')
                  },
                })
              }
            />
          </Card>
        </div>
      )}
    </>
  )
}
