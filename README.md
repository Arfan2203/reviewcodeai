# ReviewCodeAI Stable v13
# ReviewCodeAI

ReviewCodeAI is a local full-stack code review app. It accepts pasted code or uploaded files, detects the actual technology from code content, warns when the file name and code language do not match, creates a language-specific review, produces a fixed-code draft, generates tests/checklists, and downloads files with the correct extension.

## Features

- Paste or upload source code
- Manual language selector plus Auto Detect
- Supports JavaScript, Python, Java, HTML, CSS, JSON, React/TypeScript labels
- File/content mismatch warning
- Correct fixed-code download extension: `.py`, `.js`, `.java`, `.css`, etc.
- Recent reviews with clear history
- Review score based on issue severity
- Agent Q&A about score, language, issues, and download file name

## Run locally

### Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install --no-cache-dir -r requirements.txt
python -m uvicorn app.main:app --reload
```

Backend runs on `http://127.0.0.1:8000`.

### Frontend

Open a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Notes

This version uses a deterministic local analyzer, so it works without any paid AI key. It is built for reliable demo behavior and clear language-specific results.
