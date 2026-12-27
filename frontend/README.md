# TalentScout web client

Follow the [local setup](../README.md#run-locally) to start FastAPI and Vite. From this directory use `npm ci` and `npm run dev`. The fictional walkthrough works without provider credentials.

- [App.tsx](src/App.tsx) handles the recruiter workspace, candidate interview, pending reports and assessments.
- [GuestAccess.tsx](src/GuestAccess.tsx) presents the Turnstile challenge for guest access.
- [api.ts](src/api.ts) handles typed requests and response validation. The API defaults to `http://127.0.0.1:8000`.
- [MarkdownText.tsx](src/MarkdownText.tsx) renders formatted interview content.

Only use public values for `VITE_API_BASE_URL` and `VITE_TURNSTILE_SITE_KEY`. Vite exposes these to browsers. Keep provider keys and the owner token out of frontend configuration.

## Browser checks

Run `npm run lint` and `npx --no-install tsc -b`, then check the affected views at desktop and mobile widths.

1. Open the fictional walkthrough and check that questions and assessment text wrap correctly.
2. For interview changes, use a configured local backend and fictional guidance. This consumes provider quota. Create a role and open its candidate link in another tab.
3. Submit one answer, reload and check the question and answer count. Replace the link in the recruiter tab and verify the old link loses access.
4. Finish with the replacement link. Check the report in both views. If a recoverable report error occurs, retry the report and confirm the answer count stays the same.
