# Contributing to Versekare

Thank you for your interest in improving Versekare. Contributions are welcome in areas such as bug fixes, documentation, tests, performance improvements, and interface accessibility.

## Before you start

- Read the [README](README.md) and [developer documentation](README-DEVELOPER.md).
- Review the [license](LICENSE), especially the project’s non-commercial and redistribution restrictions.
- Check existing issues and pull requests before starting work.
- For a substantial feature or behavior change, open an issue first so the approach can be discussed.

## Development setup

Windows 10/11 64-bit is recommended for the full application workflow.

```powershell
git clone https://github.com/BERKASCEK/Versekare.git
cd Versekare
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama pull qwen3-vl:4b-instruct
.\.venv\Scripts\python.exe scripts\run.py --demo
```

For normal use, start the application with `baslat.bat` or:

```powershell
.\.venv\Scripts\python.exe scripts\run.py
```

Do not commit personal photos, lyrics, databases, generated thumbnails, logs, API keys, or credentials. `photos/`, `lyrics/`, `data/`, and `logs/` are ignored by Git.

## Making a change

1. Create a focused branch from `main`.
2. Keep the change small and limit it to one issue or feature.
3. Follow the existing Python, JavaScript, HTML, CSS, and configuration conventions.
4. Use clear names and add comments only where the implementation needs clarification.
5. Update relevant documentation and configuration examples.
6. Add or update tests for behavior that is introduced or corrected.

## Validation

Run the most relevant checks before opening a pull request:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m compileall -q app scripts
node --check wallpaper\app.js
```

When your change affects photo indexing or matching, also run the relevant indexing and matching diagnostics from `README-DEVELOPER.md`.

## Reporting bugs

Include as much of the following as possible:

- A clear description of the problem
- Steps to reproduce it
- Expected and actual behavior
- Windows and Python versions
- Ollama version and configured model
- Relevant log lines, screenshots, or test output

Do not publish personal content or private system information in bug reports.

## Proposing features

Describe:

- The user problem or workflow that needs improvement
- The proposed behavior
- Alternative approaches considered
- Whether the change affects privacy, licensing, Windows integration, or external services

## Pull requests

A pull request should:

- Have a clear title and explain the problem and solution
- Link the related issue, if applicable
- Describe tests that were run
- Include screenshots or recordings for visible interface changes
- Preserve the project’s local-first and privacy-preserving behavior
- Avoid unrelated formatting or refactoring

A maintainer may request changes or additional validation before merging.

## Copyright and licensing

Do not submit code, media, or documentation that you do not have the right to contribute.

By contributing, you confirm that you have the necessary rights to your contribution and agree that it may be used and maintained as part of Versekare under the project’s applicable licenses and written terms. Third-party components must retain their original licenses.

Do not use Versekare or contribution material for commercial purposes contrary to the [LICENSE](LICENSE).
