// Thin wrapper around Google Identity Services (GSI) - just the bits this
// app needs (render the button, prompt for silent re-auth, decode the email
// out of the returned ID token for display). Full verification of the token
// always happens server-side; anything read here is for UI only.

export interface GoogleCredentialResponse {
  credential: string
}

interface GoogleIdConfig {
  client_id: string
  callback: (response: GoogleCredentialResponse) => void
  auto_select?: boolean
}

interface GoogleIdButtonOptions {
  type?: "standard" | "icon"
  theme?: "outline" | "filled_blue" | "filled_black"
  size?: "large" | "medium" | "small"
  shape?: "rectangular" | "pill" | "circle" | "square"
  text?: "signin_with" | "signup_with" | "continue_with" | "signin"
}

interface GoogleIdPromptNotification {
  isNotDisplayed?: () => boolean
  isSkippedMoment?: () => boolean
  isDismissedMoment?: () => boolean
}

interface GoogleAccountsId {
  initialize: (config: GoogleIdConfig) => void
  renderButton: (parent: HTMLElement, options: GoogleIdButtonOptions) => void
  prompt: (momentListener?: (notification: GoogleIdPromptNotification) => void) => void
  disableAutoSelect: () => void
}

declare global {
  interface Window {
    google?: { accounts: { id: GoogleAccountsId } }
  }
}

const GSI_SRC = "https://accounts.google.com/gsi/client"

let loadPromise: Promise<void> | null = null

export function loadGoogleIdentityScript(): Promise<void> {
  if (window.google?.accounts?.id) return Promise.resolve()
  if (loadPromise) return loadPromise

  loadPromise = new Promise((resolve, reject) => {
    const script = document.createElement("script")
    script.src = GSI_SRC
    script.async = true
    script.defer = true
    script.onload = () => resolve()
    script.onerror = () => {
      loadPromise = null
      reject(new Error("Failed to load Google Identity Services"))
    }
    document.head.appendChild(script)
  })
  return loadPromise
}

export function getGoogleAccountsId(): GoogleAccountsId | null {
  return window.google?.accounts?.id ?? null
}

// Decodes the ID token's payload WITHOUT verifying the signature - only ever
// used to read the email for display (e.g. "signed in as x@y.com"). The
// backend independently verifies every token on every request.
export function decodeJwtPayload(token: string): { email?: string } | null {
  try {
    const base64 = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")
    const json = decodeURIComponent(
      atob(base64)
        .split("")
        .map((c) => "%" + c.charCodeAt(0).toString(16).padStart(2, "0"))
        .join(""),
    )
    return JSON.parse(json)
  } catch {
    return null
  }
}
