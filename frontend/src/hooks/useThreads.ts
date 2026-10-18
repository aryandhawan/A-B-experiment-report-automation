import { useCallback, useEffect, useState } from "react"
import * as api from "../api"
import { getErrorMessage } from "../api"
import type { ThreadSummary } from "../types"

export function useThreads() {
  const [threads, setThreads] = useState<ThreadSummary[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [renameError, setRenameError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoadError(null)
    try {
      const result = await api.listThreads()
      setThreads(result)
    } catch (err) {
      setLoadError(getErrorMessage(err))
    }
  }, [])

  useEffect(() => {
    setIsLoading(true)
    refresh().finally(() => setIsLoading(false))
  }, [refresh])

  const createThread = useCallback(async () => {
    const thread = await api.createThread()
    setThreads((prev) => [thread, ...prev])
    return thread
  }, [])

  // Optimistic: the row updates immediately, and reverts to the old name if
  // the backend call fails (e.g. the thread was deleted elsewhere).
  const renameThread = useCallback(async (threadId: string, name: string) => {
    setRenameError(null)
    const previous = threads.find((t) => t.thread_id === threadId)
    setThreads((prev) => prev.map((t) => (t.thread_id === threadId ? { ...t, name } : t)))
    try {
      const updated = await api.renameThread(threadId, name)
      setThreads((prev) => prev.map((t) => (t.thread_id === threadId ? updated : t)))
    } catch (err) {
      if (previous) {
        setThreads((prev) => prev.map((t) => (t.thread_id === threadId ? previous : t)))
      }
      setRenameError(getErrorMessage(err))
    }
  }, [threads])

  const deleteThread = useCallback(async (threadId: string) => {
    await api.deleteThread(threadId)
    setThreads((prev) => prev.filter((t) => t.thread_id !== threadId))
  }, [])

  // Drops a thread from the sidebar without calling the backend - used when
  // a 404 from /chat or GET messages tells us it's already gone server-side.
  const removeLocal = useCallback((threadId: string) => {
    setThreads((prev) => prev.filter((t) => t.thread_id !== threadId))
  }, [])

  return {
    threads,
    isLoading,
    loadError,
    renameError,
    clearRenameError: () => setRenameError(null),
    refresh,
    createThread,
    renameThread,
    deleteThread,
    removeLocal,
  }
}
