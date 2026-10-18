interface InlineRetryProps {
  message: string
  onRetry: () => void
}

/** Centered "something failed" block with a Retry button - used for the
 * thread-list load failure and the messages load failure. */
export function InlineRetry({ message, onRetry }: InlineRetryProps) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 px-4 text-center">
      <p className="text-sm text-app-text-muted">{message}</p>
      <button
        type="button"
        onClick={onRetry}
        className="rounded-lg border border-app-border px-3 py-1.5 text-sm font-medium text-app-text hover:bg-app-bg-hover"
      >
        Retry
      </button>
    </div>
  )
}
