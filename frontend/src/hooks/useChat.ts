import { useCallback, useRef, useState } from "react"
import * as api from "../api"
import { ApiError, getErrorMessage } from "../api"
import type { Message } from "../types"

export interface ThreadChatState {
  messages: Message[]
  isLoadingMessages: boolean
  loadError: string | null
  isSending: boolean
  pendingError: string | null
}

const EMPTY_STATE: ThreadChatState = {
  messages: [],
  isLoadingMessages: false,
  loadError: null,
  isSending: false,
  pendingError: null,
}

/**
 * Chat state for every thread, keyed by thread_id - not just the currently
 * selected one. This is what lets a slow /chat response for thread A land
 * safely even after the user has switched to thread B: each thread's
 * messages/isSending/error live in their own slot, so a background update
 * never touches whatever is currently on screen for a different thread.
 */
export function useChat(onMessageSent: () => void, onThreadGone: (threadId: string) => void) {
  const [statesByThread, setStatesByThread] = useState<Record<string, ThreadChatState>>({})
  const lastAttemptByThread = useRef<Record<string, Message[]>>({})
  // Guards against an older GET messages response (e.g. the user clicked
  // another thread, then clicked back) overwriting a newer one.
  const loadSeqByThread = useRef<Record<string, number>>({})

  const getState = useCallback(
    (threadId: string | null): ThreadChatState => (threadId ? statesByThread[threadId] ?? EMPTY_STATE : EMPTY_STATE),
    [statesByThread],
  )

  const patch = useCallback((threadId: string, patchObj: Partial<ThreadChatState>) => {
    setStatesByThread((prev) => ({
      ...prev,
      [threadId]: { ...(prev[threadId] ?? EMPTY_STATE), ...patchObj },
    }))
  }, [])

  const loadMessages = useCallback(
    async (threadId: string) => {
      const seq = (loadSeqByThread.current[threadId] ?? 0) + 1
      loadSeqByThread.current[threadId] = seq
      patch(threadId, { isLoadingMessages: true, loadError: null })
      try {
        const messages = await api.getThreadMessages(threadId)
        if (loadSeqByThread.current[threadId] !== seq) return // a newer load for this thread won
        setStatesByThread((prev) => {
          const current = prev[threadId] ?? EMPTY_STATE
          // A send that started (or finished) while this GET was in flight
          // already has the correct, more current message list - the GET's
          // answer reflects an older server state and would blow away the
          // optimistic user message / the reply that just came back.
          if (current.isSending) {
            return { ...prev, [threadId]: { ...current, isLoadingMessages: false } }
          }
          return { ...prev, [threadId]: { ...current, messages, isLoadingMessages: false } }
        })
      } catch (err) {
        if (loadSeqByThread.current[threadId] !== seq) return
        const friendly = getErrorMessage(err)
        patch(threadId, { isLoadingMessages: false })
        if (err instanceof ApiError && err.status === 404) {
          onThreadGone(threadId)
        } else {
          patch(threadId, { loadError: friendly })
        }
      }
    },
    [onThreadGone, patch],
  )

  const runAttempt = useCallback(
    async (threadId: string, attemptMessages: Message[]) => {
      lastAttemptByThread.current[threadId] = attemptMessages
      // Reset to the clean pre-reply state before starting - this also
      // discards any partial assistant bubble left over from a previous
      // attempt that failed partway through streaming.
      patch(threadId, { messages: attemptMessages, isSending: true, pendingError: null })

      let accumulated = ""
      const onToken = (text: string) => {
        accumulated += text
        patch(threadId, { messages: [...attemptMessages, { role: "assistant", content: accumulated }] })
      }

      try {
        await api.streamChat(threadId, attemptMessages, onToken)
        patch(threadId, { isSending: false, pendingError: null })
        delete lastAttemptByThread.current[threadId]
        onMessageSent()
      } catch (err) {
        const friendly = getErrorMessage(err)
        patch(threadId, { isSending: false })
        if (err instanceof ApiError && err.status === 404) {
          onThreadGone(threadId)
        } else {
          // Whatever was already streamed in via onToken stays visible
          // (runAttempt only resets `messages` at the START of the next
          // attempt) - the error banner appears alongside it, and Retry
          // starts a fresh attempt from attemptMessages.
          patch(threadId, { pendingError: friendly })
        }
      }
    },
    [onMessageSent, onThreadGone, patch],
  )

  const sendMessage = useCallback(
    (threadId: string, content: string) => {
      // Compute the full message list from the current (already-rendered)
      // state directly, rather than trying to read it back out of a setState
      // updater - React doesn't guarantee that updater runs synchronously,
      // so a closure variable assigned inside it can still be empty here.
      const current = statesByThread[threadId] ?? EMPTY_STATE
      const attemptMessages: Message[] = [...current.messages, { role: "user", content }]
      runAttempt(threadId, attemptMessages)
    },
    [statesByThread, runAttempt],
  )

  const retry = useCallback(
    (threadId: string) => {
      const attempt = lastAttemptByThread.current[threadId]
      if (attempt) runAttempt(threadId, attempt)
    },
    [runAttempt],
  )

  return { getState, loadMessages, sendMessage, retry }
}
