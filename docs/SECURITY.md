# Security and privacy

This document describes the controls in the code and the risks that remain.
It is not an audit result or a certification.

## Accounts and sessions

| Control | Implementation |
| :-- | :-- |
| Password storage | PBKDF2 with HMAC-SHA256, 310,000 iterations, and a random salt for each password |
| Session token | 256 random bits. The database keeps only its SHA-256 hash. |
| Session lifetime | 12 hours |
| Failed sign-in limit | 5 failures for one email and address, then a block of 5 minutes |
| Unknown email | The server does the same password work, so the time does not show that the account is missing |
| Staff registration | Needs `VERITAS_FACULTY_CODE`, with the same failure limit |

## Access rules

- Each gateway endpoint must declare who can call it. An endpoint without a rule answers 403.
- A test calls each endpoint as a visitor, a student, and staff. It fails for a new endpoint without a rule.
- A student reads only the submissions that their account sent. A matching email address gives no access.
- A submission of another person gives 404.
- Demo accounts read and change demo data only.

## Input protection

- Uploads have size, count, and text limits. See the [API reference](API.md#limits).
- The gateway reads ZIP files with limits on the number of files and the unpacked size.
- The CSV export protects against spreadsheet formulas in names and file names.
- Error answers do not contain SQL, file paths, or stack traces.

## Personal data

| Data | Location |
| :-- | :-- |
| Names, emails, and submitted text | Gateway database |
| Accounts and session hashes | Gateway database |
| Session token and theme | Browser storage |
| Indexed text and consent records | Engine memory, until a restart |

### Erasure

Staff can erase a submission. This removes the text, name, email, file name, score, and match details.
The record keeps a tombstone hash, the erasure time, the reason, and the review history.

An erasure does not change database backups, exported CSV files, or notes that name a student.
Check these separately.

### Regulations

- **DPDP Act 2023:** the engine helper does not verify age, identity, or consent. The institution is responsible for compliance.
- **UGC 2018:** the levels are a reference. The regulation does not cover coursework, and a panel makes formal decisions.

## Secrets

- Give all secrets as environment variables. The code has no default password.
- `.gitignore` excludes environment files, private keys, certificates, credential files, and local configuration.
- If a secret was ever in a commit, change it. A new commit does not remove it from the history.

## Known risks

| Risk | Action |
| :-- | :-- |
| The AI engine has no login. | Keep it on a private network, or put a gateway with access control in front of it. |
| The gateway permits all origins when `CORS_ALLOWED_ORIGINS` is not set. | Set it in production. |
| The browser keeps the session token in local storage. A script injection could read it. | Do not add scripts from other sites. |
| The failure limit is in memory for each instance. | Add a shared limit before you run more than one gateway. |
| One gateway makes and keeps the ledger seals. | Limit database access, and keep copies of the seals in another system. |
| The development profile turns on the H2 console and demo accounts. | Use the `prod` profile on a public server. |
| Anyone can add a submission without an account. | Add a rate limit in front of the gateway. |
| Visitors share the demo accounts. | Turn them off where people could add real work. |

## Report a problem

Send security problems to the repository owner in private. Do not open a public issue with the details.
