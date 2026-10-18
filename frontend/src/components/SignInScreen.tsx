import { useEffect, useRef } from "react"
import { brand } from "../brand"
import { getGoogleAccountsId, loadGoogleIdentityScript, type GoogleCredentialResponse } from "../lib/googleIdentity"

interface SignInScreenProps {
  status: "signed-out" | "forbidden"
  clientId?: string
  theme: "light" | "dark"
  onCredential: (response: GoogleCredentialResponse) => void
  onSwitchAccount: () => void
}

export function SignInScreen({ status, clientId, theme, onCredential, onSwitchAccount }: SignInScreenProps) {
  const buttonRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (status !== "signed-out" || !clientId) return
    let cancelled = false

    loadGoogleIdentityScript()
      .then(() => {
        if (cancelled) return
        const googleId = getGoogleAccountsId()
        if (!googleId || !buttonRef.current) return
        googleId.initialize({ client_id: clientId, callback: onCredential })
        googleId.renderButton(buttonRef.current, {
          type: "standard",
          theme: theme === "dark" ? "filled_black" : "outline",
          size: "large",
          shape: "pill",
          text: "signin_with",
        })
      })
      .catch(() => {
        // Leave buttonRef empty - the fallback text below still shows.
      })

    return () => {
      cancelled = true
    }
  }, [status, clientId, theme, onCredential])

  return (
    <div className="flex h-screen items-center justify-center bg-app-bg px-4">
      <div className="flex w-full max-w-sm flex-col items-center gap-4 rounded-2xl border border-app-border bg-app-bg-elevated p-8 text-center shadow-sm">
        <span className="flex h-12 w-12 items-center justify-center rounded-full bg-app-brand text-base font-semibold text-app-brand-contrast">
          {brand.logoText}
        </span>
        <h1 className="text-lg font-semibold text-app-text">{brand.name}</h1>

        {status === "forbidden" ? (
          <>
            <p className="text-sm text-app-text-muted">This Google account isn't allowed to use this app.</p>
            <button
              type="button"
              onClick={onSwitchAccount}
              className="rounded-full border border-app-border px-4 py-2 text-sm font-medium text-app-text hover:bg-app-bg-hover"
            >
              Use a different account
            </button>
          </>
        ) : (
          <>
            <p className="text-sm text-app-text-muted">Sign in to continue</p>
            {clientId ? (
              <div ref={buttonRef} />
            ) : (
              <p className="text-sm text-red-500">VITE_GOOGLE_CLIENT_ID is not set.</p>
            )}
          </>
        )}
      </div>
    </div>
  )
}
