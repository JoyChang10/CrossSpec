# CrossSpec

CrossSpec is a Python portfolio prototype for finding commercial recessed 2 × 4 ft LED troffers across manufacturers. The planned search will check mandatory specifications against documented product configurations and link candidates to their source evidence. It supports research and comparison. Engineering approval is outside the project scope.

## Current status

Task 1.1 provides a local Git workspace, a private GitHub repository with `main` as its default branch, a Python virtual environment, pinned direct dependencies, and a dependency import smoke test. No live product data has been acquired yet. The catalog, extraction pipeline, and search are planned. Keep source PDFs and restricted data local under `data/`. Only explicitly cleared files may be included in Git.

## Setup and test

Run the commands from the repository root. If you need a local copy, clone the private repository using `git clone https://github.com/JoyChang10/CrossSpec.git` and enter the `CrossSpec` directory. Windows setup was tested with Python 3.13.9. The PDF dependency uses the upstream PyMuPDF Lite distribution, which exposes `pymupdf` for core PDF operations and keeps the environment free of the ONNX layout runtime.

### Windows PowerShell

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest
```

### macOS or Linux

```sh
python3 --version
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m pip check
./.venv/bin/python -m pytest
```

The [project plan](docs/PROJECT_PLAN.md) defines the scope. The [progress log](docs/PROGRESS.md) records setup and validation results.
