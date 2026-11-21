# Transcript Advisor

A prototype Streamlit app for OCR-assisted transcript review and study-plan matching. It is currently configured around one university's transcript and study-plan formats; its recommendations are not official academic or exemption decisions.

## Requirements

- Python 3.11 (the configured development container uses Python 3.11).
- Git and pip.
- For Linux installations, the system package `libgl1` is listed in `packages.txt`.

## Setup

Clone the repository and open a terminal in its root directory. Create and activate a virtual environment.

### Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### macOS / Linux

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

Upgrade pip and install the project dependencies:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On Linux, install the system package before the Python dependencies if it is not already present:

```bash
sudo apt-get update
sudo apt-get install -y libgl1
```

Before using plan matching, make sure `data/rules/study_plan_parsed.json` is present. The `data/` directory is Git-ignored, so this local rules file is not included in a fresh clone. Study-plan uploads are parsed for display; they do not automatically create the matching rules file.

## Run the application

From the repository root, with the virtual environment activated:

```bash
python -m streamlit run streamlit_app.py
```

Streamlit prints a local URL (usually `http://localhost:8501`) to open in your browser. The app accepts transcript and study-plan PDFs or page images (PNG/JPG/JPEG). Uploads are limited to 10 MB and PDFs to 5 pages.

## Anonymized sample

The repository includes an anonymized/synthetic sample transcript as parsed JSON:

- [Sample transcript](tests/fixtures/transcript.expected.json)
- [OCR fixture used by the smoke test](tests/fixtures/ocr_result.example.json)

These are reference/test fixtures, not uploadable documents. The app's upload widget accepts PDF and image files.

---

## Deploy (optional)

- Push the repository to GitHub and create a Streamlit Community Cloud app from it.
- Configure the required local study-plan rules file in the deployment environment. Do not include real student transcripts or credentials in a public deployment.

## Privacy

Keep credentials and `.streamlit/secrets.toml` out of version control. The local study-plan rules file is stored under the Git-ignored `data/` directory.
