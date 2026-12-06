# Security policy

## Supported versions

The latest `0.1.x` release is the supported line. Fixes land there and in
`main`; older releases are not patched.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting: open the **Security** tab and
choose **Report a vulnerability**, or go straight to
https://github.com/LacklusterOpsec/morningdaw-update/security/advisories/new.
That keeps the report private until a fix is ready. Please do not open a public
issue for a security problem.

Never include any of these in an issue, a discussion, or a report:

- your Morningdew password or email address
- a session token or the `Authorization` GUID from a download request
- a downloaded installer, or an unredacted `state.json` / log file
- a screenshot that shows your account name

## Scope

In scope: this tool's own code — credential handling and keychain use, the
download/verify/install path, archive extraction (`.zip` and `.tar.xz`), the
elevation hand-off, scheduled-task registration, and anything that could log a
secret.

Out of scope: the Morningdew backend, MorningDAW itself, and the security of any
account other than your own. Report those to Morningdew Media.

## What to expect

Best effort, with no SLA. A confirmed issue gets a fix, a changelog entry, and
credit unless you ask otherwise.
