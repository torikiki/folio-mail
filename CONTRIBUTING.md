# Contributing to Folio

A useful first contribution is a reproducible bug report. Use the issue forms to share a workflow, a small fictional example and the result you expected. For security concerns, follow [SECURITY.md](SECURITY.md).

Folio uses the [Folio Source-Available License](LICENSE). Please review both parts, including the Commons Clause condition, before contributing. Under section 5, intentional submissions for inclusion use these project terms unless you explicitly state otherwise or have a separate agreement. You retain copyright in your contributions.

Only submit work you have permission to contribute. Discuss different terms with the maintainer before submitting. Identify third-party code and preserve its notices in [NOTICE](NOTICE) and the associated files.

## Development workflow

1. Fork the repository, start a focused branch from the latest `main` and check the [architecture](docs/architecture.md).
2. Follow the [setup instructions](README.md#run-from-source). Use the test profile with fictional data. Keep sync and sending disconnected from real accounts.
3. Add a regression test that fails on the original code. Cover offline operation and retries for changes to sync or delivery. Use addresses ending in .test.
4. Run `python tests/check.py` from the virtual environment and `git diff --check`. Inspect the staged diff for private information.
5. For agreed changes, open a pull request against the branch agreed with the maintainer. Describe what changed, test results, remaining risks and any recovery steps. The maintainer reviews changes before merging to main.

Good starting points include keyboard navigation, Italian contact queries and synthetic mailbox performance tests. Discuss database migrations, dependencies and protocol changes first.
