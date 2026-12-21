# Security

Please report a vulnerability through GitHub's private reporting (Security tab, "Report a vulnerability"), not in a public
issue. You will get an answer within five working days.

## What protects users

- Passwords are hashed with Argon2id. Access tokens are short-lived.
- Every database query is limited to the signed-in user's own data, and tests check this.
- Text from users, documents and web pages is treated as data. Tools that write or draft a document wait for the user's
  approval.
- CI scans for leaked secrets, vulnerable packages and container problems.
- Cloud deployments use short-lived credentials from GitHub's OIDC provider. There are no stored cloud keys.
