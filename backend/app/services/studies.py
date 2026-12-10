from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import StudyRecord
from app.models import (
    AnalysisPreferences,
    CodeOptions,
    DatasetProfile,
    GenerateCodeResponse,
    ObjectivesInput,
    ProtocolInput,
    StudyDetail,
    StudySaveRequest,
    StudySummary,
)


def _strip_raw_preview_rows(dataset: DatasetProfile | None) -> str | None:
    """Persist only the anonymized Data Dictionary metadata (never raw participant rows)."""
    if dataset is None:
        return None
    sanitized = dataset.model_copy(update={"preview_rows": []})
    return sanitized.model_dump_json()


def _record_to_summary(rec: StudyRecord) -> StudySummary:
    return StudySummary(
        id=rec.id,
        title=rec.title,
        dataset_file_name=rec.dataset_file_name or "",
        study_design=rec.study_design or "cross_sectional",
        created_at=rec.created_at.isoformat(),
        updated_at=rec.updated_at.isoformat(),
    )


def _record_to_detail(rec: StudyRecord) -> StudyDetail:
    return StudyDetail(
        id=rec.id,
        title=rec.title,
        dataset_file_name=rec.dataset_file_name or "",
        study_design=rec.study_design or "cross_sectional",
        dataset=DatasetProfile.model_validate_json(rec.dataset_json) if rec.dataset_json else None,
        objectives=ObjectivesInput.model_validate_json(rec.objectives_json or "{}"),
        protocol=ProtocolInput.model_validate_json(rec.protocol_json or "{}"),
        preferences=AnalysisPreferences.model_validate_json(rec.preferences_json or "{}"),
        options=CodeOptions.model_validate_json(rec.options_json or "{}"),
        code_result=(
            GenerateCodeResponse.model_validate_json(rec.code_result_json)
            if rec.code_result_json
            else None
        ),
        created_at=rec.created_at.isoformat(),
        updated_at=rec.updated_at.isoformat(),
    )


def list_studies(db: Session) -> list[StudySummary]:
    rows = db.scalars(select(StudyRecord).order_by(StudyRecord.updated_at.desc())).all()
    return [_record_to_summary(r) for r in rows]


def get_study(db: Session, study_id: str) -> StudyDetail | None:
    rec = db.get(StudyRecord, study_id)
    return _record_to_detail(rec) if rec else None


def create_study(db: Session, payload: StudySaveRequest) -> StudyDetail:
    title = payload.title.strip() or (
        payload.dataset.file_name if payload.dataset else "Untitled Study"
    )
    now = datetime.now(timezone.utc)
    rec = StudyRecord(
        title=title[:240],
        dataset_file_name=payload.dataset.file_name if payload.dataset else "",
        study_design=payload.preferences.study_design,
        dataset_json=_strip_raw_preview_rows(payload.dataset),
        objectives_json=payload.objectives.model_dump_json(),
        protocol_json=payload.protocol.model_dump_json(),
        preferences_json=payload.preferences.model_dump_json(),
        options_json=payload.options.model_dump_json(),
        code_result_json=(
            payload.code_result.model_dump_json() if payload.code_result else None
        ),
        created_at=now,
        updated_at=now,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _record_to_detail(rec)


def update_study(db: Session, study_id: str, payload: StudySaveRequest) -> StudyDetail | None:
    rec = db.get(StudyRecord, study_id)
    if not rec:
        return None
    rec.title = (payload.title.strip() or rec.title)[:240]
    rec.dataset_file_name = payload.dataset.file_name if payload.dataset else rec.dataset_file_name
    rec.study_design = payload.preferences.study_design
    rec.dataset_json = _strip_raw_preview_rows(payload.dataset)
    rec.objectives_json = payload.objectives.model_dump_json()
    rec.protocol_json = payload.protocol.model_dump_json()
    rec.preferences_json = payload.preferences.model_dump_json()
    rec.options_json = payload.options.model_dump_json()
    rec.code_result_json = (
        payload.code_result.model_dump_json() if payload.code_result else None
    )
    rec.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(rec)
    return _record_to_detail(rec)


def delete_study(db: Session, study_id: str) -> bool:
    rec = db.get(StudyRecord, study_id)
    if not rec:
        return False
    db.delete(rec)
    db.commit()
    return True
