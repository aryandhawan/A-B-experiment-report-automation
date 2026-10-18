interface ThemeToggleProps {
  theme: "light" | "dark"
  onToggle: () => void
}

export function ThemeToggle({ theme, onToggle }: ThemeToggleProps) {
  return (
    <button
      type="button"
      onClick={onToggle}
      title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
      aria-label="Toggle theme"
      className="flex h-9 w-9 items-center justify-center rounded-full text-app-text-muted hover:bg-app-bg-hover hover:text-app-text"
    >
      {theme === "dark" ? (
        // Sun icon
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} className="h-5 w-5">
          <circle cx="12" cy="12" r="4" />
          <path
            strokeLinecap="round"
            d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"
          />
        </svg>
      ) : (
        // Moon icon
        <svg viewBox="0 0 24 24" fill="currentColor" className="h-5 w-5">
          <path d="M20.742 13.045a8.088 8.088 0 0 1-2.077.273c-4.516 0-8.182-3.666-8.182-8.182 0-.717.093-1.412.267-2.075a9.933 9.933 0 0 0-5.573 8.936c0 5.523 4.477 10 10 10a9.933 9.933 0 0 0 9.933-8.683 7.989 7.989 0 0 1-4.368-.269Z" />
        </svg>
      )}
    </button>
  )
}
