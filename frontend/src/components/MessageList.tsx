import { useEffect, useRef } from "react"
import type { Message as MessageType } from "../types"
import { Message } from "./Message"
import { TypingIndicator } from "./TypingIndicator"
import { ChatError } from "./ChatError"

interface MessageListProps {
  messages: MessageType[]
  isSending: boolean
  pendingError: string | null
  onRetry: () => void
}

const BOTTOM_THRESHOLD_PX = 80

export function MessageList({ messages, isSending, pendingError, onRetry }: MessageListProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const isNearBottomRef = useRef(true)

  function handleScroll() {
    const el = containerRef.current
    if (!el) return
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    isNearBottomRef.current = distanceFromBottom < BOTTOM_THRESHOLD_PX
  }

  // Only auto-scroll to the newest message if the user was already near the
  // bottom - otherwise scrolling up to read history would keep getting yanked.
  useEffect(() => {
    if (!isNearBottomRef.current) return
    containerRef.current?.scrollTo({ top: containerRef.current.scrollHeight })
  }, [messages, isSending, pendingError])

  // Tokens haven't started arriving yet (still deciding on tool calls, or
  // waiting on the model to start generating) - show the three-dot
  // indicator. The instant the first token lands, the last message becomes
  // an assistant reply and we switch to a live streaming cursor instead.
  const lastMessage = messages[messages.length - 1]
  const isStreamingReply = isSending && lastMessage?.role === "assistant"

  return (
    <div ref={containerRef} onScroll={handleScroll} className="h-full overflow-y-auto">
      <div className="mx-auto flex max-w-3xl flex-col gap-4 px-4 py-6">
        {messages.map((message, i) => (
          <Message key={i} message={message} isStreaming={isStreamingReply && i === messages.length - 1} />
        ))}
        {isSending && !isStreamingReply && <TypingIndicator />}
        {pendingError && <ChatError message={pendingError} onRetry={onRetry} />}
      </div>
    </div>
  )
}
