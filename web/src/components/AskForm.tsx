import { useState, type FormEvent, type KeyboardEvent } from 'react'
import type { AskRequest, Provider } from '../api/types'
import { ExampleQuestions } from './ExampleQuestions'

const MAX_LENGTH = 2000

const PROVIDERS: { value: Provider; label: string }[] = [
  { value: 'anthropic', label: 'Claude' },
  { value: 'openai', label: 'OpenAI' },
]

export interface AskFormProps {
  onAsk: (request: AskRequest) => void
  isPending: boolean
  examples: string[]
}

export function AskForm({ onAsk, isPending, examples }: AskFormProps) {
  const [question, setQuestion] = useState('')
  const [provider, setProvider] = useState<Provider>('anthropic')
  const [hard, setHard] = useState(false)

  const trimmed = question.trim()
  const canSubmit = trimmed.length > 0 && !isPending

  function send(text: string) {
    onAsk({ question: text, provider, mode: hard ? 'hard' : 'normal' })
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (canSubmit) send(trimmed)
  }

  // Enter asks, Shift+Enter adds a new line.
  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      event.currentTarget.form?.requestSubmit()
    }
  }

  function handlePick(example: string) {
    setQuestion(example)
    send(example)
  }

  return (
    <form onSubmit={handleSubmit} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <label htmlFor="question" className="sr-only">
        Your question
      </label>
      <textarea
        id="question"
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        onKeyDown={handleKeyDown}
        maxLength={MAX_LENGTH}
        rows={3}
        placeholder="Ask about orders, customers, products… in English or Roman Urdu"
        className="w-full resize-y rounded-lg border border-slate-300 px-3 py-2 text-base text-slate-900 placeholder:text-slate-400 focus:border-teal-600 focus:ring-2 focus:ring-teal-600/20 focus:outline-none"
      />

      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3">
        <fieldset className="flex items-center gap-2">
          <legend className="sr-only">Provider</legend>
          <span className="text-sm text-slate-600" aria-hidden="true">
            Provider
          </span>
          <div className="inline-flex rounded-lg border border-slate-300 p-0.5">
            {PROVIDERS.map((option) => (
              <label
                key={option.value}
                className="cursor-pointer rounded-md px-3 py-1 text-sm text-slate-700 has-checked:bg-teal-700 has-checked:text-white has-focus-visible:ring-2 has-focus-visible:ring-teal-600/40"
              >
                <input
                  type="radio"
                  name="provider"
                  value={option.value}
                  checked={provider === option.value}
                  onChange={() => setProvider(option.value)}
                  className="sr-only"
                />
                {option.label}
              </label>
            ))}
          </div>
        </fieldset>

        <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={hard}
            onChange={(e) => setHard(e.target.checked)}
            className="size-4 accent-teal-700"
          />
          Hard question
          <span className="text-slate-500">(stronger model, slower and pricier)</span>
        </label>

        <button
          type="submit"
          disabled={!canSubmit}
          className="ml-auto rounded-lg bg-teal-700 px-4 py-2 text-sm font-medium text-white hover:bg-teal-800 focus-visible:ring-2 focus-visible:ring-teal-600/40 focus-visible:outline-none disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          {isPending ? 'Asking…' : 'Ask'}
        </button>
      </div>

      <div className="mt-4 border-t border-slate-100 pt-3">
        <p className="mb-2 text-xs font-medium tracking-wide text-slate-500 uppercase">Try one</p>
        <ExampleQuestions questions={examples} onPick={handlePick} disabled={isPending} />
      </div>
    </form>
  )
}
