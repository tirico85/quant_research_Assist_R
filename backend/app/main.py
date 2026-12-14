from __future__ import annotations

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.db import get_db, init_db
from app.models import (
    AutoFixRequest,
    AutoFixResponse,
    DatasetProfile,
    FollowUpRequest,
    FollowUpResponse,
    GenerateCodeRequest,
    GenerateCodeResponse,
    LLMStatus,
    ProtocolExtract,
    RefineCodeRequest,
    RefineCodeResponse,
    RVerifyResponse,
    RWorkerStatus,
    StudyDetail,
    StudySaveRequest,
    StudySummary,
)
from app.services.llm_gemini import (
    autofix_r_script_with_gemini,
    generate_gemini_follow_up_questions,
    get_gemini_api_key,
    get_llm_status,
    refine_r_script_with_gemini,
)
from app.services.profiler import parse_and_profile_dataset
from app.services.protocol import parse_protocol_file
from app.services.questions import build_follow_up_questions
from app.services.r_generator import generate_r_suite
from app.services.r_verifier import check_r_worker_status, verify_r_script_in_docker
from app.services.studies import (
    create_study,
    delete_study,
    get_study,
    list_studies,
    update_study,
)

init_db()

app = FastAPI(
    title="QuantR Studio API",
    version="0.5.0",
    description="Quantitative research dataset profiler, protocol extractor, saved studies, Gemini-powered R code generator, and sandboxed R verifier.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "quantr-studio-api"}


@app.get("/api/llm/status", response_model=LLMStatus)
def llm_status() -> LLMStatus:
    return get_llm_status()


@app.post("/api/datasets/profile", response_model=DatasetProfile)
async def profile_dataset(
    file: UploadFile = File(...),
    sheet_name: str | None = Form(default=None),
) -> DatasetProfile:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded file must have a filename.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        return parse_and_profile_dataset(content, file.filename, sheet_name=sheet_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Failed to parse dataset: {exc}") from exc


@app.post("/api/protocol/extract", response_model=ProtocolExtract)
async def extract_protocol(file: UploadFile = File(...)) -> ProtocolExtract:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded protocol must have a filename.")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded protocol file is empty.")
    try:
        return parse_protocol_file(content, file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Failed to extract protocol: {exc}") from exc


@app.post("/api/questions", response_model=FollowUpResponse)
def get_follow_up_questions(payload: FollowUpRequest) -> FollowUpResponse:
    if get_gemini_api_key():
        try:
            return generate_gemini_follow_up_questions(payload, model=payload.model)
        except Exception:
            pass
    return build_follow_up_questions(payload)


@app.post("/api/code/generate", response_model=GenerateCodeResponse)
def generate_code(payload: GenerateCodeRequest) -> GenerateCodeResponse:
    return generate_r_suite(payload)


@app.post("/api/code/refine", response_model=RefineCodeResponse)
def refine_code(payload: RefineCodeRequest) -> RefineCodeResponse:
    if not payload.instruction.strip():
        raise HTTPException(status_code=400, detail="Refinement instruction cannot be empty.")
    status = get_llm_status()
    if not status.configured:
        raise HTTPException(status_code=503, detail=status.message)
    try:
        updated, explanation, used_model = refine_r_script_with_gemini(
            script=payload.script,
            instruction=payload.instruction,
            dataset=payload.dataset,
            objectives=payload.objectives,
            protocol=payload.protocol,
            model=payload.model,
        )
        return RefineCodeResponse(
            updated_script=updated,
            explanation=explanation,
            model=used_model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini refinement failed: {exc}") from exc


@app.post("/api/code/autofix", response_model=AutoFixResponse)
def autofix_code(payload: AutoFixRequest) -> AutoFixResponse:
    status = get_llm_status()
    if not status.configured:
        raise HTTPException(status_code=503, detail=status.message)
    try:
        fixed, diagnosis, used_model = autofix_r_script_with_gemini(
            script=payload.script,
            stderr=payload.stderr,
            error_summary=payload.error_summary,
            dataset=payload.dataset,
            model=payload.model,
        )
        return AutoFixResponse(
            fixed_script=fixed,
            diagnosis=diagnosis,
            model=used_model,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini auto-fix failed: {exc}") from exc


@app.get("/api/r-worker/status", response_model=RWorkerStatus)
def r_worker_status() -> RWorkerStatus:
    return check_r_worker_status()


@app.post("/api/code/verify", response_model=RVerifyResponse)
async def verify_code(
    script: str = Form(...),
    mode: str = Form(default="syntax"),
    timeout_sec: int = Form(default=30),
    dataset_file: UploadFile | None = File(default=None),
) -> RVerifyResponse:
    if not script.strip():
        raise HTTPException(status_code=400, detail="R script cannot be empty.")
    dataset_bytes = await dataset_file.read() if dataset_file else None
    dataset_name = dataset_file.filename if dataset_file else None
    return verify_r_script_in_docker(
        script=script,
        mode=mode,
        dataset_bytes=dataset_bytes,
        dataset_filename=dataset_name,
        timeout_sec=timeout_sec,
    )


@app.get("/api/studies", response_model=list[StudySummary])
def api_list_studies(db: Session = Depends(get_db)) -> list[StudySummary]:
    return list_studies(db)


@app.post("/api/studies", response_model=StudyDetail, status_code=201)
def api_create_study(
    payload: StudySaveRequest, db: Session = Depends(get_db)
) -> StudyDetail:
    return create_study(db, payload)


@app.get("/api/studies/{study_id}", response_model=StudyDetail)
def api_get_study(study_id: str, db: Session = Depends(get_db)) -> StudyDetail:
    study = get_study(db, study_id)
    if not study:
        raise HTTPException(status_code=404, detail="Study not found.")
    return study


@app.put("/api/studies/{study_id}", response_model=StudyDetail)
def api_update_study(
    study_id: str, payload: StudySaveRequest, db: Session = Depends(get_db)
) -> StudyDetail:
    study = update_study(db, study_id, payload)
    if not study:
        raise HTTPException(status_code=404, detail="Study not found.")
    return study


@app.delete("/api/studies/{study_id}")
def api_delete_study(study_id: str, db: Session = Depends(get_db)) -> dict[str, bool]:
    deleted = delete_study(db, study_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Study not found.")
    return {"deleted": True}

