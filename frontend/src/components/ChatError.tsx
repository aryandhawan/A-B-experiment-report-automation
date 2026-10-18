interface ChatErrorProps {
  message: string
  onRetry: () => void
}

export function ChatError({ message, onRetry }: ChatErrorProps) {
  return (
    <div className="flex justify-end">
      <div className="flex max-w-[85%] items-center gap-3 rounded-xl border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300 sm:max-w-[70%]">
        <span>{message}</span>
        <button
          type="button"
          onClick={onRetry}
          className="shrink-0 rounded-md border border-red-300 px-2 py-1 text-xs font-medium hover:bg-red-100 dark:border-red-800 dark:hover:bg-red-900"
        >
          Retry
        </button>
      </div>
    </div>
  )
}
