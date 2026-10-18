import { useEffect, useRef, useState } from "react"
import type { ThreadSummary } from "../types"

interface ThreadRowProps {
  thread: ThreadSummary
  isActive: boolean
  onSelect: () => void
  onRename: (name: string) => void
  onDeleteRequest: () => void
}

export function ThreadRow({ thread, isActive, onSelect, onRename, onDeleteRequest }: ThreadRowProps) {
  const [isEditing, setIsEditing] = useState(false)
  const [editValue, setEditValue] = useState(thread.name)
  const [isMenuOpen, setIsMenuOpen] = useState(false)
  const [isInvalid, setIsInvalid] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (isEditing) inputRef.current?.focus()
  }, [isEditing])

  useEffect(() => {
    if (!isMenuOpen) return
    function onClickOutside(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setIsMenuOpen(false)
      }
    }
    document.addEventListener("mousedown", onClickOutside)
    return () => document.removeEventListener("mousedown", onClickOutside)
  }, [isMenuOpen])

  function startEditing() {
    setEditValue(thread.name)
    setIsInvalid(false)
    setIsEditing(true)
    setIsMenuOpen(false)
  }

  function commitEdit() {
    const trimmed = editValue.trim()
    if (!trimmed) {
      setIsInvalid(true)
      return
    }
    if (trimmed !== thread.name) onRename(trimmed)
    setIsEditing(false)
  }

  function cancelEdit() {
    setEditValue(thread.name)
    setIsInvalid(false)
    setIsEditing(false)
  }

  if (isEditing) {
    return (
      <div className="px-2 py-1">
        <input
          ref={inputRef}
          value={editValue}
          onChange={(e) => {
            setEditValue(e.target.value)
            setIsInvalid(false)
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") commitEdit()
            if (e.key === "Escape") cancelEdit()
          }}
          onBlur={commitEdit}
          className={`w-full rounded-lg border bg-app-bg px-2 py-1.5 text-sm text-app-text outline-none ${
            isInvalid ? "border-red-500" : "border-app-border focus:border-app-brand"
          }`}
        />
      </div>
    )
  }

  return (
    <div
      className={`group relative flex items-center rounded-lg px-2 py-1 ${
        isActive ? "bg-app-bg-hover" : "hover:bg-app-bg-hover"
      }`}
    >
      <button
        type="button"
        onClick={onSelect}
        title={thread.name}
        className="min-w-0 flex-1 truncate py-1 text-left text-sm text-app-text"
      >
        {thread.name}
      </button>

      <div ref={menuRef} className="relative">
        <button
          type="button"
          onClick={() => setIsMenuOpen((open) => !open)}
          aria-label="Thread options"
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-app-text-muted opacity-0 group-hover:opacity-100 hover:bg-app-bg data-[open=true]:opacity-100 max-md:opacity-100"
          data-open={isMenuOpen}
        >
          <svg viewBox="0 0 24 24" fill="currentColor" className="h-4 w-4">
            <circle cx="12" cy="5" r="1.6" />
            <circle cx="12" cy="12" r="1.6" />
            <circle cx="12" cy="19" r="1.6" />
          </svg>
        </button>

        {isMenuOpen && (
          <div className="absolute right-0 top-full z-20 mt-1 w-32 rounded-lg border border-app-border bg-app-bg py-1 shadow-lg">
            <button
              type="button"
              onClick={startEditing}
              className="block w-full px-3 py-1.5 text-left text-sm text-app-text hover:bg-app-bg-hover"
            >
              Rename
            </button>
            <button
              type="button"
              onClick={() => {
                setIsMenuOpen(false)
                onDeleteRequest()
              }}
              className="block w-full px-3 py-1.5 text-left text-sm text-red-500 hover:bg-app-bg-hover"
            >
              Delete
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
