import { useMemo } from "react"
import { brand } from "../brand"

const SUGGESTIONS = [
  "Summarize my latest experiment",
  "Which variant is winning?",
  "Export the report",
  "What's the chance to beat control on conversion?",
]

const GREETINGS = [
  `Hi ${brand.userName}! How can I help with your experiments?`,
  `Hey ${brand.userName}, what would you like to discuss today?`,
  `Welcome back, ${brand.userName}. Which experiment should we look at?`,
  `What's on your mind, ${brand.userName}?`,
  `Good to see you, ${brand.userName} - what are we digging into?`,
  `${brand.userName}, ready when you are. What should we look at?`,
]

interface EmptyStateProps {
  // Any value that's stable for a given conversation and changes when a new
  // one starts (e.g. the thread id, or "new" before one exists) - used to
  // pick a new greeting per conversation without rerolling on every render.
  seed: string
  onSuggestionClick: (text: string) => void
}

export function EmptyState({ seed, onSuggestionClick }: EmptyStateProps) {
  const greeting = useMemo(() => {
    const index = Math.floor(Math.random() * GREETINGS.length)
    return GREETINGS[index]
  }, [seed])

  return (
    <div className="flex h-full flex-col items-center justify-center px-4 text-center">
      <h1 className="text-2xl font-semibold text-app-text sm:text-3xl">{greeting}</h1>
      <p className="mt-2 text-sm text-app-text-muted">
        Ask {brand.name} about a report's results, or ask it to export one.
      </p>

      <div className="mt-6 grid w-full max-w-xl grid-cols-1 gap-2 sm:grid-cols-2">
        {SUGGESTIONS.map((text) => (
          <button
            key={text}
            type="button"
            onClick={() => onSuggestionClick(text)}
            className="rounded-xl border border-app-border px-4 py-3 text-left text-sm text-app-text hover:bg-app-bg-hover"
          >
            {text}
          </button>
        ))}
      </div>
    </div>
  )
}
