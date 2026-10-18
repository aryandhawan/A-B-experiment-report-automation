import { useCallback, useEffect, useLayoutEffect, useState } from "react"
import { Sidebar } from "./components/Sidebar"
import { EmptyState } from "./components/EmptyState"
import { MessageList } from "./components/MessageList"
import { MessageSkeleton } from "./components/MessageSkeleton"
import { InlineRetry } from "./components/InlineRetry"
import { ChatInput } from "./components/ChatInput"
import { ConfirmDialog } from "./components/ConfirmDialog"
import { ThemeToggle } from "./components/ThemeToggle"
import { Toast } from "./components/Toast"
import { SignInScreen } from "./components/SignInScreen"
import { useThreads } from "./hooks/useThreads"
import { useChat } from "./hooks/useChat"
import { useTheme } from "./hooks/useTheme"
import { useAuth } from "./hooks/useAuth"
import { readThreadIdFromHash, writeThreadIdToHash } from "./hooks/useHashThreadId"
import { getErrorMessage } from "./api"

function HamburgerIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} className="h-5 w-5">
      <path strokeLinecap="round" d="M4 6h16M4 12h16M4 18h16" />
    </svg>
  )
}

export default function App() {
  const { theme, toggleTheme } = useTheme()
  const auth = useAuth()

  // Lifted above the signed-in/signed-out split below so a 401 bounce back
  // to the sign-in screen (which unmounts ChatApp) never loses whatever the
  // user had typed but not sent yet.
  const [inputValue, setInputValue] = useState("")

  // Avoids a one-frame flash of the sign-in screen while we check
  // sessionStorage for an existing token on first load.
  if (auth.status === "loading") return null

  if (auth.status === "signed-out" || auth.status === "forbidden") {
    return (
      <SignInScreen
        status={auth.status}
        clientId={auth.clientId}
        theme={theme}
        onCredential={auth.handleCredential}
        onSwitchAccount={auth.signOut}
      />
    )
  }

  return (
    <ChatApp
      theme={theme}
      toggleTheme={toggleTheme}
      inputValue={inputValue}
      setInputValue={setInputValue}
      userEmail={auth.status === "signed-in" ? auth.email : null}
      onSignOut={auth.status === "signed-in" ? auth.signOut : undefined}
    />
  )
}

interface ChatAppProps {
  theme: "light" | "dark"
  toggleTheme: () => void
  inputValue: string
  setInputValue: (value: string) => void
  userEmail: string | null
  onSignOut?: () => void
}

function ChatApp({ theme, toggleTheme, inputValue, setInputValue, userEmail, onSignOut }: ChatAppProps) {
  const {
    threads,
    isLoading: isLoadingThreads,
    loadError: threadsLoadError,
    renameError,
    clearRenameError,
    refresh,
    createThread,
    renameThread,
    deleteThread,
    removeLocal,
  } = useThreads()

  const [isSidebarOpen, setIsSidebarOpen] = useState(true)
  const [activeThreadId, setActiveThreadId] = useState<string | null>(() => readThreadIdFromHash())
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null)
  // Surfaces failures that happen before any thread exists to attach a
  // per-thread error to (starting a new conversation, deleting one).
  const [appError, setAppError] = useState<string | null>(null)

  // A thread that 404s (deleted elsewhere, or a stale link) drops out of the
  // sidebar and the app falls back to the empty state.
  const handleThreadGone = useCallback(
    (threadId: string) => {
      removeLocal(threadId)
      setActiveThreadId((current) => (current === threadId ? null : current))
    },
    [removeLocal],
  )

  const { getState, loadMessages, sendMessage, retry } = useChat(refresh, handleThreadGone)
  const chatState = getState(activeThreadId)

  const activeThread = threads.find((t) => t.thread_id === activeThreadId) ?? null

  // Keep the URL hash and the selected thread in sync both ways: picking a
  // thread updates the hash, and a page refresh re-selects whatever the hash
  // says (handled by the useState initializer above).
  useEffect(() => {
    writeThreadIdToHash(activeThreadId)
  }, [activeThreadId])

  // useLayoutEffect (not useEffect) so the "loading" flag flips before the
  // browser paints - otherwise a newly-selected thread could flash its
  // (empty) initial state for a frame before the skeleton appears.
  useLayoutEffect(() => {
    if (activeThreadId) loadMessages(activeThreadId)
  }, [activeThreadId, loadMessages])

  async function handleNewChat() {
    try {
      const thread = await createThread()
      setActiveThreadId(thread.thread_id)
      setInputValue("")
    } catch (err) {
      setAppError(getErrorMessage(err))
    }
  }

  async function handleSend(content: string) {
    if (activeThreadId) {
      setInputValue("")
      sendMessage(activeThreadId, content)
      return
    }
    // Starting from the empty state with no thread yet: create one first,
    // then send straight to it using the id we just got back (not state,
    // which wouldn't be updated until next render). Keep the typed text in
    // the input until the thread is actually created, so a failure here
    // doesn't silently lose what the user wrote.
    try {
      const thread = await createThread()
      setInputValue("")
      setActiveThreadId(thread.thread_id)
      sendMessage(thread.thread_id, content)
    } catch (err) {
      setAppError(getErrorMessage(err))
    }
  }

  function handleSelectThread(threadId: string) {
    setActiveThreadId(threadId)
    setInputValue("")
  }

  async function handleConfirmDelete() {
    if (!deleteTargetId) return
    try {
      await deleteThread(deleteTargetId)
      if (deleteTargetId === activeThreadId) setActiveThreadId(null)
    } catch (err) {
      setAppError(getErrorMessage(err))
    } finally {
      setDeleteTargetId(null)
    }
  }

  const showSkeleton = chatState.isLoadingMessages
  const showLoadError = !showSkeleton && chatState.loadError
  const showEmptyState = !showSkeleton && !chatState.loadError && chatState.messages.length === 0

  return (
    <div className="flex h-screen overflow-hidden bg-app-bg">
      <Sidebar
        isOpen={isSidebarOpen}
        onClose={() => setIsSidebarOpen(false)}
        threads={threads}
        isLoadingThreads={isLoadingThreads}
        loadError={threadsLoadError}
        onRetryLoad={refresh}
        activeThreadId={activeThreadId}
        onNewChat={handleNewChat}
        onSelectThread={handleSelectThread}
        onRenameThread={renameThread}
        onDeleteRequest={setDeleteTargetId}
        userEmail={userEmail}
        onSignOut={onSignOut}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-app-border px-3 py-2">
          <button
            type="button"
            onClick={() => setIsSidebarOpen((open) => !open)}
            aria-label="Toggle sidebar"
            className="flex h-9 w-9 items-center justify-center rounded-full text-app-text-muted hover:bg-app-bg-hover hover:text-app-text"
          >
            <HamburgerIcon />
          </button>
          <span className="truncate text-sm font-medium text-app-text-muted">{activeThread?.name}</span>
          <ThemeToggle theme={theme} onToggle={toggleTheme} />
        </header>

        <main className="min-h-0 flex-1">
          {showSkeleton ? (
            <MessageSkeleton />
          ) : showLoadError ? (
            <InlineRetry message={chatState.loadError!} onRetry={() => activeThreadId && loadMessages(activeThreadId)} />
          ) : showEmptyState ? (
            <EmptyState seed={activeThreadId ?? "new"} onSuggestionClick={setInputValue} />
          ) : (
            <MessageList
              messages={chatState.messages}
              isSending={chatState.isSending}
              pendingError={chatState.pendingError}
              onRetry={() => activeThreadId && retry(activeThreadId)}
            />
          )}
        </main>

        <ChatInput
          value={inputValue}
          onChange={setInputValue}
          onSend={() => handleSend(inputValue)}
          disabled={chatState.isSending}
        />
      </div>

      {deleteTargetId && (
        <ConfirmDialog
          title="Delete conversation?"
          description="This permanently deletes this conversation and its messages."
          onConfirm={handleConfirmDelete}
          onCancel={() => setDeleteTargetId(null)}
        />
      )}

      {renameError && <Toast message={renameError} onDismiss={clearRenameError} />}
      {appError && <Toast message={appError} onDismiss={() => setAppError(null)} />}
    </div>
  )
}
