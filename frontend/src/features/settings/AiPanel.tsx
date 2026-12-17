import { Check, KeyRound, Save, Zap } from 'lucide-react'
import { useState } from 'react'
import { useAiModels, useAiProviders, useRemoveAiKey, useSaveAiKey, useSaveSetting, useSetting, useTestAi } from '@/api/hooks'
import type { AISettings } from '@/api/types'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader } from '@/components/ui/Card'
import { Banner, ErrorState, FormError, LoadingBlock } from '@/components/ui/Feedback'
import { Field, Input, Select } from '@/components/ui/Fields'
import { useToast } from '@/hooks/useToast'

export function AiPanel() {
  const { data, isPending, error, refetch } = useSetting('ai')
  const providers = useAiProviders()
  const models = useAiModels()
  const save = useSaveSetting('ai')
  const test = useTestAi()
  const saveKey = useSaveAiKey()
  const removeKey = useRemoveAiKey()
  const toast = useToast()
  const [edited, setEdited] = useState<AISettings | null>(null)
  const [apiKey, setApiKey] = useState('')

  if (isPending || providers.isPending) return <LoadingBlock rows={4} />
  if (error) return <ErrorState error={error} onRetry={() => refetch()} />

  const form = edited ?? data
  const list = providers.data?.providers ?? []
  const current = list.find((p) => p.id === form.provider)
  const installed = models.data?.installed ?? []
  const ollamaOptions = [...new Set([...installed, form.model])].sort()

  function pickProvider(id: string) {
    const info = list.find((p) => p.id === id)
    setApiKey('')
    setEdited({ provider: id, model: info?.default_model ?? form.model, timeout_seconds: form.timeout_seconds })
  }

  return (
    <Card>
      <CardHeader title="AI model">Picks what writes your posts. Ollama runs free on this computer; the others are cloud APIs with a free tier.</CardHeader>

      <div className="grid grid-2">
        {list.map((p) => (
          <button
            key={p.id}
            type="button"
            className={`choice-card${form.provider === p.id ? ' choice-card-active' : ''}`}
            onClick={() => pickProvider(p.id)}
          >
            <strong>{p.label}</strong>
            <span className="muted">{p.hint}</span>
            {p.needs_api_key && (p.has_api_key ? <span className="row" style={{ gap: 4 }}><Check size={14} /> Key saved</span> : <span className="muted">No key yet</span>)}
          </button>
        ))}
      </div>

      {current?.needs_api_key && (
        <div className="stack" style={{ marginTop: 12 }}>
          <Field label={`${current.label} API key`}>
            <div className="row">
              <Input type="password" placeholder={current.has_api_key ? 'Saved (paste a new one to replace it)' : 'Paste your API key'} value={apiKey} onChange={(e) => setApiKey(e.target.value)} />
              <Button
                icon={KeyRound}
                loading={saveKey.isPending}
                disabled={!apiKey}
                onClick={() => saveKey.mutate({ provider: current.id, api_key: apiKey }, { onSuccess: () => { setApiKey(''); toast.success('API key saved') } })}
              >
                Save key
              </Button>
              {current.has_api_key && (
                <Button
                  loading={removeKey.isPending}
                  onClick={() => removeKey.mutate(current.id, { onSuccess: () => toast.info('Key removed') })}
                >
                  Remove
                </Button>
              )}
            </div>
          </Field>
          <span className="hint">Get one at <a href={current.docs_url} target="_blank" rel="noreferrer">{current.docs_url}</a></span>
          <FormError error={saveKey.error} />
        </div>
      )}

      {form.provider === 'ollama' && !models.isPending && installed.length === 0 && (
        <Banner kind="warning">Ollama is not answering. Start it, then refresh this page.</Banner>
      )}

      <form className="stack" style={{ marginTop: 12 }} onSubmit={(e) => { e.preventDefault(); save.mutate(form, { onSuccess: () => { setEdited(null); toast.success('Saved') } }) }}>
        <div className="grid grid-2">
          <Field label="Model">
            {form.provider === 'ollama' ? (
              <Select value={form.model} onChange={(e) => setEdited({ ...form, model: e.target.value })}>
                {ollamaOptions.map((m) => <option key={m} value={m}>{m}</option>)}
              </Select>
            ) : (
              <Input value={form.model} onChange={(e) => setEdited({ ...form, model: e.target.value })} />
            )}
          </Field>
          <Field label="Give up after (seconds)">
            <Input type="number" min={10} max={1800} value={form.timeout_seconds} onChange={(e) => setEdited({ ...form, timeout_seconds: Number(e.target.value) })} />
          </Field>
        </div>
        <FormError error={save.error} />
        <div className="row">
          <Button type="submit" variant="primary" icon={Save} loading={save.isPending}>Save</Button>
          <Button icon={Zap} loading={test.isPending} disabled={!!edited} title={edited ? 'Save first' : undefined} onClick={() => test.mutate()}>Test the model</Button>
          {test.isPending && <span className="muted">Asking the model...</span>}
        </div>
        <FormError error={test.error} />
        {test.data && <Banner kind="success"><strong>Answered in {test.data.seconds} seconds:</strong> {test.data.text}</Banner>}
      </form>
    </Card>
  )
}
