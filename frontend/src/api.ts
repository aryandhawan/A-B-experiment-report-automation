import type { Message, ThreadSummary } from "./types"
import { mockApi, mockConfig } from "./mock/mockData"

// --- Switching from mock to real backend ---
// Set VITE_USE_MOCK=false (see .env.local) to call the real API at
// VITE_API_URL instead of the in-memory mock. Nothing else in the app needs
// to change - every function below has the same signature either way.
const USE_MOCK = import.meta.env.VITE_USE_MOCK !== "false"
const API_BASE_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/+$/, "")

// The backend can legitimately take up to ~60s per model attempt with
// retries, so give /chat a generous client-side ceiling before giving up.
const CHAT_TIMEOUT_MS = 180_000

// --- Auth wiring ---
// api.ts has no React state of its own - the auth hook (useAuth) hands it a
// token to attach to every request, and a callback to try once when a
// request comes back 401/403, via configureAuthHandlers().
let authToken: string | null = null
let authFailureHandler: ((kind: "unauthorized" | "forbidden", detail: string) => void) | null = null
let silentReauth: (() => Promise<string | null>) | null = null

export function setAuthToken(token: string | null): void {
  authToken = token
}

export function configureAuthHandlers(opts: {
  onAuthFailure: (kind: "unauthorized" | "forbidden", detail: string) => void
  silentReauth: () => Promise<string | null>
}): void {
  authFailureHandler = opts.onAuthFailure
  silentReauth = opts.silentReauth
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = "ApiError"
    this.status = status
  }
}

// Maps a status code to the copy the user should see. Centralised here so
// every error state in the UI reads consistently, and so the raw backend
// `detail` text (which can contain upstream provider error strings) never
// reaches the user - it's logged instead.
export function getErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    console.error(`[api] request failed (status ${error.status}): ${error.message}`)
    if (error.status === 502 || error.status === 504) {
      return "The model is busy or timed out. Try again."
    }
    if (error.status === 404) {
      return "This conversation no longer exists."
    }
    if (error.status === 422) {
      return "Something went wrong with that request."
    }
    if (error.status === 401) {
      return "Your session expired. Please sign in again."
    }
    if (error.status === 403) {
      return "This Google account isn't allowed to use this app."
    }
    if (error.status === 0) {
      return "Can't reach the server. Check that the backend is running."
    }
    return "Something went wrong. Try again."
  }
  console.error(error)
  return "Something went wrong. Try again."
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function parseErrorDetail(res: Response): Promise<string> {
  try {
    const body = await res.json()
    if (body && typeof body.detail === "string") return body.detail
  } catch {
    // Body wasn't JSON (or was empty) - fall through to a generic message.
  }
  return `Request failed (${res.status})`
}

async function doFetch(path: string, init: RequestInit | undefined, timeoutMs: number | undefined): Promise<Response> {
  const controller = new AbortController()
  const timeoutId = timeoutMs ? setTimeout(() => controller.abort(), timeoutMs) : undefined

  try {
    const headers: Record<string, string> = { "Content-Type": "application/json", ...(init?.headers as Record<string, string> | undefined) }
    if (authToken) headers.Authorization = `Bearer ${authToken}`
    return await fetch(`${API_BASE_URL}${path}`, { ...init, headers, signal: controller.signal })
  } catch (err) {
    if (controller.signal.aborted) {
      throw new ApiError(504, "Client-side timeout waiting for the model")
    }
    // fetch rejects with a generic TypeError for DNS/connection-refused/CORS
    // failures - there's no useful detail to surface beyond "it's down".
    throw new ApiError(0, "Can't reach the server. Check that the backend is running.")
  } finally {
    if (timeoutId) clearTimeout(timeoutId)
  }
}

async function request<T>(path: string, init?: RequestInit, timeoutMs?: number, isRetry = false): Promise<T> {
  const res = await doFetch(path, init, timeoutMs)

  if (res.status === 401 && !isRetry) {
    // The ID token expired mid-session - try one silent re-auth (One Tap),
    // and if that gets a fresh token, retry this exact request once before
    // giving up and sending the user back to the sign-in screen.
    const newToken = silentReauth ? await silentReauth() : null
    if (newToken) {
      authToken = newToken
      return request<T>(path, init, timeoutMs, true)
    }
    const detail = await parseErrorDetail(res)
    authFailureHandler?.("unauthorized", detail)
    throw new ApiError(401, detail)
  }

  if (res.status === 403) {
    const detail = await parseErrorDetail(res)
    authFailureHandler?.("forbidden", detail)
    throw new ApiError(403, detail)
  }

  if (!res.ok) {
    throw new ApiError(res.status, await parseErrorDetail(res))
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export async function createThread(): Promise<ThreadSummary> {
  if (USE_MOCK) {
    await delay(mockConfig.delayMs)
    return mockApi.createThread()
  }
  return request<ThreadSummary>("/threads", { method: "POST" })
}

export async function listThreads(): Promise<ThreadSummary[]> {
  if (USE_MOCK) {
    await delay(mockConfig.delayMs)
    return mockApi.listThreads()
  }
  return request<ThreadSummary[]>("/threads")
}

export async function getThreadMessages(threadId: string): Promise<Message[]> {
  if (USE_MOCK) {
    await delay(mockConfig.delayMs)
    const thread = mockApi.getThread(threadId)
    if (!thread) throw new ApiError(404, "Thread not found")
    return mockApi.getMessages(threadId)
  }
  return request<Message[]>(`/threads/${threadId}/messages`)
}

export async function renameThread(threadId: string, name: string): Promise<ThreadSummary> {
  if (USE_MOCK) {
    await delay(mockConfig.delayMs)
    const updated = mockApi.renameThread(threadId, name)
    if (!updated) throw new ApiError(404, "Thread not found")
    return updated
  }
  return request<ThreadSummary>(`/threads/${threadId}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  })
}

export async function deleteThread(threadId: string): Promise<void> {
  if (USE_MOCK) {
    await delay(mockConfig.delayMs)
    const deleted = mockApi.deleteThread(threadId)
    if (!deleted) throw new ApiError(404, "Thread not found")
    return
  }
  // 204 No Content - request() already skips res.json() for that status.
  await request<void>(`/threads/${threadId}`, { method: "DELETE" })
}

interface StreamEvent {
  type: "token" | "error" | "done"
  text?: string
  status?: number
  detail?: string
}

// /chat streams NDJSON lines (one {"type": ...} object per line) instead of
// a single JSON body, so the model's reply can render token-by-token instead
// of popping in all at once after the full generation finishes. Uses
// fetch()'s ReadableStream rather than EventSource, since EventSource can't
// send an Authorization header.
export async function streamChat(threadId: string, messages: Message[], onToken: (text: string) => void): Promise<void> {
  if (messages.length === 0 || messages[messages.length - 1].role !== "user") {
    throw new ApiError(422, "Last message must be from the user")
  }

  if (USE_MOCK) {
    await delay(mockConfig.delayMs)
    if (mockConfig.simulateChatFailures && Math.random() < mockConfig.chatFailureRate) {
      throw new ApiError(502, "Simulated upstream failure")
    }
    try {
      await mockApi.streamChat(threadId, messages[messages.length - 1].content, onToken)
      return
    } catch {
      throw new ApiError(404, "Thread not found")
    }
  }

  const res = await doFetch(
    "/chat",
    { method: "POST", body: JSON.stringify({ thread_id: threadId, messages }) },
    CHAT_TIMEOUT_MS,
  )

  if (res.status === 401) {
    // Same silent-reauth-then-retry-once flow as request() - duplicated
    // rather than shared since the streaming body can't be replayed through
    // the generic JSON request() path.
    const newToken = silentReauth ? await silentReauth() : null
    if (newToken) {
      authToken = newToken
      return streamChat(threadId, messages, onToken)
    }
    const detail = await parseErrorDetail(res)
    authFailureHandler?.("unauthorized", detail)
    throw new ApiError(401, detail)
  }
  if (res.status === 403) {
    const detail = await parseErrorDetail(res)
    authFailureHandler?.("forbidden", detail)
    throw new ApiError(403, detail)
  }
  if (!res.ok) {
    throw new ApiError(res.status, await parseErrorDetail(res))
  }

  const reader = res.body?.getReader()
  if (!reader) {
    throw new ApiError(0, "The server response had no body to stream.")
  }
  const decoder = new TextDecoder()
  let buffer = ""
  let sawDone = false

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let newlineIndex: number
    while ((newlineIndex = buffer.indexOf("\n")) !== -1) {
      const line = buffer.slice(0, newlineIndex)
      buffer = buffer.slice(newlineIndex + 1)
      if (!line) continue

      const event = JSON.parse(line) as StreamEvent
      if (event.type === "token" && event.text) {
        onToken(event.text)
      } else if (event.type === "error") {
        throw new ApiError(event.status ?? 502, event.detail ?? "The model backend failed to respond.")
      } else if (event.type === "done") {
        sawDone = true
      }
    }
  }

  if (!sawDone) {
    // The stream ended without an explicit done or error line - the
    // connection dropped or the server hit an unhandled exception.
    throw new ApiError(502, "The connection to the server was interrupted. Press Retry to continue.")
  }
}
