from __future__ import annotations

import io
import os
import tempfile

import pandas as pd
import pyreadstat
from docx import Document
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "patient_id": [f"P{i:03d}" for i in range(1, 21)],
            "treatment_arm": [0, 1] * 10,
            "followup_sbp": [145, 132, 150, 129, 148, 134, 152, 130, 144, 131] * 2,
            "sbp_controlled": [0, 1, 0, 1, 0, 1, 0, 1, 0, 1] * 2,
            "age_years": [55, 61, 49, 64, 58, 52, 67, 50, 59, 63] * 2,
            "bmi": [28.4, 26.1, 31.0, None, 29.5, 24.8, 30.2, 27.1, 28.9, 25.4] * 2,
        }
    )


def _minimal_pdf_bytes(text: str) -> bytes:
    """Create a valid single-page PDF containing extractable ASCII text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
        + stream
        + b"\nendstream endobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = []
    for obj in objs:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n".encode("latin-1"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.write(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return buf.getvalue()


def test_health() -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_profile_xlsx() -> None:
    buf = io.BytesIO()
    second_df = pd.DataFrame({"sub_id": ["S1", "S2"], "score": [88, 92]})
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        _sample_df().to_excel(writer, sheet_name="TrialData", index=False)
        second_df.to_excel(writer, sheet_name="FollowUp", index=False)
    raw_xlsx = buf.getvalue()

    resp = client.post(
        "/api/datasets/profile",
        files={"file": ("hypertension.xlsx", raw_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["format"] == "xlsx"
    assert data["row_count"] == 20
    assert data["sheet_names"] == ["TrialData", "FollowUp"]
    assert data["selected_sheet"] == "TrialData"
    var_names = [v["name"] for v in data["variables"]]
    assert "followup_sbp" in var_names
    bmi_var = next(v for v in data["variables"] if v["name"] == "bmi")
    assert bmi_var["missing_pct"] == 10.0

    # Switch to second tab and verify generated R code targets that exact sheet
    resp2 = client.post(
        "/api/datasets/profile",
        data={"sheet_name": "FollowUp"},
        files={"file": ("hypertension.xlsx", raw_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp2.status_code == 200, resp2.text
    data2 = resp2.json()
    assert data2["selected_sheet"] == "FollowUp"
    assert [v["name"] for v in data2["variables"]] == ["sub_id", "score"]

    code_resp = client.post("/api/code/generate", json={"dataset": data2})
    assert code_resp.status_code == 200
    assert 'readxl::read_excel("hypertension.xlsx", sheet = "FollowUp")' in code_resp.json()["management_r"]


def test_profile_spss_sav_with_labels() -> None:
    df = _sample_df()
    with tempfile.NamedTemporaryFile(suffix=".sav", delete=False) as tmp:
        path = tmp.name
    try:
        pyreadstat.write_sav(
            df,
            path,
            column_labels={"treatment_arm": "Randomized Treatment Arm", "followup_sbp": "Week 12 SBP"},
            variable_value_labels={"treatment_arm": {0: "Placebo", 1: "Drug A"}},
        )
        with open(path, "rb") as fh:
            raw = fh.read()
    finally:
        os.unlink(path)

    resp = client.post(
        "/api/datasets/profile",
        files={"file": ("trial.sav", raw, "application/octet-stream")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["format"] == "sav"
    arm = next(v for v in data["variables"] if v["name"] == "treatment_arm")
    assert arm["label"] == "Randomized Treatment Arm"
    assert arm["scale"] == "binary"
    assert "Placebo" in arm["summary"] or "Drug A" in arm["summary"]


def test_profile_stata_dta() -> None:
    df = _sample_df()
    with tempfile.NamedTemporaryFile(suffix=".dta", delete=False) as tmp:
        path = tmp.name
    try:
        pyreadstat.write_dta(
            df,
            path,
            column_labels={"age_years": "Participant Age (Years)"},
        )
        with open(path, "rb") as fh:
            raw = fh.read()
    finally:
        os.unlink(path)

    resp = client.post(
        "/api/datasets/profile",
        files={"file": ("cohort.dta", raw, "application/octet-stream")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["format"] == "dta"
    assert data["row_count"] == 20
    age = next(v for v in data["variables"] if v["name"] == "age_years")
    assert age["label"] == "Participant Age (Years)"


def test_extract_protocol_pdf_and_docx() -> None:
    pdf_bytes = _minimal_pdf_bytes(
        "Randomized controlled trial protocol. Inclusion criteria: age_years >= 40. Alpha = 0.05."
    )
    resp_pdf = client.post(
        "/api/protocol/extract",
        files={"file": ("study_protocol.pdf", pdf_bytes, "application/pdf")},
    )
    assert resp_pdf.status_code == 200, resp_pdf.text
    pdata = resp_pdf.json()
    assert pdata["format"] == "pdf"
    assert pdata["suggested_design"] == "rct"
    assert pdata["suggested_alpha"] == "0.05"

    doc = Document()
    doc.add_paragraph("Retrospective cohort survival study using Cox regression.")
    doc.add_paragraph("Primary hypothesis: Biomarker improves survival.")
    doc_buf = io.BytesIO()
    doc.save(doc_buf)
    resp_docx = client.post(
        "/api/protocol/extract",
        files={"file": ("protocol.docx", doc_buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert resp_docx.status_code == 200, resp_docx.text
    ddata = resp_docx.json()
    assert ddata["format"] == "docx"
    assert ddata["suggested_design"] == "survival"
    assert "Biomarker" in ddata["suggested_hypothesis"]


def test_questions_and_r_code_generation() -> None:
    csv_bytes = _sample_df().to_csv(index=False).encode("utf-8")
    prof = client.post(
        "/api/datasets/profile",
        files={"file": ("study.csv", csv_bytes, "text/csv")},
    ).json()

    for v in prof["variables"]:
        if v["name"] in {"followup_sbp", "sbp_controlled"}:
            v["role"] = "dependent"
        elif v["name"] == "treatment_arm":
            v["role"] = "independent"
        elif v["name"] in {"age_years", "bmi"}:
            v["role"] = "covariate"

    q_resp = client.post(
        "/api/questions",
        json={"dataset": prof, "objectives": {"general": "Test Drug A", "specific": ["Compare SBP"]}},
    )
    assert q_resp.status_code == 200
    assert len(q_resp.json()["questions"]) >= 3

    code_resp = client.post(
        "/api/code/generate",
        json={
            "dataset": prof,
            "objectives": {"general": "Evaluate Drug A", "specific": ["Compare SBP"]},
            "protocol": {"inclusion_criteria": "age_years >= 40"},
            "preferences": {
                "study_design": "rct",
                "missing_strategy": "mice",
                "multiplicity": "BH",
            },
            "options": {"robust_se": True, "include_plots": True},
        },
    )
    assert code_resp.status_code == 200, code_resp.text
    cdata = code_resp.json()
    assert "readr::read_csv" in cdata["management_r"]
    assert "mice::mice" in cdata["management_r"]
    assert "gtsummary::tbl_summary" in cdata["univariate_r"]
    assert "stat_qq" in cdata["univariate_r"]
    assert "p_uni_cat" in cdata["univariate_r"]
    assert "rstatix::" in cdata["bivariate_r"]
    assert "geom_violin" in cdata["bivariate_r"]
    assert "p_cor_heat" in cdata["bivariate_r"]
    assert "stats::lm(followup_sbp" in cdata["multivariate_r"]
    assert "stats::glm(sbp_controlled" in cdata["multivariate_r"]
    assert "performance::check_model" in cdata["multivariate_r"]
    assert "pROC::ggroc" in cdata["multivariate_r"]
    assert "format: html" in cdata["quarto_qmd"]


def test_r_worker_status_and_verify_mocked() -> None:
    import subprocess
    from unittest.mock import MagicMock, patch

    from app.models import RWorkerStatus

    # 1. Worker unavailable returns clean structured response (not HTTP 500)
    with patch(
        "app.services.r_verifier.check_r_worker_status",
        return_value=RWorkerStatus(
            docker_available=True,
            image_ready=False,
            image_name="quantr-r-worker:latest",
            message="Image not built yet.",
        ),
    ):
        resp = client.post("/api/code/verify", data={"script": "x <- 1 + 1", "mode": "syntax"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "worker_unavailable"
        assert body["ok"] is False

    # 2. Successful syntax/execute verification checks hardened Docker flags
    ready_status = RWorkerStatus(
        docker_available=True,
        image_ready=True,
        image_name="quantr-r-worker:latest",
        message="Ready",
    )
    fake_proc = MagicMock(returncode=0, stdout="EXECUTION_OK: Completed 2 expressions.\n", stderr="")
    with patch("app.services.r_verifier.check_r_worker_status", return_value=ready_status), \
         patch("app.services.r_verifier.shutil.which", return_value="/usr/bin/docker"), \
         patch("app.services.r_verifier.subprocess.run", return_value=fake_proc) as mock_run:
        csv_bytes = _sample_df().to_csv(index=False).encode("utf-8")
        resp = client.post(
            "/api/code/verify",
            data={"script": "df <- read.csv('study.csv'); nrow(df)", "mode": "execute", "timeout_sec": "25"},
            files={"dataset_file": ("study.csv", csv_bytes, "text/csv")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "passed"
        assert body["ok"] is True
        assert "EXECUTION_OK" in body["stdout"]
        called_cmd = mock_run.call_args[0][0]
        assert "--network=none" in called_cmd
        assert "--read-only" in called_cmd
        assert "--cap-drop=ALL" in called_cmd
        assert "--memory=512m" in called_cmd

    # 3. Timeout handling
    with patch("app.services.r_verifier.check_r_worker_status", return_value=ready_status), \
         patch("app.services.r_verifier.shutil.which", return_value="/usr/bin/docker"), \
         patch("app.services.r_verifier.subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="docker", timeout=10)):
        resp = client.post(
            "/api/code/verify",
            data={"script": "Sys.sleep(99)", "mode": "execute", "timeout_sec": "10"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "timeout"
        assert body["exit_code"] == 124


def test_gemini_status_refine_and_autofix_mocked() -> None:
    import json
    from unittest.mock import patch

    csv_bytes = _sample_df().to_csv(index=False).encode("utf-8")
    prof = client.post(
        "/api/datasets/profile",
        files={"file": ("study.csv", csv_bytes, "text/csv")},
    ).json()

    # 1. Status reflects GEMINI_API_KEY presence
    with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
        st = client.get("/api/llm/status").json()
        assert st["provider"] == "gemini"
        assert st["configured"] is False

    # 2. Refine & Auto-fix with mocked Gemini response
    refine_json = json.dumps({
        "updated_script": "# Stratified by treatment_arm\nlibrary(tidyverse)\n",
        "explanation": "Added treatment_arm stratification.",
    })
    fix_json = json.dumps({
        "fixed_script": "df <- readr::read_csv('study.csv')\n",
        "diagnosis": "Replaced missing column reference with valid column name.",
    })
    with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=False):
        st2 = client.get("/api/llm/status").json()
        assert st2["configured"] is True
        assert "gemini-2.5-flash" in st2["available_models"]
        assert "gemini-2.5-pro" in st2["available_models"]

        with patch("app.services.llm_gemini._call_gemini", return_value=refine_json):
            r_resp = client.post(
                "/api/code/refine",
                json={
                    "script": "library(tidyverse)",
                    "instruction": "Stratify by treatment_arm",
                    "dataset": prof,
                    "model": "gemini-2.5-pro",
                },
            )
            assert r_resp.status_code == 200, r_resp.text
            assert r_resp.json()["model"] == "gemini-2.5-pro"
            assert "Stratified" in r_resp.json()["updated_script"]

        with patch("app.services.llm_gemini._call_gemini", return_value=fix_json):
            f_resp = client.post(
                "/api/code/autofix",
                json={
                    "script": "df <- read_csv('study.csv')",
                    "stderr": "RUNTIME_ERROR: could not find function 'read_csv'",
                    "error_summary": "RUNTIME_ERROR: could not find function 'read_csv'",
                    "dataset": prof,
                    "model": "gemini-2.5-pro",
                },
            )
            assert f_resp.status_code == 200, f_resp.text
            assert f_resp.json()["model"] == "gemini-2.5-pro"
            assert "readr::read_csv" in f_resp.json()["fixed_script"]


def test_saved_studies_crud_and_privacy() -> None:
    csv_bytes = _sample_df().to_csv(index=False).encode("utf-8")
    prof = client.post(
        "/api/datasets/profile",
        files={"file": ("hypertension.csv", csv_bytes, "text/csv")},
    ).json()
    assert len(prof["preview_rows"]) == 5

    # 1. Create study
    create_resp = client.post(
        "/api/studies",
        json={
            "title": "Hypertension RCT Study",
            "dataset": prof,
            "objectives": {"general": "Compare SBP", "specific": ["Describe cohort"]},
            "preferences": {"study_design": "rct"},
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    study_id = created["id"]
    assert created["title"] == "Hypertension RCT Study"
    # Privacy check: raw participant preview rows must NOT be persisted
    assert created["dataset"]["preview_rows"] == []

    # 2. List studies
    list_resp = client.get("/api/studies")
    assert list_resp.status_code == 200
    assert any(s["id"] == study_id for s in list_resp.json())

    # 3. Get & Update study
    upd_resp = client.put(
        f"/api/studies/{study_id}",
        json={
            "title": "Hypertension RCT Study (v2)",
            "dataset": prof,
            "objectives": {"general": "Compare SBP at week 12", "specific": ["Describe cohort"]},
            "preferences": {"study_design": "rct", "missing_strategy": "mice"},
        },
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["title"] == "Hypertension RCT Study (v2)"
    assert upd_resp.json()["preferences"]["missing_strategy"] == "mice"

    # 4. Delete study & verify 404
    del_resp = client.delete(f"/api/studies/{study_id}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True

    missing_resp = client.get(f"/api/studies/{study_id}")
    assert missing_resp.status_code == 404



