# ResearchLens Session Configuration

This document explains Supabase Auth JWT/session behavior, SDK persistence, token refresh, and backend verification. **Code-verified client/API behavior** is distinguished below from **hosted Supabase Auth dashboard settings**, which have not been independently verified from repository files alone.

## Settings and recommendations

| Setting | Current value/evidence | Recommended value | Configuration location | Environment control |
|---|---|---|---|---|
| Access-token/JWT expiration | Hosted value unverified; API enforces the token's `exp` | 3600 seconds as a starting point | Supabase project Auth/JWT settings | No frontend variable |
| Refresh-token rotation | Hosted setting unverified; SDK uses refresh tokens | Enabled | Supabase Auth security/session settings | No frontend variable |
| Refresh-token reuse interval | Hosted value unverified | Keep the provider-supported/default 10-second interval unless its documented requirements differ | Supabase Auth session settings | No frontend variable |
| Session inactivity timeout | Hosted setting unverified; no application idle timer | 24 hours if available on the existing plan; otherwise record the provider's actual policy | Supabase Auth session settings | No frontend variable |
| Maximum session lifetime | Hosted setting unverified; no application maximum | 7 days if available on the existing plan; otherwise record the provider's actual policy | Supabase Auth session settings | No frontend variable |
| Browser persistence | Enabled by default in application code; built deployment value unverified | `true` for a private research beta | `frontend/src/auth/supabase.ts` | `VITE_AUTH_PERSIST_SESSION=true` |
| Automatic refresh | `autoRefreshToken: true` | Keep enabled | Supabase SDK options in application code | No new variable |
| Auth redirect handling | PKCE; `detectSessionInUrl: true`; SDK owns the exchange | Keep PKCE and exact redirect allowlists | SDK code and Supabase URL configuration | Frontend/API URLs are public env values; provider allowlist is manual |
| API cryptographic validation cache | Existing 30-second TTL, capped by JWT expiration; active profile/ADMIN authority loaded afresh | Keep unchanged | `src/api/auth.py` | No setting introduced in this phase |
| Secure email change / email confirmation | Integration supports confirmation; hosted settings unverified | Email confirmation and double-confirmation email change enabled | Supabase Auth | No frontend variable |

Provider inactivity/maximum-lifetime options may depend on the existing Supabase plan. No upgrade, paid service, or fake application control was introduced. Confirm the actual available settings before relying on a recommendation. A recommendation is not the current hosted value.

## JWT expiry versus session lifetime

The access token authorizes API calls until its expiry. A refresh token can obtain another access token while the provider still considers the session valid. Therefore a one-hour JWT does **not** imply a one-hour login. Total lifetime depends on provider rotation/reuse rules, inactivity and maximum-lifetime policies, revocation and browser storage.

ResearchLens does not add an idle countdown, a maximum-session timer, or a custom password/session database. Do not add `VITE_JWT_EXPIRY`, `VITE_SESSION_TIMEOUT`, or similar variables: they would not change Supabase's enforcement.

## Browser behavior

1. **First visit / reload:** the SDK resolves the stored session and automatic PKCE exchange. ResearchLens coalesces session reads and performs one active-account verification. The initial loading screen is used only while identity is unresolved.
2. **Normal token refresh:** the existing SDK owns token refresh. `TOKEN_REFRESHED` for the same user does not reinitialize the provider or unmount the workspace. Foreground account saves and background verification retain the previously verified UI while work is pending.
3. **Concurrent requests:** in-client session reads/forced refreshes share one flight. A 401 gets at most one replay, fenced to the same user. A newer existing token is reused instead of rotating again. Logout/user switching prevents stale account results and cross-account request replay.
4. **Temporary connectivity failure:** already verified account state remains mounted with a reconnect notice during account verification outages. Request errors remain errors; the backend still authenticates every operation. A fresh visit without resolved identity cannot enter protected routes merely because the network is unavailable.
5. **Terminal expiry/revocation/inactive account:** rejected or invalid account validation clears verified account state. SDK sign-out and terminal replay rejection clear the UI. Recovery links use the dedicated password-recovery flow. Backend validation continues to enforce token/project/subject/expiry and active ownership.
6. **Close and reopen:** with persistence enabled, the SDK stores its session in localStorage and can refresh it on reopening while the provider session remains valid. Clearing site storage, provider revocation, or a configured lifetime limit can require sign-in again. Browser restart persistence is subject to the browser's privacy policy.
7. **Persistence disabled:** `VITE_AUTH_PERSIST_SESSION=false` uses SDK memory storage. Reloading or closing the page loses the session. This is not a server-side revocation or inactivity policy.
8. **Inactivity:** there is no app-owned inactivity cutoff. Whether an inactive session expires is the hosted provider policy, currently unverified. Background automatic refresh should not be confused with human interaction or a locally implemented idle rule.
9. **Multiple tabs:** the installed SDK coordinates session state and uses BroadcastChannel where browser persistence/channel support are available. This SDK version uses its own lockless coordination by default; no custom browser-lock or second refresh loop was added. Exact simultaneous-tab/revocation behavior still needs a hosted browser smoke test. Browsers blocking storage/channels may have reduced cross-tab synchronization.
10. **Logout/password/security changes:** existing `supabase.auth.signOut()` remains the logout flow, with errors surfaced safely. Logout invalidates refresh sessions according to the SDK/provider scope and clears the local UI/cache. Already-issued JWTs may remain valid until expiry; do not claim immediate global access-token revocation. Password/security-change effects depend on the native provider flow/settings. ResearchLens account deletion additionally deactivates its profile, which the API checks on protected requests.

## Automatic refresh timing evidence

The installed Auth SDK has a 30-second automatic-refresh tick and a three-tick (approximately 90-second) expiry margin. Visibility and SDK recovery/backoff affect actual timing. These constants are not session-lifetime controls and were not changed. Refresh-token rotation/reuse is enforced by Supabase, not by these timer values.

## Configure deployment

Set only public values in the frontend build environment:

```dotenv
VITE_API_BASE_URL=https://YOUR_BACKEND.onrender.com
VITE_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=YOUR_PUBLIC_PUBLISHABLE_KEY
VITE_AUTH_PERSIST_SESSION=true
```

Configure the production site URL and exact `/auth/callback` and `/reset-password` URLs in Supabase Auth. Configure Google OAuth's provider callback separately using the existing setup instructions. Use the exact frontend origin in backend `FRONTEND_ORIGINS`; keep HTTPS and all existing server-side secret separation. Do not put service-role keys, JWT signing secrets, provider keys or database credentials in frontend variables.

Changing persistence requires a new frontend build. Changing hosted JWT/session policies requires provider configuration and validation; it is not controlled by a Vercel `VITE_*` setting.

## Verification scope and limits

Offline automated tests verify initial session resolution, SDK login/PKCE persistence and reopen, expired-token refresh, duplicate auth events, single-flight reads/refreshes, temporary failures, logout, rejected accounts, late-result fencing, identity switching, and one-replay request behavior. Browser fixtures verify protected-route redirects and logout navigation.

Hosted JWT expiry, refresh-token reuse, session inactivity/max lifetime, multi-tab revocation, email delivery, and password-change revocation depend on the operator-configured Supabase Auth dashboard settings and must be verified against the live deployment. Do not use local test-transport token expiries as evidence of hosted configuration.
