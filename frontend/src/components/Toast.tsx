import { useEffect } from "react"

interface ToastProps {
  message: string
  onDismiss: () => void
}

const AUTO_DISMISS_MS = 4000

export function Toast({ message, onDismiss }: ToastProps) {
  useEffect(() => {
    const timer = setTimeout(onDismiss, AUTO_DISMISS_MS)
    return () => clearTimeout(timer)
  }, [onDismiss])

  return (
    <div className="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-lg border border-app-border bg-app-bg-elevated px-4 py-2 text-sm text-app-text shadow-lg">
      {message}
    </div>
  )
}
