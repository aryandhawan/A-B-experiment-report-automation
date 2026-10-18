export type Role = "user" | "assistant"

export interface Message {
  role: Role
  content: string
}

export interface ThreadSummary {
  thread_id: string
  name: string
  updated_at: string
}

export interface ChatRequest {
  thread_id: string
  messages: Message[]
}
