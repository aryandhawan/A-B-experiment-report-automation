import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import type { Message as MessageType } from "../types"

interface MessageProps {
  message: MessageType
  isStreaming?: boolean
}

export function Message({ message, isStreaming }: MessageProps) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl bg-app-brand px-4 py-2 text-sm text-app-brand-contrast sm:max-w-[70%]">
          {message.content}
        </div>
      </div>
    )
  }

  // A trailing block cursor while tokens are still arriving - a standard
  // "still typing" affordance for streamed text, stripped once isStreaming
  // goes false (the reply is complete).
  const content = isStreaming ? `${message.content} ▍` : message.content

  return (
    <div className="markdown-body max-w-full overflow-x-auto text-sm text-app-text">
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
    </div>
  )
}
