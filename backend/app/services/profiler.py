from __future__ import annotations

import io
import os
import re
import tempfile
from typing import Any

import numpy as np
import pandas as pd
import pyreadstat

from app.models import DatasetProfile, MeasurementScale, VariableProfile

SUPPORTED_FORMATS = {
    "csv",
    "tsv",
    "txt",
    "xlsx",
    "xls",
    "sav",
    "dta",
    "sas7bdat",
    "xpt",
    "parquet",
    "json",
}

PII_PATTERN = re.compile(
    r"(^|_)(name|first_?name|last_?name|email|phone|ssn|mrn|dob|birth_?date|address|zip|postal)(_|$)",
    re.IGNORECASE,
)


def to_snake_case(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", str(name or "var").strip()).strip("_").lower()
    return cleaned or "var"


def detect_format(file_name: str) -> str:
    ext = os.path.splitext(file_name or "")[1].lstrip(".").lower()
    return ext if ext in SUPPORTED_FORMATS else "csv"


def _safe_value(val: Any) -> Any:
    if val is None:
        return ""
    if isinstance(val, (float, np.floating)):
        if np.isnan(val) or np.isinf(val):
            return ""
        return round(float(val), 4)
    if isinstance(val, (np.integer,)):
        return int(val)
    if isinstance(val, pd.Timestamp):
        return val.isoformat()
    return str(val)


def _infer_scale_and_summary(
    series: pd.Series, col_name: str, row_count: int, value_labels: dict[str, str]
) -> tuple[MeasurementScale, str, list[str]]:
    non_null = series.dropna()
    n_valid = len(non_null)
    unique_vals = non_null.unique()
    unique_count = len(unique_vals)

    if n_valid == 0:
        return "nominal", "All values missing", []

    # Check ID column
    if unique_count == row_count and row_count > 10 and re.search(
        r"(id|code|key|uuid)$", col_name, re.IGNORECASE
    ):
        return "id", f"Unique IDs ({unique_count})", []

    # Datetime check
    if pd.api.types.is_datetime64_any_dtype(series):
        return (
            "date",
            f"{non_null.min().date()} to {non_null.max().date()}",
            [],
        )

    # Boolean or 2-level binary
    if pd.api.types.is_bool_dtype(series) or unique_count == 2:
        counts = non_null.astype(str).value_counts()
        levels = [str(k) for k in counts.index.tolist()]
        parts = [
            f"{value_labels.get(lv, lv)} ({round((counts[lv] / n_valid) * 100)}%)"
            for lv in levels[:2]
        ]
        return "binary", ", ".join(parts), levels

    # Numeric columns (unless labeled categorical from SPSS/Stata with <= 10 levels)
    if pd.api.types.is_numeric_dtype(series):
        if value_labels and unique_count <= 10:
            levels = [str(v) for v in sorted(unique_vals.tolist())]
            labeled = [value_labels.get(lv, lv) for lv in levels[:4]]
            suffix = "..." if len(levels) > 4 else ""
            return "nominal", f"{unique_count} labeled levels: {', '.join(labeled)}{suffix}", levels

        num = pd.to_numeric(non_null, errors="coerce").dropna()
        mean_v = float(num.mean())
        sd_v = float(num.std(ddof=1)) if len(num) > 1 else 0.0
        med_v = float(num.median())
        q25 = float(num.quantile(0.25))
        q75 = float(num.quantile(0.75))
        is_int = bool(np.all(np.isclose(num, np.round(num))))

        if is_int and unique_count <= 6 and float(num.min()) >= 0:
            levels = [str(int(v)) for v in sorted(num.unique().tolist())]
            return "ordinal", f"Levels: {', '.join(levels)}", levels

        if is_int and float(num.min()) >= 0 and re.search(
            r"(count|num|visits|episodes|events|days|admissions)", col_name, re.IGNORECASE
        ):
            return (
                "count",
                f"Median {med_v:.1f} (IQR {q25:.1f}-{q75:.1f}), Mean {mean_v:.1f}",
                [],
            )

        return (
            "continuous",
            f"Mean {mean_v:.2f} (SD {sd_v:.2f}) | Med {med_v:.2f} ({q25:.2f}-{q75:.2f})",
            [],
        )

    # Check string dates
    sample_str = non_null.astype(str).head(25)
    if sample_str.str.match(r"^\d{4}-\d{2}-\d{2}").all():
        return "date", f"ISO Date ({unique_count} unique)", []

    # Categorical / string
    counts = non_null.astype(str).value_counts()
    levels = [str(k) for k in counts.index.tolist()[:15]]
    preview = ", ".join(levels[:3]) + ("..." if unique_count > 3 else "")
    return "nominal", f"{unique_count} categories: {preview}", levels


def parse_and_profile_dataset(
    file_bytes: bytes, file_name: str, sheet_name: str | None = None
) -> DatasetProfile:
    fmt = detect_format(file_name)
    warnings: list[str] = []
    sheet_names: list[str] = []
    selected_sheet: str = ""
    column_labels: dict[str, str] = {}
    variable_value_labels: dict[str, dict[str, str]] = {}

    if fmt in {"csv", "tsv", "txt"}:
        sep = "\t" if fmt in {"tsv", "txt"} else None
        df = pd.read_csv(
            io.BytesIO(file_bytes),
            sep=sep,
            engine="python" if sep is None else "c",
        )
    elif fmt in {"xlsx", "xls"}:
        excel = pd.ExcelFile(io.BytesIO(file_bytes))
        sheet_names = [str(s) for s in excel.sheet_names]
        target_sheet = sheet_name if sheet_name in sheet_names else sheet_names[0]
        selected_sheet = target_sheet
        df = pd.read_excel(excel, sheet_name=target_sheet)
    elif fmt in {"sav", "dta", "sas7bdat", "xpt"}:
        suffix = f".{fmt}"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name
        try:
            if fmt == "sav":
                df, meta = pyreadstat.read_sav(tmp_path)
            elif fmt == "dta":
                df, meta = pyreadstat.read_dta(tmp_path)
            elif fmt == "sas7bdat":
                df, meta = pyreadstat.read_sas7bdat(tmp_path)
            else:
                df, meta = pyreadstat.read_xport(tmp_path)

            if meta.column_names_to_labels:
                column_labels = {
                    str(k): str(v or "") for k, v in meta.column_names_to_labels.items()
                }
            if meta.variable_value_labels:
                variable_value_labels = {
                    str(col): {str(k): str(v) for k, v in mapping.items()}
                    for col, mapping in meta.variable_value_labels.items()
                }
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
    elif fmt == "parquet":
        df = pd.read_parquet(io.BytesIO(file_bytes))
    elif fmt == "json":
        df = pd.read_json(io.BytesIO(file_bytes))
    else:
        raise ValueError(f"Unsupported file format: .{fmt}")

    row_count, col_count = df.shape
    variables: list[VariableProfile] = []

    for col in df.columns:
        col_str = str(col)
        series = df[col]
        missing_count = int(series.isna().sum())
        missing_pct = round((missing_count / row_count) * 100, 1) if row_count > 0 else 0.0
        unique_count = int(series.nunique(dropna=True))
        val_labels = variable_value_labels.get(col_str, {})
        scale, summary, levels = _infer_scale_and_summary(
            series, col_str, row_count, val_labels
        )
        pii = bool(PII_PATTERN.search(col_str))
        if pii:
            warnings.append(
                f"Column '{col_str}' may contain PII/PHI. Consider excluding it before analysis."
            )

        variables.append(
            VariableProfile(
                name=col_str,
                clean_name=to_snake_case(col_str),
                label=column_labels.get(col_str, ""),
                scale=scale,
                role="id_cluster" if scale == "id" else "unused",
                missing_count=missing_count,
                missing_pct=missing_pct,
                unique_count=unique_count,
                summary=summary,
                levels=levels,
                value_labels=val_labels,
                include=not pii,
                ref_level=levels[0] if levels else "",
                pii_warning=pii,
            )
        )

    preview_df = df.head(5)
    preview_rows = [
        {str(k): _safe_value(v) for k, v in row.items()}
        for row in preview_df.to_dict(orient="records")
    ]

    return DatasetProfile(
        file_name=file_name,
        format=fmt,
        row_count=row_count,
        column_count=col_count,
        variables=variables,
        preview_rows=preview_rows,
        sheet_names=sheet_names,
        selected_sheet=selected_sheet,
        warnings=warnings,
    )
