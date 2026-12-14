import React, { useEffect, useState } from "react";

const STEPS = [
  "1. Dataset",
  "2. Objectives & Protocol",
  "3. Variable Roles",
  "4. Follow-Up Q&A",
  "5. R Code Studio",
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
      setRawFile(null);
      setObjectives(data.objectives || { general: "", specific: [""] });
      setProtocol(data.protocol || { file_name: "", text: "", inclusion_criteria: "", primary_hypothesis: "" });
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
      // Keep a stable in-memory copy so switching worksheets re-uploads reliably across browsers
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

  const activeVars = dataset?.variables?.filter((v) => v.include) || [];
  const deps = activeVars.filter((v) => v.role === "dependent");
  const inds = activeVars.filter((v) => v.role === "independent");
  const covs = activeVars.filter((v) => v.role === "covariate");

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h1>
            QuantR Studio <span className="badge">FastAPI + React</span>
            {llmStatus && (
              <span className="badge">
                {llmStatus.configured ? "Gemini: connected" : "Gemini: offline"}
              </span>
            )}
          </h1>
          <p>Multi-format quantitative research profiler &amp; reproducible R code generator</p>
        </div>
        <div className="row-inline">
          <select
            id="gemini-model-select"
            aria-label="Gemini model"
            value={selectedModel}
            onChange={(e) => setSelectedModel(e.target.value)}
            style={{ width: "auto", minWidth: 210 }}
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
          {dataset && (
            <>
              <span className="chip">{dataset.file_name}</span>
              <span className="chip">
                {dataset.row_count} rows × {dataset.column_count} cols
              </span>
            </>
          )}
        </div>
      </header>

      <section className="banner" aria-label="Saved studies toolbar" style={{ flexWrap: "wrap" }}>
        <div className="row-inline" style={{ flex: 1, minWidth: 240 }}>
          <input
            type="text"
            aria-label="Study title"
            value={studyTitle}
            onChange={(e) => setStudyTitle(e.target.value)}
            placeholder="Study title..."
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
              className="btn"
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
            style={{ minWidth: 220 }}
          >
            <option value="">
              {savedStudies.length
                ? `Load saved study (${savedStudies.length})...`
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

      <nav className="stepper" aria-label="Workflow steps">
        {STEPS.map((label, idx) => (
          <button
            key={label}
            type="button"
            className={`step-btn ${step === idx ? "active" : ""}`}
            onClick={() => goToStep(idx)}
          >
            {label}
          </button>
        ))}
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
        <div className="banner">
          <span>{notice}</span>
          <button type="button" className="btn" onClick={() => setNotice("")}>
            Dismiss
          </button>
        </div>
      )}

      {/* STEP 0: DATASET */}
      {step === 0 && (
        <div className="card">
          <h2>1. Upload Database (Any Format)</h2>
          <p className="subtitle">
            Parsed server-side via FastAPI: CSV, TSV, Excel (.xlsx/.xls), SPSS (.sav), Stata (.dta),
            SAS (.sas7bdat/.xpt), Parquet, and JSON — preserving SPSS/Stata variable &amp; value labels.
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
            <strong>
              {loading
                ? "Profiling dataset..."
                : dataset
                ? `Replace dataset (${dataset.file_name})`
                : "Click to upload a dataset (.csv, .xlsx, .sav, .dta, .sas7bdat, .parquet, .json)"}
            </strong>
          </label>

          {dataset?.sheet_names?.length > 1 && (
            <div className="field" style={{ marginTop: 14, maxWidth: 320 }}>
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
                      <th>Use</th>
                      <th>Variable</th>
                      <th>Label</th>
                      <th>Scale</th>
                      <th>Missing %</th>
                      <th>Summary</th>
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
                        <td className="mono">{v.name}</td>
                        <td>{v.label || "—"}</td>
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
                        <td>{v.missing_pct}%</td>
                        <td>{v.summary}</td>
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
            <p className="subtitle">Define your general objective and itemized specific objectives.</p>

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
                  className="btn"
                  onClick={() =>
                    setObjectives({ ...objectives, specific: [...objectives.specific, ""] })
                  }
                >
                  + Add Specific Objective
                </button>
              </div>
              {objectives.specific.map((so, idx) => (
                <div key={idx} className="row-inline" style={{ marginTop: 6 }}>
                  <span className="mono" style={{ width: 34 }}>
                    SO{idx + 1}
                  </span>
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
            <div className="row-inline" style={{ justifyContent: "space-between" }}>
              <div>
                <h2>Study Protocol (Optional)</h2>
                <p className="subtitle">Upload PDF, DOCX, TXT, or MD — extracted automatically via FastAPI.</p>
              </div>
              <label className="btn">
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
              <label htmlFor="prot-text">Protocol Text</label>
              <textarea
                id="prot-text"
                rows={5}
                value={protocol.text}
                placeholder="Extracted protocol text or pasted methods summary..."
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
                placeholder="Optional primary hypothesis..."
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
            Map each variable's analytical role so QuantR Studio selects valid bivariate tests and multivariate models.
          </p>

          <div className="grid-3" style={{ marginBottom: 16 }}>
            <div className="card" style={{ padding: 12 }}>
              <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>Dependent (Outcomes)</div>
              <div className="pill-group" style={{ marginTop: 6 }}>
                {deps.length ? deps.map((v) => <span key={v.name} className="chip primary">{v.name}</span>) : <span>Select at least 1</span>}
              </div>
            </div>
            <div className="card" style={{ padding: 12 }}>
              <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>Independent (Predictors)</div>
              <div className="pill-group" style={{ marginTop: 6 }}>
                {inds.length ? inds.map((v) => <span key={v.name} className="chip">{v.name}</span>) : <span>Select at least 1</span>}
              </div>
            </div>
            <div className="card" style={{ padding: 12 }}>
              <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>Covariates</div>
              <div className="pill-group" style={{ marginTop: 6 }}>
                {covs.length ? covs.map((v) => <span key={v.name} className="chip">{v.name}</span>) : <span>Optional</span>}
              </div>
            </div>
          </div>

          {!dataset ? (
            <p>Upload a dataset in Step 1 first.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Variable</th>
                    <th>Scale</th>
                    <th>Role</th>
                    <th>Reference Category</th>
                  </tr>
                </thead>
                <tbody>
                  {dataset.variables.map((v, i) =>
                    !v.include ? null : (
                      <tr key={v.name}>
                        <td className="mono">{v.name}</td>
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
                              placeholder="Reference level"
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
            Confirm methodological decisions before generating your 4-module R analysis suite.
          </p>

          {questions.length > 0 && (
            <div style={{ marginBottom: 18 }}>
              {questions.map((q) => (
                <div key={q.id} className="banner" style={{ marginBottom: 8, alignItems: "flex-start" }}>
                  <div>
                    <strong>{q.category}:</strong> {q.question}
                    <div style={{ fontSize: "0.78rem", color: "var(--text-muted)", marginTop: 2 }}>
                      {q.rationale}
                    </div>
                  </div>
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
                className="btn"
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
          <div className="row-inline" style={{ justifyContent: "space-between", marginBottom: 12 }}>
            <div>
              <h2>5. Generated R Analysis Suite</h2>
              <p className="subtitle" style={{ marginBottom: 0 }}>
                Modular, reproducible R scripts across all four analytical stages.
              </p>
            </div>
            {codeResult && (
              <div className="row-inline">
                <button
                  type="button"
                  className="btn"
                  disabled={verifying}
                  onClick={() => verifyInSandbox("syntax")}
                >
                  {verifying ? "Verifying..." : "Check R Syntax"}
                </button>
                <button
                  type="button"
                  className="btn"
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

          {verifyResult && (
            <div
              className={`banner ${verifyResult.ok ? "" : verifyResult.status === "worker_unavailable" ? "warn" : "error"}`}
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
                <pre className="code-panel" style={{ marginTop: 8, maxHeight: 220 }}>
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
              ["include_plots", "ggplot2 visuals"],
              ["robust_se", "Robust SEs (HC3)"],
              ["interaction_term", "Interaction term"],
              ["theme_minimal", "theme_minimal()"],
            ].map(([key, label]) => (
              <label key={key} className="row-inline" style={{ gap: 5, fontSize: "0.82rem" }}>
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
            {[
              ["management_r", "1. Data Management"],
              ["univariate_r", "2. Univariate Descriptives"],
              ["bivariate_r", "3. Bivariate & Inferential"],
              ["multivariate_r", "4. Multivariate Models"],
              ["full_script_r", "Full Script (.R)"],
            ].map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`step-btn ${activeTab === key ? "active" : ""}`}
                onClick={() => setActiveTab(key)}
              >
                {label}
              </button>
            ))}
          </div>

          <pre className="code-panel">
            {loading
              ? "# Generating R code..."
              : codeResult?.[activeTab] || "# Upload a dataset and assign variables to generate R code."}
          </pre>
        </div>
      )}

      <footer className="footer-nav">
        <button
          type="button"
          className="btn"
          disabled={step === 0}
          onClick={() => goToStep(step - 1)}
        >
          Previous
        </button>
        <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
          {deps.length} outcome(s) · {inds.length} predictor(s) · {covs.length} covariate(s)
        </span>
        <button
          type="button"
          className="btn btn-primary"
          disabled={step === STEPS.length - 1}
          onClick={() => goToStep(step + 1)}
        >
          {step === 3 ? "Generate R Suite" : "Next Step"}
        </button>
      </footer>
    </div>
  );
}
