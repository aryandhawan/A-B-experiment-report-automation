import type { ThreadSummary } from "../types"
import { ThreadRow } from "./ThreadRow"
import { InlineRetry } from "./InlineRetry"
import { brand } from "../brand"

interface SidebarProps {
  isOpen: boolean
  onClose: () => void
  threads: ThreadSummary[]
  isLoadingThreads: boolean
  loadError: string | null
  onRetryLoad: () => void
  activeThreadId: string | null
  onNewChat: () => void
  onSelectThread: (threadId: string) => void
  onRenameThread: (threadId: string, name: string) => void
  onDeleteRequest: (threadId: string) => void
  userEmail?: string | null
  onSignOut?: () => void
}

export function Sidebar({
  isOpen,
  onClose,
  threads,
  isLoadingThreads,
  loadError,
  onRetryLoad,
  activeThreadId,
  onNewChat,
  onSelectThread,
  onRenameThread,
  onDeleteRequest,
  userEmail,
  onSignOut,
}: SidebarProps) {
  return (
    <>
      {/* Backdrop: mobile only, closes the drawer on tap outside */}
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          onClick={onClose}
          role="presentation"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 w-72 overflow-hidden border-r border-app-border bg-app-bg-elevated transition-transform duration-200 ease-out md:static md:z-auto md:transition-[width] md:duration-200 ${
          isOpen ? "translate-x-0 md:w-72" : "-translate-x-full md:w-0 md:translate-x-0 md:border-r-0"
        }`}
      >
        {/* Fixed-width inner wrapper so content doesn't reflow while the
            parent's width animates down to 0 on desktop collapse. */}
        <div className="flex h-full w-72 flex-col">
          <div className="flex items-center gap-2 px-4 py-4">
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-app-brand text-xs font-semibold text-app-brand-contrast">
              {brand.logoText}
            </span>
            <span className="truncate text-sm font-semibold text-app-text">{brand.name}</span>
          </div>

          <div className="px-3">
            <button
              type="button"
              onClick={onNewChat}
              className="flex w-full items-center gap-2 rounded-lg border border-app-border px-3 py-2 text-sm font-medium text-app-text hover:bg-app-bg-hover"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} className="h-4 w-4">
                <path strokeLinecap="round" d="M12 5v14M5 12h14" />
              </svg>
              New chat
            </button>
          </div>

          <nav className="mt-3 flex-1 space-y-0.5 overflow-y-auto px-3 pb-3">
            {isLoadingThreads ? (
              <div className="space-y-2 px-2 py-1">
                {[...Array(5)].map((_, i) => (
                  <div key={i} className="h-7 animate-pulse rounded-lg bg-app-bg-hover" />
                ))}
              </div>
            ) : loadError ? (
              <InlineRetry message={loadError} onRetry={onRetryLoad} />
            ) : threads.length === 0 ? (
              <p className="px-2 py-4 text-center text-sm text-app-text-muted">No conversations yet</p>
            ) : (
              threads.map((thread) => (
                <ThreadRow
                  key={thread.thread_id}
                  thread={thread}
                  isActive={thread.thread_id === activeThreadId}
                  onSelect={() => onSelectThread(thread.thread_id)}
                  onRename={(name) => onRenameThread(thread.thread_id, name)}
                  onDeleteRequest={() => onDeleteRequest(thread.thread_id)}
                />
              ))
            )}
          </nav>

          {userEmail && onSignOut && (
            <div className="flex items-center justify-between gap-2 border-t border-app-border px-4 py-3">
              <span className="truncate text-xs text-app-text-muted" title={userEmail}>
                {userEmail}
              </span>
              <button
                type="button"
                onClick={onSignOut}
                className="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-app-text-muted hover:bg-app-bg-hover hover:text-app-text"
              >
                Sign out
              </button>
            </div>
          )}
        </div>
      </aside>
    </>
  )
}
