# QuantR Studio — Full-Stack Quantitative Research & R Code Assistant

A full-stack web application (**FastAPI + React/Vite**) for quantitative researchers to upload datasets in any standard statistical format, attach research objectives and optional study protocols, assign variable roles, answer clarifying methodological questions, and generate reproducible 4-module R and Quarto (`.qmd`) scripts.

## Architecture

- **`backend/` (FastAPI + Python 3.12)**
  - `POST /api/datasets/profile`: Parses & profiles `.csv`, `.tsv`, `.xlsx`, `.xls` (`openpyxl`), `.sav` SPSS, `.dta` Stata, `.sas7bdat`/`.xpt` SAS (`pyreadstat`), `.parquet` (`pyarrow`), and `.json` — preserving SPSS/Stata variable & value labels and flagging PII columns.
  - `POST /api/protocol/extract`: Extracts text from `.pdf` (`pypdf`), `.docx` (`python-docx`), `.txt`, and `.md`, auto-suggesting study design, $\alpha$ level, inclusion criteria, and primary hypothesis.
  - `POST /api/questions`: Generates context-aware methodological follow-up questions.
  - `POST /api/code/generate`: Produces modular R scripts for (1) Database Management, (2) Univariate Descriptives, (3) Bivariate & Inferential Tests, and (4) Multivariate Modeling & Diagnostics, plus a Quarto `.qmd` report.
  - `GET /api/r-worker/status` & `POST /api/code/verify`: Checks Docker worker availability and verifies/dry-runs generated R scripts inside an isolated container (`--network=none`, `--read-only`, `--cap-drop=ALL`, `--memory=512m`, `--cpus=1`, non-root user).
- **`r-worker/` (Hardened R 4.4 Sandbox Image)**
  - `r-worker/Dockerfile` & `r-worker/run_verify.R`: Pre-installs `tidyverse`, `haven`, `readxl`, `janitor`, `naniar`, `mice`, `gtsummary`, `rstatix`, `car`, `performance`, `pROC`, `lme4`, `survival`, `arrow`, and runs syntax or dry-run verification without network access.
- **`frontend/` (React + Vite + Vanilla CSS)**
  - 5-step guided workspace proxying `/api` requests to FastAPI (`http://127.0.0.1:8000`), including **Check R Syntax** and **Run in R Sandbox** controls in Step 5.

## Running Locally

### 1. Build the Sandboxed R Verification Worker Image (Optional for dry-run verification)
```bash
docker build -t quantr-r-worker:latest ./r-worker
```

### 2. Start the FastAPI Backend
```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

### 3. Start the React Frontend
```bash
cd frontend
npm run dev
```

### 4. Run Backend Tests
```bash
cd backend
PYTHONPATH=. .venv/bin/pytest -v
```

## Production Deployment

### Option A: Docker Compose (PostgreSQL + FastAPI + Nginx Frontend)
```bash
cp .env.example .env
# Edit .env with your GEMINI_API_KEY and a strong POSTGRES_PASSWORD
docker build -t quantr-r-worker:latest ./r-worker
docker compose -f docker-compose.prod.yml up --build -d
```

### Option B: Cloud Blueprint (Render)
Push this repository to GitHub and deploy using [`render.yaml`](./render.yaml) (provisions managed PostgreSQL, the FastAPI Docker service, and the static React frontend with `/api/*` rewrites).

