import type { Message, ThreadSummary } from "../types"

// Tunables for exercising the UI's loading/error states without a backend.
export const mockConfig = {
  delayMs: 800,
  // ~30% of /chat calls fail with a simulated 502, so error states are easy to see.
  simulateChatFailures: true,
  chatFailureRate: 0.3,
}

const DEFAULT_THREAD_NAME = "New Conversation"

interface MockThread extends ThreadSummary {
  messages: Message[]
}

const threads = new Map<string, MockThread>()

function now(): string {
  return new Date().toISOString()
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function truncateName(text: string, limit = 50): string {
  const trimmed = text.trim()
  return trimmed.length <= limit ? trimmed : trimmed.slice(0, limit).trimEnd() + "..."
}

const SAMPLE_REPLIES = [
  `Conversion is up **4.2%** for the treatment group, but with only 62% chance to beat control - not quite reliable yet.

| Variation | Users | Conversion | Chance to Beat Control |
|---|---|---|---|
| Control | 1,204 | 3.1% | - |
| Treatment | 1,187 | 3.3% | 62% |

Revenue per visitor moved the same direction but is even noisier right now. I'd let it run another week before calling it.`,
  `Here's what's worth noting:

- Treatment is winning on AOV (+6.8%)
- Conversion is basically flat
- Traffic is still a bit low for the confidence levels to mean much

\`\`\`
chanceToBeatControl: 71%
\`\`\`

If you want, I can pull the exact numbers for a specific metric.`,
  `Got it - I don't have a report loaded for that experiment in this conversation. Want to pull up a specific experiment by name, or are you asking generally?`,
]

function pickReply(userMessage: string): string {
  const lower = userMessage.toLowerCase()
  if (lower.includes("export") || lower.includes("slide") || lower.includes("report")) {
    return "Sending this experiment's results to Make.com now - the updated slides should land in your Drive folder shortly."
  }
  const index = userMessage.length % SAMPLE_REPLIES.length
  return SAMPLE_REPLIES[index]
}

export const mockApi = {
  createThread(): ThreadSummary {
    const thread_id = crypto.randomUUID()
    const thread: MockThread = {
      thread_id,
      name: DEFAULT_THREAD_NAME,
      updated_at: now(),
      messages: [],
    }
    threads.set(thread_id, thread)
    return { thread_id: thread.thread_id, name: thread.name, updated_at: thread.updated_at }
  },

  listThreads(): ThreadSummary[] {
    return [...threads.values()]
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      .map(({ thread_id, name, updated_at }) => ({ thread_id, name, updated_at }))
  },

  getThread(threadId: string): MockThread | undefined {
    return threads.get(threadId)
  },

  getMessages(threadId: string): Message[] {
    const thread = threads.get(threadId)
    if (!thread) return []
    return thread.messages
  },

  renameThread(threadId: string, name: string): ThreadSummary | undefined {
    const thread = threads.get(threadId)
    if (!thread) return undefined
    thread.name = name
    thread.updated_at = now()
    return { thread_id: thread.thread_id, name: thread.name, updated_at: thread.updated_at }
  },

  deleteThread(threadId: string): boolean {
    return threads.delete(threadId)
  },

  async streamChat(threadId: string, userContent: string, onToken: (text: string) => void): Promise<void> {
    const thread = threads.get(threadId)
    if (!thread) {
      throw { status: 404 }
    }

    thread.messages.push({ role: "user", content: userContent })
    const reply = pickReply(userContent)

    // Simulate real token streaming: emit the reply a few characters at a
    // time with a tiny delay between chunks, so mock mode still "looks
    // smooth" without a backend.
    const CHUNK_SIZE = 3
    const CHUNK_DELAY_MS = 20
    for (let i = 0; i < reply.length; i += CHUNK_SIZE) {
      await delay(CHUNK_DELAY_MS)
      onToken(reply.slice(i, i + CHUNK_SIZE))
    }

    thread.messages.push({ role: "assistant", content: reply })
    if (thread.name === DEFAULT_THREAD_NAME) {
      thread.name = truncateName(userContent)
    }
    thread.updated_at = now()
  },
}
