import { useCallback, useEffect, useRef, useState } from "react"
import { configureAuthHandlers, setAuthToken } from "../api"
import { decodeJwtPayload, getGoogleAccountsId, loadGoogleIdentityScript, type GoogleCredentialResponse } from "../lib/googleIdentity"

const USE_MOCK = import.meta.env.VITE_USE_MOCK !== "false"
const TOKEN_STORAGE_KEY = "reportAssistant.googleIdToken"

export type AuthStatus = "mock" | "loading" | "signed-out" | "signed-in" | "forbidden"

export function useAuth() {
  const [status, setStatus] = useState<AuthStatus>(() => (USE_MOCK ? "mock" : "loading"))
  const [email, setEmail] = useState<string | null>(null)
  const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID

  // Kept in a ref too (not just state) so the silentReauth closure registered
  // once with api.ts always sees the latest applyToken/signOut without
  // having to re-run configureAuthHandlers on every render.
  const applyToken = useCallback((token: string) => {
    const payload = decodeJwtPayload(token)
    setAuthToken(token)
    try {
      sessionStorage.setItem(TOKEN_STORAGE_KEY, token)
    } catch {
      // Private browsing / storage blocked - the session just won't survive
      // a refresh, which is an acceptable tradeoff already noted in the report.
    }
    setEmail(payload?.email ?? null)
    setStatus("signed-in")
  }, [])

  const signOut = useCallback(() => {
    setAuthToken(null)
    try {
      sessionStorage.removeItem(TOKEN_STORAGE_KEY)
    } catch {
      // ignore
    }
    setEmail(null)
    setStatus("signed-out")
    getGoogleAccountsId()?.disableAutoSelect()
  }, [])

  const handleCredential = useCallback(
    (response: GoogleCredentialResponse) => {
      applyToken(response.credential)
    },
    [applyToken],
  )

  // One silent re-auth attempt via GSI's "One Tap" prompt, with auto_select
  // so it doesn't require a click. Resolves to a fresh token, or null if the
  // browser/Google won't show it (cooldown, no active Google session, etc.)
  // - api.ts falls back to the sign-in screen in that case.
  const silentReauthRef = useRef<() => Promise<string | null>>(async () => null)
  silentReauthRef.current = useCallback(async (): Promise<string | null> => {
    if (!clientId) return null
    try {
      await loadGoogleIdentityScript()
    } catch {
      return null
    }
    const googleId = getGoogleAccountsId()
    if (!googleId) return null

    return new Promise((resolve) => {
      let settled = false
      const finish = (token: string | null) => {
        if (settled) return
        settled = true
        if (token) applyToken(token)
        resolve(token)
      }

      googleId.initialize({
        client_id: clientId,
        auto_select: true,
        callback: (response) => finish(response.credential),
      })
      googleId.prompt((notification) => {
        if (notification.isNotDisplayed?.() || notification.isSkippedMoment?.() || notification.isDismissedMoment?.()) {
          finish(null)
        }
      })
      // Safety net in case neither the callback nor the moment listener fires.
      setTimeout(() => finish(null), 4000)
    })
  }, [clientId, applyToken])

  useEffect(() => {
    if (USE_MOCK) return
    configureAuthHandlers({
      onAuthFailure: (kind) => {
        setStatus(kind === "forbidden" ? "forbidden" : "signed-out")
      },
      silentReauth: () => silentReauthRef.current(),
    })
  }, [])

  // Hydrate from sessionStorage so a page refresh doesn't force a fresh
  // sign-in - the backend will reject the token on its own once it's
  // actually expired, which flows through the normal 401 path above.
  useEffect(() => {
    if (USE_MOCK) return
    let stored: string | null = null
    try {
      stored = sessionStorage.getItem(TOKEN_STORAGE_KEY)
    } catch {
      stored = null
    }
    if (stored) {
      applyToken(stored)
    } else {
      setStatus("signed-out")
    }
  }, [applyToken])

  return { status, email, clientId, handleCredential, signOut }
}
