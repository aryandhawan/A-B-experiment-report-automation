const HASH_PREFIX = "#/t/"

export function readThreadIdFromHash(): string | null {
  const hash = window.location.hash
  return hash.startsWith(HASH_PREFIX) ? hash.slice(HASH_PREFIX.length) : null
}

export function writeThreadIdToHash(threadId: string | null): void {
  if (threadId) {
    window.location.hash = `${HASH_PREFIX}${threadId}`
  } else {
    history.replaceState(null, "", window.location.pathname + window.location.search)
  }
}
