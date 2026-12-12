from __future__ import annotations

from app.models import (
    AnalysisPreferences,
    BivariateDecision,
    GenerateCodeRequest,
    GenerateCodeResponse,
    ModelDecision,
    VariableProfile,
)

FORMAT_IMPORTERS: dict[str, tuple[str, str]] = {
    "csv": ("readr", 'readr::read_csv("{file}", show_col_types = FALSE)'),
    "tsv": ("readr", 'readr::read_tsv("{file}", show_col_types = FALSE)'),
    "txt": ("readr", 'readr::read_tsv("{file}", show_col_types = FALSE)'),
    "xlsx": ("readxl", 'readxl::read_excel("{file}", sheet = 1)'),
    "xls": ("readxl", 'readxl::read_excel("{file}", sheet = 1)'),
    "sav": ("haven", 'haven::read_sav("{file}") |> haven::as_factor()'),
    "dta": ("haven", 'haven::read_dta("{file}") |> haven::as_factor()'),
    "sas7bdat": ("haven", 'haven::read_sas("{file}")'),
    "xpt": ("haven", 'haven::read_xpt("{file}")'),
    "rds": ("base", 'readRDS("{file}")'),
    "parquet": ("arrow", 'arrow::read_parquet("{file}")'),
    "json": ("jsonlite", 'jsonlite::fromJSON("{file}", flatten = TRUE) |> tibble::as_tibble()'),
}


def _vname(v: VariableProfile, clean: bool) -> str:
    return v.clean_name if clean else v.name


def _decide_bivariate(
    dep: VariableProfile, ind: VariableProfile, prefs: AnalysisPreferences
) -> tuple[str, str, str]:
    y, x = dep.scale, ind.scale
    paired = prefs.is_paired
    policy = prefs.normality_policy

    if y in {"continuous", "count"} and x == "binary":
        if paired:
            lbl = "Wilcoxon signed-rank" if policy == "nonparametric" else "Paired t-test / Wilcoxon signed-rank"
            return "cont_bin_paired", lbl, "rstatix::cohens_d(..., paired = TRUE)"
        lbl = (
            "Mann-Whitney U test"
            if policy == "nonparametric"
            else ("Welch's two-sample t-test" if policy == "parametric" else "Welch's t-test or Mann-Whitney U (auto)")
        )
        return "cont_bin", lbl, "Cohen's d / rank-biserial r"

    if y in {"continuous", "count"} and x in {"nominal", "ordinal"}:
        lbl = (
            "Kruskal-Wallis + Dunn post-hoc"
            if policy == "nonparametric"
            else ("One-way ANOVA + Tukey HSD" if policy == "parametric" else "One-way ANOVA / Kruskal-Wallis + post-hoc")
        )
        return "cont_multi", lbl, "Eta-squared / epsilon-squared"

    if y in {"continuous", "count"} and x in {"continuous", "count"}:
        lbl = (
            "Spearman rank correlation"
            if policy == "nonparametric"
            else ("Pearson correlation" if policy == "parametric" else "Pearson / Spearman correlation")
        )
        return "cont_cont", lbl, "r / rho (95% CI)"

    if y in {"binary", "nominal", "ordinal"} and x in {"binary", "nominal", "ordinal"}:
        if paired and y == "binary" and x == "binary":
            return "cat_cat_paired", "McNemar's test (paired binary)", "Odds Ratio"
        return "cat_cat", "Chi-square test (Fisher's exact if expected < 5)", "Cramer's V"

    if y in {"binary", "nominal", "ordinal"} and x in {"continuous", "count"}:
        lbl = "Mann-Whitney U / Welch's t-test (by outcome)" if y == "binary" else "Kruskal-Wallis / ANOVA (by outcome)"
        return "cat_cont", lbl, "Cohen's d / Eta-squared"

    return "other", "Exploratory summary", "N/A"


def _decide_multivariate(
    dep: VariableProfile,
    prefs: AnalysisPreferences,
    cluster_var: VariableProfile | None,
    time_var: VariableProfile | None,
) -> dict[str, str | bool]:
    if prefs.study_design == "survival" and time_var:
        return {
            "name": "Cox Proportional Hazards Regression",
            "pkg": "survival",
            "fn": "coxph",
            "exp": True,
            "metric": "Hazard Ratios (HR)",
            "diag": "survival::cox.zph() & concordance",
        }
    if prefs.study_design == "longitudinal_clustered" and cluster_var:
        if dep.scale == "binary":
            return {
                "name": "Mixed-Effects Logistic Regression (GLMM)",
                "pkg": "lme4",
                "fn": "glmer",
                "exp": True,
                "metric": "Adjusted Odds Ratios (aOR)",
                "diag": "performance::icc() & check_model()",
            }
        return {
            "name": "Linear Mixed-Effects Model (LMM)",
            "pkg": "lme4",
            "fn": "lmer",
            "exp": False,
            "metric": "Adjusted Beta Coefficients",
            "diag": "performance::icc() & check_model()",
        }
    if dep.scale == "binary":
        return {
            "name": "Multivariable Logistic Regression",
            "pkg": "stats",
            "fn": "glm_binomial",
            "exp": True,
            "metric": "Adjusted Odds Ratios (aOR)",
            "diag": "car::vif(), pROC::roc() AUC",
        }
    if dep.scale == "count":
        return {
            "name": "Negative Binomial Regression",
            "pkg": "MASS",
            "fn": "glm_nb",
            "exp": True,
            "metric": "Incidence Rate Ratios (IRR)",
            "diag": "performance::check_overdispersion() & car::vif()",
        }
    if dep.scale == "ordinal":
        return {
            "name": "Ordinal Logistic Regression (Proportional Odds)",
            "pkg": "MASS",
            "fn": "polr",
            "exp": True,
            "metric": "Cumulative Odds Ratios",
            "diag": "Proportional odds assumption check",
        }
    if dep.scale == "nominal":
        return {
            "name": "Multinomial Logistic Regression",
            "pkg": "nnet",
            "fn": "multinom",
            "exp": True,
            "metric": "Relative Risk Ratios (RRR)",
            "diag": "Multicollinearity & model fit",
        }
    return {
        "name": "Multiple Linear Regression (OLS)",
        "pkg": "stats",
        "fn": "lm",
        "exp": False,
        "metric": "Adjusted Beta Coefficients",
        "diag": "car::vif(), performance::check_model()",
    }


def generate_r_suite(req: GenerateCodeRequest) -> GenerateCodeResponse:
    ds = req.dataset
    prefs = req.preferences
    opts = req.options
    clean = prefs.clean_names

    active = [v for v in ds.variables if v.include and v.role != "unused"]
    deps = [v for v in active if v.role == "dependent"]
    inds = [v for v in active if v.role == "independent"]
    covs = [v for v in active if v.role == "covariate"]
    cluster_var = next((v for v in active if v.role == "id_cluster"), None)
    time_var = next((v for v in active if v.role == "time_var"), None)

    # Header comments
    header_lines = [
        "# ==============================================================================",
        "# QUANTITATIVE RESEARCH ANALYSIS SCRIPT — Generated by QuantR Studio",
        f"# Dataset: {ds.file_name} ({ds.format.upper()}) | N = {ds.row_count}",
        f"# Study Design: {prefs.study_design.replace('_', ' ')} | Alpha: {prefs.alpha}",
        "# ==============================================================================",
    ]
    if req.objectives.general.strip():
        header_lines.append(f"# General Objective: {' '.join(req.objectives.general.split())}")
    specs = [s.strip() for s in req.objectives.specific if s.strip()]
    if specs:
        header_lines.append("# Specific Objectives:")
        for idx, s in enumerate(specs, 1):
            header_lines.append(f"#   SO{idx}: {' '.join(s.split())}")
    if req.protocol.primary_hypothesis.strip():
        header_lines.append(f"# Primary Hypothesis: {' '.join(req.protocol.primary_hypothesis.split())}")

    # -------------------------------------------------------------------------
    # MODULE 1: DATABASE MANAGEMENT
    # -------------------------------------------------------------------------
    imp_pkg, imp_call = FORMAT_IMPORTERS.get(ds.format, FORMAT_IMPORTERS["csv"])
    file_arg = ds.file_name or "dataset.csv"
    if ds.format in {"xlsx", "xls"} and ds.selected_sheet:
        safe_sheet = ds.selected_sheet.replace('"', '\\"')
        rendered_import = f'readxl::read_excel("{file_arg}", sheet = "{safe_sheet}")'
    else:
        rendered_import = imp_call.format(file=file_arg)

    m1_pkgs = ["tidyverse", "janitor", "naniar"]
    if imp_pkg != "base" and imp_pkg not in m1_pkgs:
        m1_pkgs.append(imp_pkg)
    if prefs.missing_strategy == "mice":
        m1_pkgs.append("mice")
    if any(v.scale == "date" for v in active):
        m1_pkgs.append("lubridate")

    m1 = [
        "# ------------------------------------------------------------------------------",
        "# MODULE 1: DATABASE IMPORT & DATA MANAGEMENT",
        "# ------------------------------------------------------------------------------",
        f"# install.packages(c({', '.join(f'\"{p}\"' for p in m1_pkgs)}))",
        "",
        *[f"library({p})" for p in m1_pkgs],
        "",
        "set.seed(2026)",
        "",
        f"# 1.1 Import dataset ({ds.format.upper()})",
        f"raw_df <- {rendered_import}",
        "glimpse(raw_df)",
        "naniar::miss_var_summary(raw_df)",
        "",
        "# 1.2 Standardize names, enforce types, and set reference categories",
        f"df <- raw_df{' |>' + chr(10) + '  janitor::clean_names()' if clean else ''}",
    ]

    mutate_exprs: list[str] = []
    for v in active:
        vn = _vname(v, clean)
        if v.scale in {"continuous", "count"}:
            mutate_exprs.append(f"    {vn} = as.numeric({vn})")
        elif v.scale == "ordinal" and v.levels:
            lvls = ", ".join(f'"{lv}"' for lv in v.levels)
            mutate_exprs.append(f"    {vn} = factor({vn}, levels = c({lvls}), ordered = TRUE)")
        elif v.scale in {"binary", "nominal", "ordinal"}:
            if v.ref_level:
                mutate_exprs.append(f'    {vn} = forcats::fct_relevel(as.factor({vn}), "{v.ref_level}")')
            else:
                mutate_exprs.append(f"    {vn} = as.factor({vn})")
        elif v.scale == "date":
            mutate_exprs.append(f"    {vn} = lubridate::ymd({vn})")

    if mutate_exprs:
        m1.append("  |> dplyr::mutate(")
        m1.append(",\n".join(mutate_exprs))
        m1.append("  )")

    transforms = [t for t in prefs.transformations if t.target.strip() and t.expression.strip()]
    if transforms:
        m1.append("")
        m1.append("# 1.3 User-defined derived variables & recoding rules")
        m1.append("df <- df |>")
        m1.append("  dplyr::mutate(")
        m1.append(",\n".join(f"    {t.target.strip()} = {t.expression.strip()}" for t in transforms))
        m1.append("  )")

    if req.protocol.inclusion_criteria.strip():
        m1.append("")
        m1.append("# 1.4 Apply Study Protocol inclusion / exclusion criteria")
        m1.append(f"df <- df |> dplyr::filter({req.protocol.inclusion_criteria.strip()})")

    analytic_cols = [_vname(v, clean) for v in (deps + inds + covs + ([time_var] if time_var else []))]
    col_list = ", ".join(analytic_cols) if analytic_cols else "everything()"
    m1.append("")
    if prefs.missing_strategy == "mice":
        m1.append("# 1.5 Missing data: Multiple Imputation (MICE)")
        m1.append(f"mice_df <- df |> dplyr::select({col_list})")
        m1.append("imp <- mice::mice(mice_df, m = 20, maxit = 10, seed = 2026, printFlag = FALSE)")
        m1.append("df_complete <- mice::complete(imp, 1)")
    elif prefs.missing_strategy == "median_mode":
        m1.append("# 1.5 Missing data: Median (numeric) & Mode (categorical) imputation")
        m1.append("mode_val <- function(x) { ux <- na.omit(x); ux[which.max(tabulate(match(x, ux)))] }")
        m1.append("df_complete <- df |>")
        m1.append("  dplyr::mutate(")
        m1.append("    dplyr::across(where(is.numeric), ~ tidyr::replace_na(.x, median(.x, na.rm = TRUE))),")
        m1.append("    dplyr::across(where(is.factor),  ~ forcats::fct_explicit_na(.x, na_level = as.character(mode_val(.x))))")
        m1.append("  )")
    else:
        m1.append("# 1.5 Missing data: Complete-case analysis")
        m1.append(f"df_complete <- df |> tidyr::drop_na({col_list})")
    m1.append('cat("Analytic sample size N =", nrow(df_complete), "\\n")')
    management_r = "\n".join(m1)

    # -------------------------------------------------------------------------
    # MODULE 2: UNIVARIATE DESCRIPTIVES
    # -------------------------------------------------------------------------
    all_desc = deps + inds + covs
    num_desc = [v for v in all_desc if v.scale in {"continuous", "count"}]
    cat_desc = [v for v in all_desc if v.scale in {"binary", "nominal", "ordinal"}]
    theme_fn = "theme_minimal(base_size = 12)" if opts.theme_minimal else "theme_classic(base_size = 12)"

    m2 = [
        "# ------------------------------------------------------------------------------",
        "# MODULE 2: UNIVARIATE DESCRIPTIVE STATISTICS",
        "# ------------------------------------------------------------------------------",
        "library(tidyverse)",
        "library(gtsummary)",
        "library(rstatix)",
        "",
        f"table1_vars <- c({', '.join(f'\"{_vname(v, clean)}\"' for v in all_desc) or '\"...\"'})",
        "",
        "tbl_univariate <- df |>",
        "  dplyr::select(dplyr::all_of(table1_vars)) |>",
        "  gtsummary::tbl_summary(",
        "    statistic = list(",
        '      all_continuous()  ~ "{mean} ({sd}) | Med: {median} ({p25}, {p75})",',
        '      all_categorical() ~ "{n} ({p}%)"',
        "    ),",
        '    missing_text = "Missing"',
        "  ) |>",
        "  gtsummary::bold_labels()",
        "tbl_univariate",
    ]

    if num_desc:
        m2.extend([
            "",
            "# 2.2 Normality & distribution diagnostics (Shapiro-Wilk)",
            f"cont_vars <- c({', '.join(f'\"{_vname(v, clean)}\"' for v in num_desc)})",
            "normality_tbl <- purrr::map_dfr(cont_vars, function(v) {",
            "  x <- na.omit(df[[v]])",
            "  sw_p <- if (length(x) >= 3 && length(x) <= 5000) shapiro.test(x)$p.value else NA_real_",
            "  tibble::tibble(variable = v, n = length(x), mean = mean(x), sd = sd(x),",
            f'                 median = median(x), iqr = IQR(x), shapiro_p = sw_p,',
            f'                 suggested = dplyr::if_else(!is.na(sw_p) & sw_p >= {prefs.alpha}, "Mean (SD)", "Median (IQR)"))',
            "})",
            "print(normality_tbl)",
        ])

    if cat_desc:
        m2.extend([
            "",
            "# 2.3 Categorical frequency distributions",
            f"cat_vars <- c({', '.join(f'\"{_vname(v, clean)}\"' for v in cat_desc)})",
            "purrr::walk(cat_vars, ~ print(janitor::tabyl(df, !!rlang::sym(.x)) |> janitor::adorn_pct_formatting()))",
        ])

    if opts.include_plots and num_desc:
        m2.extend([
            "",
            "# 2.4 Univariate distribution plots",
            "df |>",
            "  dplyr::select(dplyr::all_of(cont_vars)) |>",
            '  tidyr::pivot_longer(everything(), names_to = "variable", values_to = "value") |>',
            "  ggplot2::ggplot(ggplot2::aes(x = value)) +",
            '  ggplot2::geom_histogram(ggplot2::aes(y = ggplot2::after_stat(density)), bins = 25, fill = "#2563eb", alpha = 0.65) +',
            "  ggplot2::geom_density(linewidth = 0.8) +",
            '  ggplot2::facet_wrap(~ variable, scales = "free") +',
            f"  ggplot2::{theme_fn} +",
            '  ggplot2::labs(title = "Univariate Continuous Distributions", x = NULL, y = "Density")',
        ])
    univariate_r = "\n".join(m2)

    # -------------------------------------------------------------------------
    # MODULE 3: BIVARIATE & INFERENTIAL ANALYSES
    # -------------------------------------------------------------------------
    biv_decisions: list[BivariateDecision] = []
    m3 = [
        "# ------------------------------------------------------------------------------",
        "# MODULE 3: BIVARIATE ANALYSES & INFERENTIAL TESTS",
        "# ------------------------------------------------------------------------------",
        "library(tidyverse)",
        "library(rstatix)",
        "library(gtsummary)",
        "",
    ]

    if not deps or not inds:
        m3.append("# Assign at least 1 Dependent and 1 Independent variable to generate bivariate tests.")
    else:
        strata = next((v for v in inds if v.scale in {"binary", "nominal", "ordinal"}), None) or next(
            (v for v in deps if v.scale == "binary"), None
        )
        if strata:
            sv = _vname(strata, clean)
            others = [_vname(v, clean) for v in (deps + inds + covs) if _vname(v, clean) != sv]
            if others:
                m3.extend([
                    f"# 3.1 Stratified Bivariate Table (by {sv})",
                    "tbl_bivariate <- df |>",
                    f"  dplyr::select({sv}, {', '.join(others)}) |>",
                    f'  gtsummary::tbl_summary(by = {sv}, missing_text = "Missing") |>',
                    "  gtsummary::add_p() |>",
                ])
                if prefs.multiplicity != "none":
                    m3.append(f'  gtsummary::add_q(method = "{prefs.multiplicity}") |>')
                m3.extend([f"  gtsummary::bold_p(t = {prefs.alpha})", "tbl_bivariate", ""])

        m3.append("bivariate_pvals <- list()")
        m3.append("")
        pair_idx = 0
        for dep in deps:
            for ind in inds:
                pair_idx += 1
                y, x = _vname(dep, clean), _vname(ind, clean)
                kind, test_lbl, eff_lbl = _decide_bivariate(dep, ind, prefs)
                biv_decisions.append(
                    BivariateDecision(outcome=y, predictor=x, test_label=test_lbl, effect_size=eff_lbl)
                )
                key = f"{y}_by_{x}"
                m3.append(f"# Pair {pair_idx}: {y} ({dep.scale}) vs {x} ({ind.scale}) -> {test_lbl}")
                if kind == "cont_bin":
                    if prefs.normality_policy == "nonparametric":
                        m3.append(f"res_{pair_idx} <- rstatix::wilcox_test(df, {y} ~ {x})")
                        m3.append(f"eff_{pair_idx} <- rstatix::wilcox_effsize(df, {y} ~ {x})")
                    elif prefs.normality_policy == "parametric":
                        m3.append(f"res_{pair_idx} <- rstatix::t_test(df, {y} ~ {x}, var.equal = FALSE)")
                        m3.append(f"eff_{pair_idx} <- rstatix::cohens_d(df, {y} ~ {x}, var.equal = FALSE)")
                    else:
                        m3.append(f"norm_{pair_idx} <- df |> dplyr::group_by({x}) |> rstatix::shapiro_test({y})")
                        m3.append(f"if (all(norm_{pair_idx}$p >= {prefs.alpha}, na.rm = TRUE)) {{")
                        m3.append(f"  res_{pair_idx} <- rstatix::t_test(df, {y} ~ {x}, var.equal = FALSE)")
                        m3.append(f"  eff_{pair_idx} <- rstatix::cohens_d(df, {y} ~ {x}, var.equal = FALSE)")
                        m3.append("} else {")
                        m3.append(f"  res_{pair_idx} <- rstatix::wilcox_test(df, {y} ~ {x})")
                        m3.append(f"  eff_{pair_idx} <- rstatix::wilcox_effsize(df, {y} ~ {x})")
                        m3.append("}")
                    m3.append(f"print(res_{pair_idx}); print(eff_{pair_idx})")
                    m3.append(f'bivariate_pvals[["{key}"]] <- res_{pair_idx}$p[1]')
                elif kind == "cont_bin_paired":
                    fn = "rstatix::wilcox_test" if prefs.normality_policy == "nonparametric" else "rstatix::t_test"
                    m3.append(f"res_{pair_idx} <- {fn}(df, {y} ~ {x}, paired = TRUE)")
                    m3.append(f"print(res_{pair_idx})")
                    m3.append(f'bivariate_pvals[["{key}"]] <- res_{pair_idx}$p[1]')
                elif kind == "cont_multi":
                    if prefs.normality_policy == "nonparametric":
                        m3.append(f"res_{pair_idx} <- rstatix::kruskal_test(df, {y} ~ {x})")
                        m3.append(f'posthoc_{pair_idx} <- rstatix::dunn_test(df, {y} ~ {x}, p.adjust.method = "{prefs.multiplicity if prefs.multiplicity != "none" else "BH"}")')
                    else:
                        m3.append(f"res_{pair_idx} <- rstatix::anova_test(df, {y} ~ {x})")
                        m3.append(f"posthoc_{pair_idx} <- rstatix::tukey_hsd(df, {y} ~ {x})")
                    m3.append(f"print(res_{pair_idx}); print(posthoc_{pair_idx})")
                    m3.append(f'bivariate_pvals[["{key}"]] <- res_{pair_idx}$p[1]')
                elif kind == "cont_cont":
                    meth = "spearman" if prefs.normality_policy == "nonparametric" else "pearson"
                    m3.append(f'res_{pair_idx} <- stats::cor.test(df${x}, df${y}, method = "{meth}")')
                    m3.append(f"print(res_{pair_idx})")
                    m3.append(f'bivariate_pvals[["{key}"]] <- res_{pair_idx}$p.value')
                elif kind == "cat_cat_paired":
                    m3.append(f"res_{pair_idx} <- stats::mcnemar.test(table(df${x}, df${y}))")
                    m3.append(f"print(res_{pair_idx})")
                    m3.append(f'bivariate_pvals[["{key}"]] <- res_{pair_idx}$p.value')
                elif kind == "cat_cat":
                    m3.append(f"tab_{pair_idx} <- table(df${x}, df${y})")
                    m3.append(f"use_fisher_{pair_idx} <- any(suppressWarnings(stats::chisq.test(tab_{pair_idx})$expected) < 5)")
                    m3.append(f"res_{pair_idx} <- if (use_fisher_{pair_idx}) stats::fisher.test(tab_{pair_idx}) else stats::chisq.test(tab_{pair_idx})")
                    m3.append(f'print(res_{pair_idx}); cat("Cramer\'s V =", rstatix::cramer_v(tab_{pair_idx}), "\\n")')
                    m3.append(f'bivariate_pvals[["{key}"]] <- res_{pair_idx}$p.value')
                else:
                    fn = "rstatix::wilcox_test" if dep.scale == "binary" else "rstatix::kruskal_test"
                    m3.append(f"res_{pair_idx} <- {fn}(df, {x} ~ {y})")
                    m3.append(f"print(res_{pair_idx})")
                    m3.append(f'bivariate_pvals[["{key}"]] <- res_{pair_idx}$p[1]')
                m3.append("")

        if prefs.multiplicity != "none" and pair_idx > 1:
            m3.extend([
                f"# 3.3 Multiple-comparison adjustment ({prefs.multiplicity})",
                'p_summary <- tibble::enframe(unlist(bivariate_pvals), name = "pair", value = "p_raw") |>',
                f'  dplyr::mutate(p_adj = stats::p.adjust(p_raw, method = "{prefs.multiplicity}"), significant = p_adj < {prefs.alpha})',
                "print(p_summary)",
            ])
    bivariate_r = "\n".join(m3)

    # -------------------------------------------------------------------------
    # MODULE 4: MULTIVARIATE MODELING & DIAGNOSTICS
    # -------------------------------------------------------------------------
    mv_decisions: list[ModelDecision] = []
    if not deps or not inds:
        multivariate_r = "# Assign at least 1 Dependent and 1 Independent variable to generate multivariate models."
    else:
        mv_pkgs = ["tidyverse", "gtsummary", "broom", "car", "performance"]
        if opts.robust_se:
            mv_pkgs.extend(["sandwich", "lmtest"])
        chosen = []
        for dep in deps:
            info = _decide_multivariate(dep, prefs, cluster_var, time_var)
            pkg = str(info["pkg"])
            if pkg != "stats" and pkg not in mv_pkgs:
                mv_pkgs.append(pkg)
            if info["fn"] == "glm_binomial" and "pROC" not in mv_pkgs:
                mv_pkgs.append("pROC")
            chosen.append((dep, info))
            mv_decisions.append(
                ModelDecision(
                    outcome=_vname(dep, clean),
                    scale=dep.scale,
                    model_name=str(info["name"]),
                    metric=str(info["metric"]),
                    diagnostics=str(info["diag"]),
                )
            )

        pred_terms = [_vname(v, clean) for v in (inds + covs)]
        if opts.interaction_term and len(pred_terms) >= 2:
            rhs = f"{pred_terms[0]} * {pred_terms[1]}" + (
                " + " + " + ".join(pred_terms[2:]) if len(pred_terms) > 2 else ""
            )
        else:
            rhs = " + ".join(pred_terms)

        m4 = [
            "# ------------------------------------------------------------------------------",
            "# MODULE 4: MULTIVARIATE ANALYSIS SELECTION, MODELING & DIAGNOSTICS",
            "# ------------------------------------------------------------------------------",
            *[f"library({p})" for p in mv_pkgs],
            "",
        ]

        for idx, (dep, info) in enumerate(chosen, 1):
            y = _vname(dep, clean)
            mod = f"fit_{idx}_{y}"
            fn = str(info["fn"])
            exp_flag = "TRUE" if info["exp"] else "FALSE"

            m4.append(f"# 4.{idx} Outcome: {y} ({dep.scale}) -> {info['name']}")
            m4.append(f"# Metric: {info['metric']} | Diagnostics: {info['diag']}")

            if fn == "coxph" and time_var:
                m4.append(f"{mod} <- survival::coxph(survival::Surv({_vname(time_var, clean)}, as.numeric({y}) == 2 | {y} == 1) ~ {rhs}, data = df_complete)")
                m4.append(f"print(survival::cox.zph({mod}))")
            elif fn == "lmer" and cluster_var:
                m4.append(f"{mod} <- lme4::lmer({y} ~ {rhs} + (1 | {_vname(cluster_var, clean)}), data = df_complete)")
                m4.append(f"performance::icc({mod})")
            elif fn == "glmer" and cluster_var:
                m4.append(f'{mod} <- lme4::glmer({y} ~ {rhs} + (1 | {_vname(cluster_var, clean)}), data = df_complete, family = binomial(link = "logit"))')
                m4.append(f"performance::icc({mod})")
            elif fn == "glm_binomial":
                m4.append(f'{mod} <- stats::glm({y} ~ {rhs}, data = df_complete, family = binomial(link = "logit"))')
                m4.append(f"roc_{idx} <- pROC::roc(df_complete${y}, stats::fitted({mod}), quiet = TRUE)")
                m4.append(f'cat("Model AUC =", round(pROC::auc(roc_{idx}), 3), "\\n")')
            elif fn == "glm_nb":
                m4.append(f"{mod} <- MASS::glm.nb({y} ~ {rhs}, data = df_complete)")
                m4.append(f"performance::check_overdispersion({mod})")
            elif fn == "polr":
                m4.append(f"{mod} <- MASS::polr({y} ~ {rhs}, data = df_complete, Hess = TRUE)")
            elif fn == "multinom":
                m4.append(f"{mod} <- nnet::multinom({y} ~ {rhs}, data = df_complete, trace = FALSE)")
            else:
                m4.append(f"{mod} <- stats::lm({y} ~ {rhs}, data = df_complete)")

            if prefs.multivariate_strategy == "stepwise_aic" and fn in {"lm", "glm_binomial", "glm_nb", "coxph"}:
                m4.append(f'{mod}_step <- MASS::stepAIC({mod}, direction = "both", trace = FALSE)')
                m4.append(f"summary({mod}_step)")

            if fn in {"lm", "glm_binomial", "glm_nb"} and len(pred_terms) >= 2:
                m4.append(f"print(car::vif({mod}))")

            if opts.robust_se and fn in {"lm", "glm_binomial"}:
                m4.append(f'print(lmtest::coeftest({mod}, vcov = sandwich::vcovHC({mod}, type = "HC3")))')

            m4.extend([
                f"tbl_{mod} <- gtsummary::tbl_regression({mod}, exponentiate = {exp_flag}) |>",
                f"  gtsummary::bold_p(t = {prefs.alpha}) |>",
                "  gtsummary::bold_labels()",
                f"tbl_{mod}",
            ])

            if opts.include_plots and fn in {"lm", "glm_binomial", "coxph"}:
                ref_line = "1" if info["exp"] else "0"
                m4.extend([
                    f"broom::tidy({mod}, conf.int = TRUE, exponentiate = {exp_flag}) |>",
                    '  dplyr::filter(term != "(Intercept)") |>',
                    "  ggplot2::ggplot(ggplot2::aes(x = estimate, y = reorder(term, estimate))) +",
                    f'  ggplot2::geom_vline(xintercept = {ref_line}, linetype = "dashed", color = "gray50") +',
                    "  ggplot2::geom_errorbarh(ggplot2::aes(xmin = conf.low, xmax = conf.high), height = 0.2) +",
                    '  ggplot2::geom_point(size = 2.6, color = "#2563eb") +',
                    f"  ggplot2::{theme_fn} +",
                    f'  ggplot2::labs(title = "Multivariable Model: {y}", x = "{info["metric"]} (95% CI)", y = NULL)',
                ])
            m4.append("")

        m4.append("sessionInfo()")
        multivariate_r = "\n".join(m4)

    full_script_r = "\n\n".join(
        ["\n".join(header_lines), management_r, univariate_r, bivariate_r, multivariate_r]
    )

    quarto_qmd = "\n".join([
        "---",
        'title: "Quantitative Analysis Report"',
        f'subtitle: "{(req.objectives.general or "Generated by QuantR Studio").replace(chr(34), chr(39))}"',
        "format: html",
        "execute:",
        "  echo: true",
        "  warning: false",
        "  message: false",
        "---",
        "",
        "## Research Objectives",
        f"**General Objective:** {req.objectives.general or 'N/A'}",
        "",
        *[f"- **SO{i}:** {s}" for i, s in enumerate(specs, 1)],
        "",
        "## 1. Database Management",
        "```{r}",
        management_r,
        "```",
        "",
        "## 2. Univariate Descriptive Statistics",
        "```{r}",
        univariate_r,
        "```",
        "",
        "## 3. Bivariate & Inferential Analyses",
        "```{r}",
        bivariate_r,
        "```",
        "",
        "## 4. Multivariate Modeling & Diagnostics",
        "```{r}",
        multivariate_r,
        "```",
    ])

    return GenerateCodeResponse(
        management_r=management_r,
        univariate_r=univariate_r,
        bivariate_r=bivariate_r,
        multivariate_r=multivariate_r,
        full_script_r=full_script_r,
        quarto_qmd=quarto_qmd,
        bivariate_decisions=biv_decisions,
        multivariate_decisions=mv_decisions,
    )
