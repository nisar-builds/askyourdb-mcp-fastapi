import { useState } from 'react'
import { useAsk, useHistoryEntry } from './api/hooks'
import type { AskRequest } from './api/types'
import { AnswerCard } from './components/AnswerCard'
import { AskForm } from './components/AskForm'
import { ErrorNotice } from './components/ErrorNotice'
import { HistorySidebar } from './components/HistorySidebar'
import { LoadingCard } from './components/LoadingCard'
import { EXAMPLE_QUESTIONS } from './examples'

function Result({ askMutation, selectedId }: { askMutation: ReturnType<typeof useAsk>; selectedId: number | null }) {
  const entry = useHistoryEntry(selectedId)

  if (askMutation.isPending) {
    return <LoadingCard question={askMutation.variables?.question} />
  }
  if (askMutation.isError) {
    return <ErrorNotice error={askMutation.error} />
  }
  if (selectedId !== null) {
    if (entry.isPending) return <LoadingCard message="Loading the saved answer…" />
    if (entry.isError) return <ErrorNotice error={entry.error} />
    return <AnswerCard result={entry.data} />
  }
  // Shown when an answer couldn't be saved to the history (id is null).
  if (askMutation.isSuccess) {
    return <AnswerCard result={askMutation.data} />
  }
  return null
}

export default function App() {
  const askMutation = useAsk()
  const [selectedId, setSelectedId] = useState<number | null>(null)

  function handleAsk(request: AskRequest) {
    setSelectedId(null)
    askMutation.mutate(request, {
      onSuccess: (result) => setSelectedId(result.id),
    })
  }

  function handleSelect(id: number) {
    askMutation.reset()
    setSelectedId(id)
  }

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-baseline gap-3 px-4 py-4">
          <h1 className="text-xl font-semibold tracking-tight">
            Ask<span className="text-teal-700">YourDB</span>
          </h1>
          <p className="text-sm text-slate-500">Ask the shop database a question, get the answer and the SQL behind it.</p>
        </div>
      </header>

      <div className="mx-auto grid max-w-7xl gap-5 px-4 py-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <main className="space-y-5 lg:order-2">
          <AskForm onAsk={handleAsk} isPending={askMutation.isPending} examples={EXAMPLE_QUESTIONS} />
          <Result askMutation={askMutation} selectedId={selectedId} />
        </main>
        <aside className="lg:order-1">
          <HistorySidebar selectedId={selectedId} onSelect={handleSelect} />
        </aside>
      </div>
    </div>
  )
}
