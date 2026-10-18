import { useEffect, useRef } from "react"

interface ChatInputProps {
  value: string
  onChange: (value: string) => void
  onSend: () => void
  disabled: boolean
}

const MAX_HEIGHT_PX = 200

export function ChatInput({ value, onChange, onSend, disabled }: ChatInputProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  // Auto-grow the textarea with the content, up to a max height.
  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = "auto"
    el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT_PX)}px`
  }, [value])

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault()
      trySend()
    }
  }

  function trySend() {
    if (disabled || !value.trim()) return
    onSend()
  }

  return (
    <div className="mx-auto w-full max-w-3xl px-4 pb-4">
      <div className="flex items-end gap-2 rounded-3xl border border-app-border bg-app-bg-elevated px-4 py-2 shadow-sm">
        <textarea
          ref={textareaRef}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          rows={1}
          placeholder="Ask about an experiment's results..."
          className="max-h-[200px] flex-1 resize-none bg-transparent py-1.5 text-sm text-app-text outline-none placeholder:text-app-text-muted"
        />
        <button
          type="button"
          onClick={trySend}
          disabled={disabled || !value.trim()}
          aria-label="Send message"
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-app-brand text-app-brand-contrast disabled:cursor-not-allowed disabled:opacity-40"
        >
          <svg viewBox="0 0 24 24" fill="currentColor" className="h-4 w-4">
            <path d="M3.4 20.6 21 12 3.4 3.4 3 10l13 2-13 2z" />
          </svg>
        </button>
      </div>
    </div>
  )
}
