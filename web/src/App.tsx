import { useAsk } from './api/hooks'
import { AnswerCard } from './components/AnswerCard'
import { AskForm } from './components/AskForm'
import { ErrorNotice } from './components/ErrorNotice'
import { LoadingCard } from './components/LoadingCard'
import { EXAMPLE_QUESTIONS } from './examples'

export default function App() {
  const askMutation = useAsk()

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-baseline gap-3 px-4 py-4">
          <h1 className="text-xl font-semibold tracking-tight">
            Ask<span className="text-teal-700">YourDB</span>
          </h1>
          <p className="text-sm text-slate-500">Ask the shop database a question, get the answer and the SQL behind it.</p>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-5 px-4 py-6">
        <AskForm onAsk={askMutation.mutate} isPending={askMutation.isPending} examples={EXAMPLE_QUESTIONS} />

        {askMutation.isPending && askMutation.variables && <LoadingCard question={askMutation.variables.question} />}
        {askMutation.isError && <ErrorNotice error={askMutation.error} />}
        {askMutation.isSuccess && <AnswerCard result={askMutation.data} />}
      </main>
    </div>
  )
}
