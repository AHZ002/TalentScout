# Reporting a security issue

For suspected access-control failures, exposed credentials or unintended disclosure of documents, answers or reports, keep the details private.

1. Open [Security advisories](https://github.com/AHZ002/TalentScout/security/advisories) and select **Report a vulnerability** if available.
2. If the button is unavailable, ask @AHZ002 to enable private reporting in a blank GitHub issue. Include only the request for a private channel. Wait for that channel before sending details.
3. Privately describe the affected commit, expected access boundary, observed behavior and impact. Use a local reproduction with synthetic records. Never include credentials, candidate URLs, real documents or applicant information.

Use only a local instance you control. Stop if you encounter someone else's data. Avoid testing against the shared demo or third-party services.

## Handling sensitive data

Treat candidate links as credentials, including everything after the URL fragment. Replace a disclosed link for an unfinished interview. Rotate exposed provider keys and owner credentials at their source. Redact request headers, screenshots and logs before sharing them.

When reviewing a fix, reproduce the problem privately on the affected revision, check the current branch and add a regression test for the access boundary. Coordinate disclosure after affected deployments have a fix.
