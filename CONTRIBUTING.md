# Contributing

All changes to `main` must go through a pull request from a separate branch and satisfy the required review and checks before merge.

Direct pushes to `main` are prohibited. Force pushes, including `--force-with-lease`, rewriting or deleting `main`, and bypassing branch protections are prohibited.

Repository administrators should enforce this policy with a GitHub branch ruleset targeting `main`: require a pull request before merging, block force pushes and branch deletion, and provide no bypass actors. Written rules alone do not enforce server-side protection.

Coding agents must also follow [AGENTS.md](AGENTS.md), including explicit authorization before publishing or merging changes.
