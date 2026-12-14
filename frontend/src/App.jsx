import React, { useEffect, useState } from "react";

const STEPS = [
  { num: 1, title: "Dataset", hint: "Upload & profile" },
  { num: 2, title: "Objectives", hint: "Goals & protocol" },
  { num: 3, title: "Variables", hint: "Assign roles" },
  { num: 4, title: "Follow-Up Q&A", hint: "Method choices" },
  { num: 5, title: "R Code Studio", hint: "Review & export" },
];

const CODE_TABS = [
  { key: "management_r", label: "1. Data Management", file: "01_data_management.R" },
  { key: "univariate_r", label: "2. Univariate & Plots", file: "02_univariate_descriptives.R" },
  { key: "bivariate_r", label: "3. Bivariate & Plots", file: "03_bivariate_inferential.R" },
  { key: "multivariate_r", label: "4. Multivariate & Diagnostics", file: "04_multivariate_models.R" },
  { key: "full_script_r", label: "Full Script (.R)", file: "quantr_full_analysis.R" },
];

const SCALES = ["continuous", "binary", "nominal", "ordinal", "count", "date", "id"];

const ROLES = [
  { value: "dependent", label: "Dependent (Outcome)" },
  { value: "independent", label: "Independent (Predictor)" },
  { value: "covariate", label: "Covariate / Confounder" },
  { value: "id_cluster", label: "ID / Cluster" },
  { value: "time_var", label: "Time / Follow-up" },
  { value: "unused", label: "Exclude / Unused" },
];

const DESIGNS = [
  { value: "cross_sectional", label: "Cross-Sectional" },
  { value: "rct", label: "Randomized Trial (RCT)" },
  { value: "cohort", label: "Cohort Study" },
  { value: "case_control", label: "Case-Control" },
  { value: "longitudinal_clustered", label: "Longitudinal / Clustered" },
  { value: "survival", label: "Survival / Time-to-Event" },
];

const FORMAT_TAGS = [".csv", ".tsv", ".xlsx", ".sav (SPSS)", ".dta (Stata)", ".sas7bdat", ".parquet", ".json"];

export default function App() {
  const [step, setStep] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [dataset, setDataset] = useState(null);
  const [rawFile, setRawFile] = useState(null);
  const [selectedSheet, setSelectedSheet] = useState("");
  const [objectives, setObjectives] = useState({ general: "", specific: [""] });
  const [protocol, setProtocol] = useState({
    file_name: "",
    text: "",
    inclusion_criteria: "",
    primary_hypothesis: "",
  });
  const [preferences, setPreferences] = useState({
    study_design: "cross_sectional",
    is_paired: false,
    missing_strategy: "complete_case",
    normality_policy: "auto",
    alpha: "0.05",
    multiplicity: "none",
    multivariate_strategy: "theory_driven",
    clean_names: true,
    transformations: [],
  });
  const [options, setOptions] = useState({
    robust_se: false,
    interaction_term: false,
    theme_minimal: true,
    include_plots: true,
  });

  const [questions, setQuestions] = useState([]);
  const [codeResult, setCodeResult] = useState(null);
  const [activeTab, setActiveTab] = useState("management_r");
  const [copied, setCopied] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verifyResult, setVerifyResult] = useState(null);
  const [llmStatus, setLlmStatus] = useState(null);
  const [selectedModel, setSelectedModel] = useState("gemini-2.5-flash");
  const [refinePrompt, setRefinePrompt] = useState("");
  const [aiBusy, setAiBusy] = useState(false);

  const [savedStudies, setSavedStudies] = useState([]);
  const [activeStudyId, setActiveStudyId] = useState(null);
  const [studyTitle, setStudyTitle] = useState("Untitled Study");
  const [savingStudy, setSavingStudy] = useState(false);

  async function refreshStudies() {
    try {
      const r = await fetch("/api/studies");
      if (r.ok) setSavedStudies(await r.json());
    } catch {}
  }

  useEffect(() => {
    fetch("/api/llm/status")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) {
          setLlmStatus(d);
          if (d.model) setSelectedModel(d.model);
        }
      })
      .catch(() => {});
    refreshStudies();
  }, []);

  async function saveCurrentStudy() {
    setSavingStudy(true);
    setError("");
    try {
      const payload = {
        title: studyTitle.trim() || dataset?.file_name || "Untitled Study",
        dataset,
        objectives,
        protocol,
        preferences,
        options,
        code_result: codeResult,
      };
      const url = activeStudyId ? `/api/studies/${activeStudyId}` : "/api/studies";
      const method = activeStudyId ? "PUT" : "POST";
      const res = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to save study");
      setActiveStudyId(data.id);
      setStudyTitle(data.title);
      setNotice(`Saved study "${data.title}" (metadata only — raw rows are not persisted).`);
      await refreshStudies();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingStudy(false);
    }
  }

  async function loadSavedStudy(id) {
    if (!id) return;
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`/api/studies/${id}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to load study");
      setActiveStudyId(data.id);
      setStudyTitle(data.title);
      setDataset(data.dataset);
      setSelectedSheet(data.dataset?.selected_sheet || data.dataset?.sheet_names?.[0] || "");
      setRawFile(null);
      setObjectives(data.objectives || { general: "", specific: [""] });
      setProtocol(
        data.protocol || { file_name: "", text: "", inclusion_criteria: "", primary_hypothesis: "" }
      );
      if (data.preferences) setPreferences(data.preferences);
      if (data.options) setOptions(data.options);
      setCodeResult(data.code_result || null);
      setVerifyResult(null);
      setNotice(`Loaded saved study "${data.title}".`);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function deleteCurrentStudy() {
    if (!activeStudyId) return;
    setSavingStudy(true);
    try {
      const res = await fetch(`/api/studies/${activeStudyId}`, { method: "DELETE" });
      if (!res.ok) throw new Error("Failed to delete study");
      setNotice(`Deleted study "${studyTitle}".`);
      setActiveStudyId(null);
      await refreshStudies();
    } catch (err) {
      setError(err.message);
    } finally {
      setSavingStudy(false);
    }
  }

  async function verifyInSandbox(mode) {
    if (!codeResult?.full_script_r) return;
    setVerifying(true);
    setError("");
    setVerifyResult(null);
    try {
      const form = new FormData();
      form.append("script", codeResult[activeTab] || codeResult.full_script_r);
      form.append("mode", mode);
      form.append("timeout_sec", "30");
      if (mode === "execute" && rawFile) {
        form.append("dataset_file", rawFile);
      }
      const res = await fetch("/api/code/verify", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Verification request failed");
      setVerifyResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setVerifying(false);
    }
  }

  async function refineWithGemini() {
    if (!refinePrompt.trim() || !codeResult || !dataset) return;
    setAiBusy(true);
    setError("");
    try {
      const res = await fetch("/api/code/refine", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          script: codeResult[activeTab] || codeResult.full_script_r,
          instruction: refinePrompt,
          dataset,
          objectives,
          protocol,
          model: selectedModel,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gemini refinement failed");
      setCodeResult((prev) => ({ ...prev, [activeTab]: data.updated_script }));
      setNotice(`Gemini (${data.model}): ${data.explanation}`);
      setRefinePrompt("");
    } catch (err) {
      setError(err.message);
    } finally {
      setAiBusy(false);
    }
  }

  async function autoFixWithGemini() {
    if (!verifyResult || !codeResult || !dataset) return;
    setAiBusy(true);
    setError("");
    try {
      const res = await fetch("/api/code/autofix", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          script: codeResult[activeTab] || codeResult.full_script_r,
          stderr: verifyResult.stderr,
          error_summary: verifyResult.error_summary,
          dataset,
          model: selectedModel,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Gemini auto-fix failed");
      setCodeResult((prev) => ({ ...prev, [activeTab]: data.fixed_script }));
      setNotice(`Gemini Auto-Fix (${data.model}): ${data.diagnosis}`);
      setVerifyResult(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setAiBusy(false);
    }
  }

  async function uploadDataset(file, sheetName = null) {
    if (!file) {
      if (sheetName) {
        setError("Re-upload the Excel file to switch to another worksheet.");
      }
      return;
    }
    setLoading(true);
    setError("");
    setNotice("");
    if (sheetName) setSelectedSheet(sheetName);
    try {
      const buffer = await file.arrayBuffer();
      const stableFile = new File([buffer], file.name, {
        type: file.type || "application/octet-stream",
      });
      const form = new FormData();
      form.append("file", stableFile);
      if (sheetName) form.append("sheet_name", sheetName);
      const res = await fetch("/api/datasets/profile", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to profile dataset");
      const activeSheet = data.selected_sheet || sheetName || data.sheet_names?.[0] || "";
      setRawFile(stableFile);
      setDataset({ ...data, selected_sheet: activeSheet });
      setSelectedSheet(activeSheet);
      const sheetSuffix = activeSheet ? ` [${activeSheet}]` : "";
      setNotice(
        `Profiled ${data.file_name}${sheetSuffix}: ${data.row_count} rows × ${data.column_count} columns.`
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function uploadProtocol(file) {
    if (!file) return;
    setLoading(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch("/api/protocol/extract", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to extract protocol");
      setProtocol((prev) => ({
        ...prev,
        file_name: data.file_name,
        text: data.text,
        inclusion_criteria: prev.inclusion_criteria || data.suggested_inclusion || "",
        primary_hypothesis: prev.primary_hypothesis || data.suggested_hypothesis || "",
      }));
      if (data.suggested_design) {
        setPreferences((p) => ({ ...p, study_design: data.suggested_design }));
      }
      if (data.suggested_alpha) {
        setPreferences((p) => ({ ...p, alpha: data.suggested_alpha }));
      }
      setNotice(`Extracted ${data.char_count} characters from ${data.file_name}.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function fetchFollowUpQuestions() {
    if (!dataset) return;
    setLoading(true);
    setError("");
    try {
      const res = await fetch("/api/questions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dataset, objectives, protocol, model: selectedModel }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to generate questions");
      setQuestions(data.questions || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function generateRCode(overrideOptions = null) {
    if (!dataset) {
      setError("Upload a dataset in Step 1 first.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await fetch("/api/code/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dataset,
          objectives,
          protocol,
          preferences,
          options: overrideOptions || options,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to generate R code");
      setCodeResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function updateVariable(idx, patch) {
    setDataset((prev) => {
      if (!prev) return prev;
      const next = [...prev.variables];
      next[idx] = { ...next[idx], ...patch };
      return { ...prev, variables: next };
    });
  }

  async function goToStep(nextStep) {
    setStep(nextStep);
    if (nextStep === 3 && dataset) {
      await fetchFollowUpQuestions();
    } else if (nextStep === 4 && dataset) {
      await generateRCode();
    }
  }

  function downloadFile(filename, content) {
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  async function copyActiveCode() {
    const text = codeResult?.[activeTab] || "";
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setError("Unable to access clipboard — please copy from the code block.");
    }
  }

  const activeVars = dataset?.variables?.filter((v) => v.include) || [];
  const deps = activeVars.filter((v) => v.role === "dependent");
  const inds = activeVars.filter((v) => v.role === "independent");
  const covs = activeVars.filter((v) => v.role === "covariate");
  const missingVarCount = dataset?.variables?.filter((v) => v.missing_pct > 0).length || 0;

  const activeTabMeta = CODE_TABS.find((t) => t.key === activeTab) || CODE_TABS[0];
  const activeCodeText = loading
    ? "# Generating reproducible R code..."
    : codeResult?.[activeTab] || "# Upload a dataset and assign variables to generate R code.";
  const lineCount = activeCodeText.split("\n").length;

  const formulaPreview =
    deps.length && inds.length
      ? `${deps[0].clean_name} ~ ${[...inds, ...covs].map((v) => v.clean_name).join(" + ")}`
      : "";

  return (
    <div className="app-shell">
      {/* Top Header */}
      <header className="topbar">
        <div className="brand-wrap">
          <div className="brand-logo" aria-hidden="true">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 19c3.5 0 4.5-13 9-13s5.5 13 9 13" />
              <line x1="3" y1="19" x2="21" y2="19" />
            </svg>
          </div>
          <div className="brand">
            <h1>
              QuantR Studio
              {llmStatus && (
                <span className={`status-pill ${llmStatus.configured ? "online" : ""}`}>
                  <span className="status-dot" />
                  {llmStatus.configured ? "Gemini Connected" : "Gemini Offline"}
                </span>
              )}
            </h1>
            <p>Quantitative research profiler, statistical decision guide &amp; reproducible R studio</p>
          </div>
        </div>

        <div className="row-inline">
          <select
            id="gemini-model-select"
            aria-label="Gemini model"
            value={selectedModel}
            onChange={(e) => setSelectedModel(e.target.value)}
            style={{ width: "auto", minWidth: 215 }}
          >
            {(llmStatus?.available_models?.length
              ? llmStatus.available_models
              : ["gemini-2.5-flash", "gemini-2.5-pro"]
            ).map((m) => (
              <option key={m} value={m}>
                {m === "gemini-2.5-flash"
                  ? "Gemini 2.5 Flash (Fast)"
                  : m === "gemini-2.5-pro"
                  ? "Gemini 2.5 Pro (Complex)"
                  : m}
              </option>
            ))}
          </select>
        </div>
      </header>

      {/* Saved Studies Bar */}
      <section className="study-bar" aria-label="Saved studies toolbar">
        <div className="row-inline" style={{ flex: 1, minWidth: 240 }}>
          <input
            type="text"
            aria-label="Study title"
            value={studyTitle}
            onChange={(e) => setStudyTitle(e.target.value)}
            placeholder="Name your study..."
            style={{ maxWidth: 260 }}
          />
          <button
            type="button"
            className="btn btn-primary"
            disabled={savingStudy}
            onClick={saveCurrentStudy}
          >
            {savingStudy ? "Saving..." : activeStudyId ? "Update Study" : "Save Study"}
          </button>
          {activeStudyId && (
            <button
              type="button"
              className="btn btn-subtle"
              disabled={savingStudy}
              onClick={deleteCurrentStudy}
            >
              Delete
            </button>
          )}
        </div>
        <div className="row-inline">
          <select
            aria-label="Load saved study"
            value={activeStudyId || ""}
            onChange={(e) => loadSavedStudy(e.target.value)}
            style={{ minWidth: 230 }}
          >
            <option value="">
              {savedStudies.length
                ? `Open saved study (${savedStudies.length})...`
                : "No saved studies yet"}
            </option>
            {savedStudies.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title} {s.dataset_file_name ? `(${s.dataset_file_name})` : ""}
              </option>
            ))}
          </select>
        </div>
      </section>

      {/* Numbered Progress Stepper */}
      <nav className="stepper" aria-label="Workflow steps">
        {STEPS.map((s, idx) => {
          const isActive = step === idx;
          const isDone = idx < step;
          return (
            <button
              key={s.title}
              type="button"
              className={`step-btn ${isActive ? "active" : isDone ? "completed" : ""}`}
              onClick={() => goToStep(idx)}
            >
              <span className="step-num">{isDone ? "✓" : s.num}</span>
              <span>
                <div style={{ fontWeight: 600, lineHeight: 1.2 }}>{s.title}</div>
                <div style={{ fontSize: "0.73rem", opacity: isActive ? 0.85 : 0.7 }}>{s.hint}</div>
              </span>
            </button>
          );
        })}
      </nav>

      {error && (
        <div className="banner error">
          <span>{error}</span>
          <button type="button" className="btn" onClick={() => setError("")}>
            Dismiss
          </button>
        </div>
      )}

      {notice && !error && (
        <div className="banner success">
          <span>{notice}</span>
          <button type="button" className="btn" onClick={() => setNotice("")}>
            Dismiss
          </button>
        </div>
      )}

      {/* STEP 0: DATASET */}
      {step === 0 && (
        <div className="card">
          <h2>1. Upload &amp; Profile Your Database</h2>
          <p className="subtitle">
            Upload any standard research dataset. Variable types, SPSS/Stata labels, and missingness are profiled automatically.
          </p>

          <label className="dropzone">
            <input
              type="file"
              accept=".csv,.tsv,.txt,.xlsx,.xls,.sav,.dta,.sas7bdat,.xpt,.parquet,.json"
              style={{ display: "none" }}
              onChange={(e) => {
                const picked = e.target.files?.[0];
                e.target.value = "";
                uploadDataset(picked);
              }}
            />
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="var(--primary)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="17 8 12 3 7 8" />
              <line x1="12" y1="3" x2="12" y2="15" />
            </svg>
            <strong style={{ fontSize: "0.94rem" }}>
              {loading
                ? "Profiling dataset..."
                : dataset
                ? `Replace dataset (${dataset.file_name})`
                : "Click to choose a research dataset"}
            </strong>
            <div className="format-tags">
              {FORMAT_TAGS.map((tag) => (
                <span key={tag} className="format-tag">
                  {tag}
                </span>
              ))}
            </div>
          </label>

          {dataset && (
            <div className="kpi-grid">
              <div className="kpi-card">
                <div className="kpi-label">Observations</div>
                <div className="kpi-value">{dataset.row_count.toLocaleString()}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">Variables</div>
                <div className="kpi-value">{dataset.column_count}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">Format</div>
                <div className="kpi-value">{dataset.format.toUpperCase()}</div>
              </div>
              <div className="kpi-card">
                <div className="kpi-label">Vars w/ Missing</div>
                <div className="kpi-value">{missingVarCount}</div>
              </div>
            </div>
          )}

          {dataset?.sheet_names?.length > 1 && (
            <div className="field" style={{ marginTop: 16, maxWidth: 340 }}>
              <label htmlFor="sheet-select">
                Excel Worksheet ({dataset.sheet_names.length} tabs detected)
                {loading ? " — loading tab..." : ""}
              </label>
              <select
                id="sheet-select"
                disabled={loading}
                value={selectedSheet || dataset.selected_sheet || dataset.sheet_names[0]}
                onChange={(e) => uploadDataset(rawFile, e.target.value)}
              >
                {dataset.sheet_names.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
              {!rawFile && (
                <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                  Loaded from saved study — re-upload the Excel file above to switch tabs.
                </span>
              )}
            </div>
          )}

          {dataset?.warnings?.length > 0 && (
            <div className="banner warn" style={{ marginTop: 14 }}>
              <span>{dataset.warnings.join(" ")}</span>
            </div>
          )}

          {dataset && (
            <div style={{ marginTop: 18 }}>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Include</th>
                      <th>Variable</th>
                      <th>Label</th>
                      <th>Measurement Scale</th>
                      <th>Missing %</th>
                      <th>Distribution / Levels</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dataset.variables.map((v, i) => (
                      <tr key={v.name}>
                        <td>
                          <input
                            type="checkbox"
                            checked={v.include}
                            onChange={(e) => updateVariable(i, { include: e.target.checked })}
                          />
                        </td>
                        <td className="mono" style={{ fontWeight: 600 }}>
                          {v.name}
                        </td>
                        <td style={{ color: "var(--text-muted)" }}>{v.label || "—"}</td>
                        <td>
                          <select
                            value={v.scale}
                            onChange={(e) => updateVariable(i, { scale: e.target.value })}
                          >
                            {SCALES.map((sc) => (
                              <option key={sc} value={sc}>
                                {sc}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td
                          style={{
                            fontWeight: v.missing_pct > 5 ? 600 : 400,
                            color: v.missing_pct > 5 ? "var(--warn-text)" : "var(--text-muted)",
                          }}
                        >
                          {v.missing_pct}%
                        </td>
                        <td style={{ color: "var(--text-secondary)" }}>{v.summary}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* STEP 1: OBJECTIVES & PROTOCOL */}
      {step === 1 && (
        <div className="grid-2">
          <section className="card">
            <h2>2. Research Objectives</h2>
            <p className="subtitle">
              Your general and specific objectives guide test selection and document your R scripts.
            </p>

            <div className="field">
              <label htmlFor="gen-obj">General Objective</label>
              <textarea
                id="gen-obj"
                rows={3}
                value={objectives.general}
                placeholder="e.g., Evaluate the effect of treatment arm on 12-week systolic blood pressure..."
                onChange={(e) => setObjectives({ ...objectives, general: e.target.value })}
              />
            </div>

            <div className="field">
              <div className="row-inline" style={{ justifyContent: "space-between" }}>
                <label>Specific Objectives</label>
                <button
                  type="button"
                  className="btn btn-subtle"
                  onClick={() =>
                    setObjectives({ ...objectives, specific: [...objectives.specific, ""] })
                  }
                >
                  + Add Objective
                </button>
              </div>
              {objectives.specific.map((so, idx) => (
                <div key={idx} className="row-inline" style={{ marginTop: 6 }}>
                  <span className="chip primary">SO{idx + 1}</span>
                  <input
                    type="text"
                    value={so}
                    placeholder={`Specific objective ${idx + 1}...`}
                    onChange={(e) => {
                      const next = [...objectives.specific];
                      next[idx] = e.target.value;
                      setObjectives({ ...objectives, specific: next });
                    }}
                    style={{ flex: 1 }}
                  />
                </div>
              ))}
            </div>
          </section>

          <section className="card">
            <div className="row-inline" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
              <div>
                <h2>Study Protocol (Optional)</h2>
                <p className="subtitle">Upload PDF, DOCX, TXT, or MD — extracted automatically.</p>
              </div>
              <label className="btn btn-subtle">
                Upload PDF / DOCX
                <input
                  type="file"
                  accept=".pdf,.docx,.txt,.md"
                  style={{ display: "none" }}
                  onChange={(e) => uploadProtocol(e.target.files?.[0])}
                />
              </label>
            </div>

            <div className="field">
              <label htmlFor="prot-text">Protocol Excerpt / Methods</label>
              <textarea
                id="prot-text"
                rows={5}
                value={protocol.text}
                placeholder="Extracted protocol text or pasted study methods..."
                onChange={(e) => setProtocol({ ...protocol, text: e.target.value })}
              />
            </div>

            <div className="field">
              <label htmlFor="prot-inc">Inclusion / Exclusion Filter (R expression)</label>
              <input
                id="prot-inc"
                type="text"
                className="mono"
                value={protocol.inclusion_criteria}
                placeholder="e.g., age_years >= 18 & !is.na(followup_sbp)"
                onChange={(e) => setProtocol({ ...protocol, inclusion_criteria: e.target.value })}
              />
            </div>

            <div className="field">
              <label htmlFor="prot-hyp">Primary Hypothesis</label>
              <input
                id="prot-hyp"
                type="text"
                value={protocol.primary_hypothesis}
                placeholder="Optional primary research hypothesis..."
                onChange={(e) => setProtocol({ ...protocol, primary_hypothesis: e.target.value })}
              />
            </div>
          </section>
        </div>
      )}

      {/* STEP 2: VARIABLE ROLES */}
      {step === 2 && (
        <div className="card">
          <h2>3. Assign Independent, Dependent &amp; Covariate Roles</h2>
          <p className="subtitle">
            Map your outcomes, predictors, and confounders to automatically select valid inferential tests and models.
          </p>

          <div className="grid-3" style={{ marginBottom: 14 }}>
            <div className="kpi-card">
              <div className="kpi-label">Dependent (Outcomes)</div>
              <div className="pill-group" style={{ marginTop: 8 }}>
                {deps.length ? (
                  deps.map((v) => (
                    <span key={v.name} className="chip primary">
                      {v.name}
                    </span>
                  ))
                ) : (
                  <span style={{ fontSize: "0.8rem", color: "var(--warn-text)" }}>Select at least 1</span>
                )}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Independent (Predictors)</div>
              <div className="pill-group" style={{ marginTop: 8 }}>
                {inds.length ? (
                  inds.map((v) => (
                    <span key={v.name} className="chip teal">
                      {v.name}
                    </span>
                  ))
                ) : (
                  <span style={{ fontSize: "0.8rem", color: "var(--warn-text)" }}>Select at least 1</span>
                )}
              </div>
            </div>
            <div className="kpi-card">
              <div className="kpi-label">Covariates / Confounders</div>
              <div className="pill-group" style={{ marginTop: 8 }}>
                {covs.length ? (
                  covs.map((v) => (
                    <span key={v.name} className="chip">
                      {v.name}
                    </span>
                  ))
                ) : (
                  <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>Optional</span>
                )}
              </div>
            </div>
          </div>

          {formulaPreview && (
            <div className="formula-box">
              Primary model formula preview: <code>{formulaPreview}</code>
            </div>
          )}

          {!dataset ? (
            <p style={{ color: "var(--text-muted)" }}>Upload a dataset in Step 1 first.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Variable</th>
                    <th>Scale</th>
                    <th>Analytical Role</th>
                    <th>Reference Level</th>
                  </tr>
                </thead>
                <tbody>
                  {dataset.variables.map((v, i) =>
                    !v.include ? null : (
                      <tr key={v.name}>
                        <td className="mono" style={{ fontWeight: 600 }}>
                          {v.name}
                        </td>
                        <td>{v.scale}</td>
                        <td>
                          <select
                            value={v.role}
                            onChange={(e) => updateVariable(i, { role: e.target.value })}
                          >
                            {ROLES.map((r) => (
                              <option key={r.value} value={r.value}>
                                {r.label}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td>
                          {["binary", "nominal", "ordinal"].includes(v.scale) ? (
                            <input
                              type="text"
                              value={v.ref_level}
                              placeholder="Reference category"
                              onChange={(e) => updateVariable(i, { ref_level: e.target.value })}
                            />
                          ) : (
                            "—"
                          )}
                        </td>
                      </tr>
                    )
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* STEP 3: FOLLOW-UP Q&A */}
      {step === 3 && (
        <div className="card">
          <h2>4. Context-Aware Follow-Up Questions</h2>
          <p className="subtitle">
            Confirm methodological assumptions and custom variable transformations before generating R code.
          </p>

          {questions.length > 0 && (
            <div style={{ marginBottom: 18, display: "flex", flexDirection: "column", gap: 8 }}>
              {questions.map((q) => (
                <div key={q.id} className="decision-card">
                  <div>
                    <span className="chip primary" style={{ marginRight: 8 }}>
                      {q.category}
                    </span>
                    <strong>{q.question}</strong>
                  </div>
                  <div style={{ color: "var(--text-muted)", marginTop: 4 }}>{q.rationale}</div>
                </div>
              ))}
            </div>
          )}

          <div className="field">
            <label>Study Design</label>
            <div className="pill-group">
              {DESIGNS.map((d) => (
                <button
                  key={d.value}
                  type="button"
                  className={`pill ${preferences.study_design === d.value ? "selected" : ""}`}
                  onClick={() => setPreferences({ ...preferences, study_design: d.value })}
                >
                  {d.label}
                </button>
              ))}
            </div>
          </div>

          <div className="grid-3">
            <div className="field">
              <label htmlFor="pref-miss">Missing Data Strategy</label>
              <select
                id="pref-miss"
                value={preferences.missing_strategy}
                onChange={(e) => setPreferences({ ...preferences, missing_strategy: e.target.value })}
              >
                <option value="complete_case">Complete-case (drop_na)</option>
                <option value="mice">Multiple Imputation (MICE)</option>
                <option value="median_mode">Single Median / Mode Imputation</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="pref-norm">Test Policy</label>
              <select
                id="pref-norm"
                value={preferences.normality_policy}
                onChange={(e) => setPreferences({ ...preferences, normality_policy: e.target.value })}
              >
                <option value="auto">Auto via Shapiro-Wilk</option>
                <option value="parametric">Parametric</option>
                <option value="nonparametric">Non-Parametric</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="pref-mult">Multiple Comparisons</label>
              <select
                id="pref-mult"
                value={preferences.multiplicity}
                onChange={(e) => setPreferences({ ...preferences, multiplicity: e.target.value })}
              >
                <option value="none">None</option>
                <option value="BH">Benjamini-Hochberg (FDR)</option>
                <option value="bonferroni">Bonferroni</option>
              </select>
            </div>
          </div>

          <div className="field">
            <div className="row-inline" style={{ justifyContent: "space-between" }}>
              <label>Custom Data Management Rules (dplyr::mutate)</label>
              <button
                type="button"
                className="btn btn-subtle"
                onClick={() =>
                  setPreferences({
                    ...preferences,
                    transformations: [...preferences.transformations, { target: "", expression: "" }],
                  })
                }
              >
                + Add Derived Variable
              </button>
            </div>
            {preferences.transformations.map((tr, idx) => (
              <div key={idx} className="row-inline" style={{ marginTop: 6 }}>
                <input
                  type="text"
                  className="mono"
                  placeholder="new_var"
                  value={tr.target}
                  onChange={(e) => {
                    const next = [...preferences.transformations];
                    next[idx] = { ...next[idx], target: e.target.value };
                    setPreferences({ ...preferences, transformations: next });
                  }}
                  style={{ width: 180 }}
                />
                <input
                  type="text"
                  className="mono"
                  placeholder="e.g., followup_sbp - baseline_sbp"
                  value={tr.expression}
                  onChange={(e) => {
                    const next = [...preferences.transformations];
                    next[idx] = { ...next[idx], expression: e.target.value };
                    setPreferences({ ...preferences, transformations: next });
                  }}
                  style={{ flex: 1 }}
                />
              </div>
            ))}
          </div>
        </div>
      )}

      {/* STEP 4: R CODE STUDIO */}
      {step === 4 && (
        <div className="card">
          <div className="row-inline" style={{ justifyContent: "space-between", marginBottom: 14 }}>
            <div>
              <h2>5. Reproducible R Code Studio</h2>
              <p className="subtitle" style={{ marginBottom: 0 }}>
                Publication-ready data management, univariate/bivariate graphics, inferential tests, and multivariate models.
              </p>
            </div>
            {codeResult && (
              <div className="row-inline">
                <button
                  type="button"
                  className="btn btn-subtle"
                  disabled={verifying}
                  onClick={() => verifyInSandbox("syntax")}
                >
                  {verifying ? "Verifying..." : "Check R Syntax"}
                </button>
                <button
                  type="button"
                  className="btn btn-subtle"
                  disabled={verifying}
                  onClick={() => verifyInSandbox("execute")}
                >
                  {verifying ? "Running..." : "Run in R Sandbox"}
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => downloadFile("quantr_analysis.R", codeResult.full_script_r)}
                >
                  Download .R
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() => downloadFile("quantr_report.qmd", codeResult.quarto_qmd)}
                >
                  Download .qmd
                </button>
              </div>
            )}
          </div>

          {codeResult?.multivariate_decisions?.length > 0 && (
            <div className="grid-2" style={{ marginBottom: 14 }}>
              {codeResult.multivariate_decisions.map((md) => (
                <div key={md.outcome} className="decision-card">
                  <div className="row-inline" style={{ justifyContent: "space-between" }}>
                    <span className="chip primary">{md.outcome}</span>
                    <span style={{ color: "var(--text-muted)", fontSize: "0.76rem" }}>{md.scale}</span>
                  </div>
                  <div style={{ fontWeight: 700, marginTop: 6 }}>{md.model_name}</div>
                  <div style={{ color: "var(--text-muted)", fontSize: "0.78rem", marginTop: 2 }}>
                    {md.metric} · {md.diagnostics}
                  </div>
                </div>
              ))}
            </div>
          )}

          {verifyResult && (
            <div
              className={`banner ${
                verifyResult.ok
                  ? "success"
                  : verifyResult.status === "worker_unavailable"
                  ? "warn"
                  : "error"
              }`}
              style={{ marginBottom: 14, flexDirection: "column", alignItems: "stretch" }}
            >
              <div className="row-inline" style={{ justifyContent: "space-between" }}>
                <strong>
                  R Sandbox ({verifyResult.mode}): {verifyResult.status.toUpperCase()}
                  {verifyResult.duration_ms ? ` · ${verifyResult.duration_ms}ms` : ""}
                </strong>
                <div className="row-inline">
                  {!verifyResult.ok && verifyResult.status === "failed" && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={aiBusy}
                      onClick={autoFixWithGemini}
                    >
                      {aiBusy ? "Fixing..." : "Auto-Fix with Gemini"}
                    </button>
                  )}
                  <button type="button" className="btn" onClick={() => setVerifyResult(null)}>
                    Close
                  </button>
                </div>
              </div>
              {verifyResult.error_summary && (
                <div className="mono" style={{ marginTop: 4 }}>
                  {verifyResult.error_summary}
                </div>
              )}
              {(verifyResult.stdout || verifyResult.stderr) && (
                <pre className="code-panel" style={{ marginTop: 8, maxHeight: 220, borderRadius: 8 }}>
                  {[verifyResult.stdout, verifyResult.stderr].filter(Boolean).join("\n")}
                </pre>
              )}
            </div>
          )}

          {codeResult && (
            <div className="row-inline" style={{ marginBottom: 14 }}>
              <input
                type="text"
                value={refinePrompt}
                placeholder={
                  llmStatus?.configured
                    ? `Ask Gemini (${selectedModel}) to refine the active R script (e.g., "stratify Table 1 by sex" or "add propensity score matching")...`
                    : "Connect GEMINI_API_KEY to refine R code with natural language..."
                }
                onChange={(e) => setRefinePrompt(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") refineWithGemini();
                }}
                style={{ flex: 1, minWidth: 240 }}
              />
              <button
                type="button"
                className="btn btn-primary"
                disabled={aiBusy || !refinePrompt.trim()}
                onClick={refineWithGemini}
              >
                {aiBusy ? "Refining..." : "Refine with Gemini"}
              </button>
            </div>
          )}

          <div className="row-inline" style={{ marginBottom: 14 }}>
            {[
              ["include_plots", "Publication ggplot2 graphics"],
              ["robust_se", "Robust SEs (HC3)"],
              ["interaction_term", "Interaction term"],
              ["theme_minimal", "theme_minimal()"],
            ].map(([key, label]) => (
              <label key={key} className="row-inline" style={{ gap: 6, fontSize: "0.82rem", cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={options[key]}
                  onChange={(e) => {
                    const nextOpts = { ...options, [key]: e.target.checked };
                    setOptions(nextOpts);
                    generateRCode(nextOpts);
                  }}
                />
                {label}
              </label>
            ))}
          </div>

          <div className="tabs">
            {CODE_TABS.map((t) => (
              <button
                key={t.key}
                type="button"
                className={`tab-btn ${activeTab === t.key ? "active" : ""}`}
                onClick={() => setActiveTab(t.key)}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div className="code-shell">
            <div className="code-header">
              <span className="mono">
                {activeTabMeta.file} · {lineCount} lines
              </span>
              <button type="button" className="btn-copy" onClick={copyActiveCode}>
                {copied ? "✓ Copied!" : "Copy Code"}
              </button>
            </div>
            <pre className="code-panel">{activeCodeText}</pre>
          </div>
        </div>
      )}

      <footer className="footer-nav">
        <button
          type="button"
          className="btn"
          disabled={step === 0}
          onClick={() => goToStep(step - 1)}
        >
          ← Previous
        </button>
        <span style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
          {deps.length} outcome(s) · {inds.length} predictor(s) · {covs.length} covariate(s)
        </span>
        <button
          type="button"
          className="btn btn-primary"
          disabled={step === STEPS.length - 1}
          onClick={() => goToStep(step + 1)}
        >
          {step === 3 ? "Generate R Suite →" : "Next Step →"}
        </button>
      </footer>
    </div>
  );
}
