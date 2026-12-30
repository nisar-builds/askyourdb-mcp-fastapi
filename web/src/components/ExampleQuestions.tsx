export interface ExampleQuestionsProps {
  /** The questions to show, in order. */
  questions: string[];
  /** Called with the question text when one is clicked. */
  onPick: (question: string) => void;
  /** True while a question is being answered: the buttons can't be clicked. */
  disabled?: boolean;
}

export function ExampleQuestions({
  questions,
  onPick,
  disabled = false,
}: ExampleQuestionsProps) {
  if (questions.length === 0) {
    return null;
  }
  return (
    <div className="flex flex-wrap gap-2">
      {questions.map((question) => (
        <button
          className="rounded-full border border-slate-300 px-3 py-1 text-sm text-slate-700 hover:border-teal-600 hover:text-teal-800 disabled:opacity-50"
          key={question}
          type="button"
          disabled={disabled}
          onClick={() => onPick(question)}
        >
          {question}
        </button>
      ))}
    </div>
  );
}
