// Single place to swap in the client's branding. Everything else (CSS
// variables in index.css, the sidebar header) reads from this file, so
// re-skinning the app is a change in ONE place.
export const brand = {
  name: "Report Assistant",
  // Short label used where space is tight (collapsed sidebar, favicon alt text).
  shortName: "RA",
  // Tailwind-friendly hex values - swap these for the client's palette.
  colorLight: "#4f46e5", // indigo-600
  colorDark: "#818cf8", // indigo-400 (lighter so it still reads on dark backgrounds)
  // Replace with an <img> src (e.g. "/client-logo.svg") once the client provides one.
  logoText: "RA",
  // Hardcoded until real auth/user profiles exist - used to personalize the
  // empty-state greeting (see EmptyState.tsx).
  userName: "Varun",
}
