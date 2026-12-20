# ResearchLens Supabase Auth emails

These HTML bodies customize existing Supabase template slots. They are prepared in this repository and **have not been verified against or confirmed saved in the hosted Supabase dashboard** from repository contents alone: browser/dashboard inspection is required to confirm live template state. Template variables and links follow the [Supabase email template reference](https://supabase.com/docs/guides/auth/auth-email-templates).

The sender remains **ResearchLens <no-reply@auth.researchlens.mukundstack.me>** through the user's existing Supabase/Resend SMTP integration. There is no separate Resend API implementation.

## Apply in the hosted project

1. Open the ResearchLens project (`odhvvdqecmqyapmlfqmk`) and its [Auth Email Templates page](https://supabase.com/dashboard/project/odhvvdqecmqyapmlfqmk/auth/templates).
2. Inspect the current subject/body and notification toggle before editing. Match each existing slot to the table below; copy its HTML file into the body editor and its subject into the subject field.
3. Preview and save **Confirm sign up**, **Reset password**, and **Change email address**. Preserve email confirmation and secure email change settings.
4. For the four security notifications, customize the existing body only if that notification is already enabled. Leave disabled notification switches disabled. If a slot is unavailable, skip that unused notification and record it; do not add a custom send hook.
5. Reopen each saved slot to confirm the subject and body persisted. Trigger controlled signup, recovery and secure email-change flows and inspect the delivered messages on mobile and desktop. Local HTML checks are not evidence of delivery or mail-client rendering.

| Existing dashboard slot | Body file | Subject | Current flow |
| --- | --- | --- | --- |
| Confirm sign up | [confirmation.html](confirmation.html) | Confirm your ResearchLens email address | Used |
| Reset password | [recovery.html](recovery.html) | Reset your ResearchLens password | Used |
| Change email address | [email_change.html](email_change.html) | Confirm your ResearchLens email change | Used; secure confirmation at both addresses |
| Password changed | [password_changed.html](password_changed.html) | Your ResearchLens password was changed | Only if already enabled |
| Email address changed | [email_changed.html](email_changed.html) | Your ResearchLens email address was changed | Only if already enabled |
| Sign-in method linked | [identity_linked.html](identity_linked.html) | A sign-in method was linked to ResearchLens | Only if already enabled; relevant to native identity linking |
| Sign-in method removed | [identity_unlinked.html](identity_unlinked.html) | A sign-in method was removed from ResearchLens | Only if already enabled |

[manifest.json](manifest.json) records the same slot/subject mapping. These files do not update a hosted project automatically; there is no new local Supabase stack or deployment configuration.

## Link and variable contract

- Action buttons and their copyable fallback links use `{{ .ConfirmationURL }}` exactly. Supabase constructs the verification token, action type and allowed `redirect_to`. No application verification endpoint or hand-built token URL is introduced.
- `{{ .SiteURL }}` is only a general application link. The sending subdomain is not the frontend website. Set the hosted **Site URL** to the deployed frontend origin (for example, the Vercel production URL) and keep exact `/auth/callback` and `/reset-password` redirect URLs allowlisted in Supabase Auth (see [Supabase setup](../../docs/deployment/SUPABASE_SETUP.md)).
- `{{ .Email }}` is the native account email. `{{ .NewEmail }}` is used only in **Change email address**; `{{ .OldEmail }}` only in **Email address changed**. `{{ .Provider }}` appears only in sign-in method notifications. User metadata is not interpolated.
- PKCE links require the browser/origin that initiated the request. `localhost` and `127.0.0.1` have separate browser storage. No fixed expiry is promised; the project controls expiry and links are single-use.
- **Magic link / OTP** remains unchanged because the frontend currently uses email/password and Google OAuth, with no passwordless sign-in UI. Invitation, reauthentication, phone and MFA templates remain the existing Supabase defaults. No additional authentication flow or notification is enabled.

## Acceptance to record

For each applied slot, record dashboard save, delivered sender/subject, rendered button and fallback link, and correct outcome. Signup should confirm the email and establish a session; recovery should open `/reset-password`; secure email change should require the native confirmations and return to `/auth/callback`. Expired/reused links should show a clear failure. Notification messages should contain the supported variables and never offer an authentication token link.
