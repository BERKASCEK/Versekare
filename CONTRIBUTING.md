# Contributing to Versekare

## Project and contribution policy

Versekare is a single-author project maintained and updated by **BERKASCEK**. The project is publicly available for people to download and use, subject to the [license](LICENSE). Individuals may use it for personal, non-commercial purposes.

The project owner is the only person who makes and publishes changes to the project. External code and documentation contributions, patches, and pull requests are not accepted. Issues may still be used to report problems or suggest ideas, but there is no guarantee that they will be implemented.

Downloading the official repository for permitted personal use does not grant permission to redistribute it, publish modified copies, or create and distribute forks. See the [license](LICENSE) for the full terms.

## Development setup for the project owner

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

1. Work on a focused branch or directly on `main` as appropriate.
2. Keep the change limited to one issue or feature.
3. Follow the existing Python, JavaScript, HTML, CSS, and configuration conventions.
4. Use clear names and add comments only where the implementation needs clarification.
5. Update relevant documentation and configuration examples.
6. Add or update tests for behavior that is introduced or corrected.

## Validation

Run the relevant checks before completing a change:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m compileall -q app scripts
node --check wallpaper\app.js
```

When a change affects photo indexing or matching, also run the relevant indexing and matching diagnostics from `README-DEVELOPER.md`.

## Bug reports and feature ideas

A report or suggestion should include:

- A clear description
- Steps to reproduce, for bugs
- Expected and actual behavior
- Windows and Python versions
- Ollama version and configured model
- Relevant log lines, screenshots, or test output

Do not publish personal content or private system information.

## Copyright and licensing

Do not add code, media, or documentation that the project owner does not have the right to use or distribute.

Versekare is governed by the [LICENSE](LICENSE). Commercial use, redistribution, publication, and distribution of modified copies are prohibited unless the project owner grants explicit written permission.

The project name and copyright remain with **BERKASCEK**. Third-party components retain their original licenses.
