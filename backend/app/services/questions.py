from __future__ import annotations

from app.models import FollowUpQuestion, FollowUpRequest, FollowUpResponse


def build_follow_up_questions(req: FollowUpRequest) -> FollowUpResponse:
    """
    Generate context-aware methodological follow-up questions from the dataset
    profile, research objectives, and optional protocol.

    Note: This deterministic engine is designed so an LLM provider can be
    plugged in seamlessly using the same FollowUpRequest -> FollowUpResponse contract.
    """
    vars_active = [v for v in req.dataset.variables if v.include]
    deps = [v for v in vars_active if v.role == "dependent"]
    inds = [v for v in vars_active if v.role == "independent"]
    covs = [v for v in vars_active if v.role == "covariate"]
    time_vars = [v for v in vars_active if v.role == "time_var"]
    cluster_vars = [v for v in vars_active if v.role == "id_cluster"]

    flags: list[str] = []
    questions: list[FollowUpQuestion] = []

    missing_vars = [v for v in vars_active if v.missing_pct > 0]
    high_missing = [v for v in vars_active if v.missing_pct >= 5.0]
    if missing_vars:
        flags.append(f"{len(missing_vars)} active variable(s) have missing values")

    # Q1: Study Design
    recommended_design = "cross_sectional"
    if time_vars:
        recommended_design = "survival"
        flags.append(f"Time variable detected ({time_vars[0].name})")
    elif cluster_vars and "longitudinal" in (req.protocol.text or "").lower():
        recommended_design = "longitudinal_clustered"

    questions.append(
        FollowUpQuestion(
            id="study_design",
            category="Study Design",
            question="Confirm your study design and whether observations are independent or clustered/paired.",
            rationale="Determines whether to use standard GLM, paired tests, mixed-effects (lme4), or Cox survival modeling.",
            options=[
                "Cross-Sectional",
                "Randomized Trial (RCT)",
                "Cohort Study",
                "Case-Control",
                "Longitudinal / Clustered",
                "Survival / Time-to-Event",
            ],
            recommended=recommended_design,
        )
    )

    # Q2: Missing Data
    if missing_vars:
        var_preview = ", ".join(f"{v.name} ({v.missing_pct}%)" for v in missing_vars[:4])
        questions.append(
            FollowUpQuestion(
                id="missing_strategy",
                category="Data Management",
                question=f"Missing data detected in {var_preview}. Which missing-data strategy should the R script implement?",
                rationale="Multiple imputation (MICE) reduces bias when missingness exceeds ~5% and data are MAR.",
                options=[
                    "Complete-case analysis (drop_na)",
                    "Multiple Imputation (mice + Rubin's rules)",
                    "Single Median/Mode Imputation",
                ],
                recommended="mice" if high_missing else "complete_case",
            )
        )

    # Q3: Distributional assumptions
    cont_outcomes = [v for v in deps if v.scale in {"continuous", "count"}]
    if cont_outcomes or any(v.scale == "continuous" for v in inds):
        questions.append(
            FollowUpQuestion(
                id="normality_policy",
                category="Inferential Testing",
                question="Should bivariate tests automatically branch between parametric and non-parametric tests using Shapiro-Wilk?",
                rationale="Auto-branching guards against skewed distributions while preserving power when normality holds.",
                options=[
                    "Auto-select via Shapiro-Wilk (Recommended)",
                    "Strictly Parametric (Welch's t, ANOVA, Pearson)",
                    "Strictly Non-Parametric (Mann-Whitney, Kruskal-Wallis, Spearman)",
                ],
                recommended="auto",
            )
        )

    # Q4: Multiple testing
    pair_count = len(deps) * len(inds)
    if pair_count >= 3:
        flags.append(f"{pair_count} bivariate predictor-outcome pairs planned")
        questions.append(
            FollowUpQuestion(
                id="multiplicity",
                category="Multiplicity Control",
                question=f"With {pair_count} bivariate hypothesis tests, would you like to adjust p-values for multiple comparisons?",
                rationale="Benjamini-Hochberg (FDR) controls false discoveries without being overly conservative.",
                options=["None", "Benjamini-Hochberg (FDR)", "Bonferroni"],
                recommended="BH",
            )
        )

    # Q5: Multivariate confounder adjustment
    if deps and inds:
        questions.append(
            FollowUpQuestion(
                id="multivariate_strategy",
                category="Multivariate Modeling",
                question=f"How should predictors ({len(inds)}) and covariates ({len(covs)}) enter your multivariable model(s)?",
                rationale="Theory-driven adjustment avoids data-driven overfitting; stepwise AIC can be included as a sensitivity check.",
                options=[
                    "Theory-driven (all assigned predictors & covariates)",
                    "Bivariate screening (p < 0.20) + forced confounders",
                    "Include Stepwise AIC sensitivity model",
                ],
                recommended="theory_driven",
            )
        )

    return FollowUpResponse(questions=questions, detected_flags=flags)
