from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


MeasurementScale = Literal[
    "continuous", "binary", "nominal", "ordinal", "count", "date", "id"
]
VariableRole = Literal[
    "dependent", "independent", "covariate", "id_cluster", "time_var", "unused"
]
StudyDesign = Literal[
    "cross_sectional",
    "rct",
    "cohort",
    "case_control",
    "longitudinal_clustered",
    "survival",
]
MissingStrategy = Literal["complete_case", "mice", "median_mode"]
NormalityPolicy = Literal["auto", "parametric", "nonparametric"]
MultiplicityMethod = Literal["none", "BH", "bonferroni"]
MultivariateStrategy = Literal["theory_driven", "bivariate_screen", "stepwise_aic"]


class VariableProfile(BaseModel):
    name: str
    clean_name: str
    label: str = ""
    scale: MeasurementScale = "nominal"
    role: VariableRole = "unused"
    missing_count: int = 0
    missing_pct: float = 0.0
    unique_count: int = 0
    summary: str = ""
    levels: list[str] = Field(default_factory=list)
    value_labels: dict[str, str] = Field(default_factory=dict)
    include: bool = True
    ref_level: str = ""
    pii_warning: bool = False


class DatasetProfile(BaseModel):
    file_name: str
    format: str
    row_count: int
    column_count: int
    variables: list[VariableProfile]
    preview_rows: list[dict[str, Any]] = Field(default_factory=list)
    sheet_names: list[str] = Field(default_factory=list)
    selected_sheet: str = ""
    warnings: list[str] = Field(default_factory=list)


class ProtocolExtract(BaseModel):
    file_name: str
    format: str
    char_count: int
    text: str
    suggested_design: StudyDesign | None = None
    suggested_alpha: str | None = None
    suggested_inclusion: str = ""
    suggested_hypothesis: str = ""


class TransformationRule(BaseModel):
    target: str
    expression: str


class ObjectivesInput(BaseModel):
    general: str = ""
    specific: list[str] = Field(default_factory=list)


class ProtocolInput(BaseModel):
    file_name: str = ""
    text: str = ""
    inclusion_criteria: str = ""
    primary_hypothesis: str = ""


class AnalysisPreferences(BaseModel):
    study_design: StudyDesign = "cross_sectional"
    is_paired: bool = False
    missing_strategy: MissingStrategy = "complete_case"
    normality_policy: NormalityPolicy = "auto"
    alpha: str = "0.05"
    multiplicity: MultiplicityMethod = "none"
    multivariate_strategy: MultivariateStrategy = "theory_driven"
    clean_names: bool = True
    transformations: list[TransformationRule] = Field(default_factory=list)


class CodeOptions(BaseModel):
    robust_se: bool = False
    interaction_term: bool = False
    theme_minimal: bool = True
    include_plots: bool = True


class FollowUpQuestion(BaseModel):
    id: str
    category: str
    question: str
    rationale: str
    options: list[str] = Field(default_factory=list)
    recommended: str = ""


class FollowUpRequest(BaseModel):
    dataset: DatasetProfile
    objectives: ObjectivesInput = Field(default_factory=ObjectivesInput)
    protocol: ProtocolInput = Field(default_factory=ProtocolInput)
    model: str | None = None


class FollowUpResponse(BaseModel):
    questions: list[FollowUpQuestion]
    detected_flags: list[str] = Field(default_factory=list)


class GenerateCodeRequest(BaseModel):
    dataset: DatasetProfile
    objectives: ObjectivesInput = Field(default_factory=ObjectivesInput)
    protocol: ProtocolInput = Field(default_factory=ProtocolInput)
    preferences: AnalysisPreferences = Field(default_factory=AnalysisPreferences)
    options: CodeOptions = Field(default_factory=CodeOptions)


class ModelDecision(BaseModel):
    outcome: str
    scale: str
    model_name: str
    metric: str
    diagnostics: str


class BivariateDecision(BaseModel):
    outcome: str
    predictor: str
    test_label: str
    effect_size: str


class GenerateCodeResponse(BaseModel):
    management_r: str
    univariate_r: str
    bivariate_r: str
    multivariate_r: str
    full_script_r: str
    quarto_qmd: str
    bivariate_decisions: list[BivariateDecision]
    multivariate_decisions: list[ModelDecision]


class RWorkerStatus(BaseModel):
    docker_available: bool
    image_ready: bool
    image_name: str
    message: str


class RVerifyResponse(BaseModel):
    status: Literal["passed", "failed", "timeout", "worker_unavailable"]
    ok: bool
    mode: Literal["syntax", "execute"]
    exit_code: int
    duration_ms: int
    stdout: str = ""
    stderr: str = ""
    error_summary: str = ""
    docker_image: str


class LLMStatus(BaseModel):
    provider: str = "gemini"
    configured: bool
    model: str
    available_models: list[str] = Field(default_factory=lambda: ["gemini-2.5-flash", "gemini-2.5-pro"])
    message: str


class RefineCodeRequest(BaseModel):
    script: str
    instruction: str
    dataset: DatasetProfile
    objectives: ObjectivesInput = Field(default_factory=ObjectivesInput)
    protocol: ProtocolInput = Field(default_factory=ProtocolInput)
    model: str | None = None


class RefineCodeResponse(BaseModel):
    updated_script: str
    explanation: str
    model: str


class AutoFixRequest(BaseModel):
    script: str
    stderr: str = ""
    error_summary: str = ""
    dataset: DatasetProfile
    model: str | None = None


class AutoFixResponse(BaseModel):
    fixed_script: str
    diagnosis: str
    model: str


class StudySaveRequest(BaseModel):
    title: str = "Untitled Study"
    dataset: DatasetProfile | None = None
    objectives: ObjectivesInput = Field(default_factory=ObjectivesInput)
    protocol: ProtocolInput = Field(default_factory=ProtocolInput)
    preferences: AnalysisPreferences = Field(default_factory=AnalysisPreferences)
    options: CodeOptions = Field(default_factory=CodeOptions)
    code_result: GenerateCodeResponse | None = None


class StudySummary(BaseModel):
    id: str
    title: str
    dataset_file_name: str = ""
    study_design: str = "cross_sectional"
    created_at: str
    updated_at: str


class StudyDetail(StudySummary):
    dataset: DatasetProfile | None = None
    objectives: ObjectivesInput = Field(default_factory=ObjectivesInput)
    protocol: ProtocolInput = Field(default_factory=ProtocolInput)
    preferences: AnalysisPreferences = Field(default_factory=AnalysisPreferences)
    options: CodeOptions = Field(default_factory=CodeOptions)
    code_result: GenerateCodeResponse | None = None



