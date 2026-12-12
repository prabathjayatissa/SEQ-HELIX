import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api, getApiKey, setApiKey, subscribe } from "./api";
import { MsaViewer } from "./components/MsaViewer";
import { PairwiseViewer } from "./components/PairwiseViewer";
import { ParamForm } from "./components/ParamForm";
import { ProvenancePanel } from "./components/ProvenancePanel";
import type {
  Artifact,
  Detection,
  EngineInfo,
  FileObject,
  MsaSummary,
  PairwiseMetrics,
  Run,
  RunEvent,
} from "./types";

type Phase = "input" | "configure" | "result";
type Source = { kind: "text" } | { kind: "file"; file: FileObject };

const EXAMPLE_HINT = "hemoglobin";

function engineDefaults(engine: EngineInfo | undefined, presetName?: string | null): Record<string, unknown> {
  if (!engine) return {};
  const schema = engine.params_schema as { properties?: Record<string, { default?: unknown }> };
  const base: Record<string, unknown> = {};
  for (const [key, prop] of Object.entries(schema.properties ?? {})) {
    base[key] = prop.default ?? null;
  }
  const preset =
    (presetName && engine.presets[presetName]) ||
    Object.values(engine.presets)[0] ||
    undefined;
  return { ...base, ...(preset?.params ?? {}) };
}

function firstPresetName(engine: EngineInfo | undefined): string | null {
  if (!engine) return null;
  return Object.keys(engine.presets)[0] ?? null;
}

function humanBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export function App() {
  const [engines, setEngines] = useState<EngineInfo[]>([]);
  const [examples, setExamples] = useState<FileObject[]>([]);
  const [phase, setPhase] = useState<Phase>("input");
  const [text, setText] = useState("");
  const [source, setSource] = useState<Source>({ kind: "text" });
  const [detection, setDetection] = useState<Detection | null>(null);
  const [detecting, setDetecting] = useState(false);
  const [engineId, setEngineId] = useState<string>("");
  const [params, setParams] = useState<Record<string, unknown>>({});
  const [presetName, setPresetName] = useState<string | null>(null);
  const [overrideReason, setOverrideReason] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [metrics, setMetrics] = useState<PairwiseMetrics | null>(null);
  const [summary, setSummary] = useState<MsaSummary | null>(null);
  const [progress, setProgress] = useState<{ pct: number; message: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [recent, setRecent] = useState<Run[]>([]);
  const [keyOpen, setKeyOpen] = useState(false);
  const [keyValue, setKeyValue] = useState(() => getApiKey());
  const pollRef = useRef<number | null>(null);
  const unsubRef = useRef<(() => void) | null>(null);

  const engine = useMemo(() => engines.find((e) => e.id === engineId), [engines, engineId]);
  const recommended = detection?.recommendation.engine ?? null;
  const engineOverridden = Boolean(engineId && recommended && engineId !== recommended);

  const refreshRecent = useCallback(() => {
    api
      .listRuns(20)
      .then((r) => setRecent(r.items))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    Promise.all([api.engines(), api.examples()])
      .then(([e, f]) => {
        setEngines(e.items);
        setExamples(f.items.filter((x) => x.n_records > 0));
      })
      .catch((err: Error) => setError(err.message));
    refreshRecent();
    return () => {
      if (pollRef.current !== null) window.clearInterval(pollRef.current);
      unsubRef.current?.();
    };
  }, [refreshRecent]);

  // ------------------------------------------------------------- configure
  const applyRecommendation = (det: Detection, available: EngineInfo[]) => {
    const rec = det.recommendation;
    const target =
      (rec.engine && available.find((e) => e.id === rec.engine && e.available)) ||
      available.find((e) => e.available && e.capabilities.includes(det.n_records === 2 ? "pairwise" : "msa")) ||
      available.find((e) => e.available);
    if (!target) {
      setEngineId("");
      setParams({});
      return;
    }
    const preset =
      target.id === rec.engine && rec.preset && target.presets[rec.preset]
        ? rec.preset
        : firstPresetName(target);
    setEngineId(target.id);
    setPresetName(preset);
    setParams(engineDefaults(target, preset));
  };

  const handleDetectText = async () => {
    if (!text.trim()) {
      setError("Paste at least two sequences in FASTA or FASTQ format.");
      return;
    }
    setDetecting(true);
    setError(null);
    try {
      const det = await api.detectText(text);
      if (det.n_records < 2) {
        setError(`Only ${det.n_records} sequence found. Alignment needs at least two.`);
        setDetection(det);
        setSource({ kind: "text" });
        return;
      }
      setDetection(det);
      setSource({ kind: "text" });
      applyRecommendation(det, engines);
      setPhase("configure");
    } catch (e) {
      setError(e instanceof ApiError ? `${e.message}: ${e.detail}` : (e as Error).message);
    } finally {
      setDetecting(false);
    }
  };

  const handleUpload = async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      const uploaded = await api.upload(file);
      const det = await api.detectFile(uploaded.id);
      setDetection(det);
      setSource({ kind: "file", file: uploaded });
      applyRecommendation(det, engines);
      setPhase("configure");
      refreshRecent();
    } catch (e) {
      setError(e instanceof ApiError ? `${e.message}: ${e.detail}` : (e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const handleExample = async (file: FileObject) => {
    setBusy(true);
    setError(null);
    try {
      const det = await api.detectFile(file.id);
      setDetection(det);
      setSource({ kind: "file", file });
      applyRecommendation(det, engines);
      setPhase("configure");
    } catch (e) {
      setError(e instanceof ApiError ? `${e.message}: ${e.detail}` : (e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const chooseEngine = (id: string) => {
    const target = engines.find((e) => e.id === id);
    if (!target) return;
    const preset = firstPresetName(target);
    setEngineId(id);
    setPresetName(preset);
    setParams(engineDefaults(target, preset));
  };

  const choosePreset = (name: string) => {
    if (!engine) return;
    setPresetName(name);
    setParams((prev) => ({ ...prev, ...(engine.presets[name]?.params ?? {}) }));
  };

  // ------------------------------------------------------------- execution
  const stopWatching = () => {
    if (pollRef.current !== null) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
    unsubRef.current?.();
    unsubRef.current = null;
  };

  const watchRun = useCallback(
    (runId: string) => {
      stopWatching();
      unsubRef.current = subscribe(runId, (kind, data: RunEvent) => {
        if (kind === "progress" && typeof data.pct === "number") {
          setProgress({ pct: data.pct, message: String(data.message ?? "") });
        }
      });
      pollRef.current = window.setInterval(async () => {
        try {
          const r = await api.getRun(runId);
          setRun(r);
          if (r.status === "succeeded") {
            stopWatching();
            setProgress({ pct: 100, message: "Complete" });
            await loadArtifacts(r);
          } else if (r.status === "failed" || r.status === "cancelled") {
            stopWatching();
            setError(r.error ? `${r.error.message}${r.error.hint ? ` — ${r.error.hint}` : ""}` : "Run failed.");
          }
        } catch {
          /* transient; keep polling */
        }
      }, 500);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  const loadArtifacts = async (r: Run) => {
    const list = await api.artifacts(r.id);
    setArtifacts(list.items);
    const m = list.items.find((a) => a.role === "metrics");
    if (m) {
      try {
        setMetrics(await api.metricJson(m.id));
      } catch {
        setMetrics(null);
      }
    } else {
      setMetrics(null);
    }
    const s = list.items.find((a) => a.role === "summary");
    if (s) {
      try {
        setSummary(await api.summaryJson(s.id));
      } catch {
        setSummary(null);
      }
    } else {
      setSummary(null);
    }
    refreshRecent();
  };

  const startRun = async () => {
    if (!engine || !detection) return;
    if (engineOverridden && !overrideReason.trim()) {
      setError("Explain why you are overriding the recommendation; it is recorded in provenance.");
      return;
    }
    if (!engine.available) {
      setError(`${engine.name} is not available on this host: ${engine.unavailable_reason}`);
      return;
    }
    setBusy(true);
    setError(null);
    setMetrics(null);
    setSummary(null);
    setArtifacts([]);
    try {
      const input =
        source.kind === "file"
          ? { role: "query", file_id: source.file.id }
          : { role: "query", text };
      const created = await api.createRun({
        engine: engine.id,
        params,
        inputs: [input],
        recommendation: detection.recommendation,
        override_reason: engineOverridden ? overrideReason.trim() : undefined,
      });
      setRun(created);
      setPhase("result");
      setProgress({ pct: 0, message: "Queued" });
      watchRun(created.id);
      refreshRecent();
    } catch (e) {
      if (e instanceof ApiError) setError(`${e.message}${e.detail ? `: ${e.detail}` : ""}`);
      else setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const openRun = async (r: Run) => {
    stopWatching();
    setError(null);
    setRun(r);
    setDetection(null);
    setEngineId(r.engine);
    setPhase("result");
    setProgress(
      r.status === "succeeded" ? { pct: 100, message: "Complete" } : { pct: 0, message: r.status },
    );
    if (r.status === "succeeded") await loadArtifacts(r);
    else if (r.status === "queued" || r.status === "running") watchRun(r.id);
  };

  const rerun = async () => {
    if (!run) return;
    try {
      const created = await api.rerun(run.id);
      setRun(created);
      setArtifacts([]);
      setMetrics(null);
      setSummary(null);
      setProgress({ pct: 0, message: "Queued" });
      watchRun(created.id);
      refreshRecent();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : (e as Error).message);
    }
  };

  const reset = () => {
    stopWatching();
    setPhase("input");
    setDetection(null);
    setRun(null);
    setArtifacts([]);
    setMetrics(null);
    setSummary(null);
    setProgress(null);
    setError(null);
    setOverrideReason("");
  };

  const alignment = artifacts.find((a) => a.role === "alignment");
  const isPairwise = Boolean(metrics) || Boolean(engine?.capabilities.includes("pairwise"));

  return (
    <div className="app">
      <header className="app-header">
        <div className="brand">
          <svg viewBox="0 0 64 64" width="34" height="34" aria-hidden="true">
            <rect width="64" height="64" rx="14" fill="#0f172a" />
            <path d="M14 18c8 0 8 28 18 28s10-28 18-28" fill="none" stroke="#2dd4bf" strokeWidth="5" strokeLinecap="round" />
            <path d="M14 46c8 0 8-28 18-28s10 28 18 28" fill="none" stroke="#f59e0b" strokeWidth="5" strokeLinecap="round" opacity="0.85" />
          </svg>
          <div>
            <h1>SEQ-HELIX</h1>
            <p className="tagline">Sequence alignment workspace</p>
          </div>
        </div>
        <div className="header-actions">
          <div className="key-wrap">
            <button
              type="button"
              className="ghost small"
              aria-expanded={keyOpen}
              onClick={() => {
                setKeyValue(getApiKey());
                setKeyOpen((v) => !v);
              }}
            >
              {getApiKey() ? "API key set" : "API key"}
            </button>
            {keyOpen && (
              <div className="key-pop" role="dialog" aria-label="API key">
                <label className="field">
                  <span>API key</span>
                  <input
                    type="password"
                    autoComplete="off"
                    value={keyValue}
                    onChange={(e) => setKeyValue(e.target.value)}
                    placeholder="Required only when the server enables auth"
                  />
                </label>
                <p className="muted small">
                  Kept in this browser. Only needed when the service runs with{" "}
                  <code>SEQAL_AUTH_MODE=api_key</code>.
                </p>
                <div className="button-row">
                  <button
                    type="button"
                    onClick={() => {
                      setApiKey(keyValue);
                      window.location.reload();
                    }}
                  >
                    Save &amp; reload
                  </button>
                  <button
                    type="button"
                    className="ghost"
                    onClick={() => {
                      setApiKey("");
                      window.location.reload();
                    }}
                  >
                    Clear
                  </button>
                </div>
              </div>
            )}
          </div>
          <div className="ruo-badge" role="note">
            Research use only · not for clinical diagnosis
          </div>
        </div>
      </header>

      <div className="layout">
        <main className="workspace">
          <Stepper phase={phase} />
          {error && (
            <div className="notice error" role="alert">
              <span>{error}</span>
              <button type="button" className="ghost" onClick={() => setError(null)} aria-label="Dismiss error">
                ✕
              </button>
            </div>
          )}

          {phase === "input" && (
            <InputStep
              text={text}
              setText={setText}
              examples={examples}
              busy={busy}
              detecting={detecting}
              onDetect={handleDetectText}
              onUpload={handleUpload}
              onExample={handleExample}
            />
          )}

          {phase === "configure" && detection && (
            <ConfigureStep
              detection={detection}
              engines={engines}
              engine={engine}
              engineId={engineId}
              onEngine={chooseEngine}
              presetName={presetName}
              onPreset={choosePreset}
              params={params}
              setParams={setParams}
              engineOverridden={engineOverridden}
              overrideReason={overrideReason}
              setOverrideReason={setOverrideReason}
              sourceLabel={
                source.kind === "file" ? source.file.original_name ?? "uploaded file" : "pasted sequences"
              }
              onRun={startRun}
              busy={busy}
              onBack={() => setPhase("input")}
            />
          )}

          {phase === "result" && run && (
            <ResultStep
              run={run}
              progress={progress}
              engine={engine}
              artifacts={artifacts}
              alignment={alignment}
              metrics={metrics}
              summary={summary}
              isPairwise={isPairwise}
              onReset={reset}
              onRerun={rerun}
              onError={setError}
            />
          )}
        </main>

        <aside className="sidebar" aria-label="Recent runs">
          <h2>Recent runs</h2>
          {recent.length === 0 ? (
            <p className="muted small">No runs yet.</p>
          ) : (
            <ul className="run-list">
              {recent.map((r) => (
                <li key={r.id}>
                  <button
                    type="button"
                    className={`run-item ${run?.id === r.id ? "active" : ""}`}
                    onClick={() => openRun(r)}
                  >
                    <span className="run-engine">{r.engine}</span>
                    <span className={`status status-${r.status}`}>{r.status}</span>
                    <span className="muted small">{new Date(r.created_at).toLocaleString()}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="sidebar-foot">
            <a href="/api/docs" target="_blank" rel="noreferrer">
              API documentation
            </a>
            <span className="muted small">v0.1.0 · Apache-2.0</span>
            <span className="muted small">Developed by Dr Prabath Jayathissa</span>
            <span className="muted small">University of Applied Sciences Technikum Wien</span>
          </div>
        </aside>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ steps

function Stepper({ phase }: { phase: Phase }) {
  const steps = [
    { id: "input", label: "Input" },
    { id: "configure", label: "Configure" },
    { id: "result", label: "Results" },
  ];
  const order = ["input", "configure", "result"];
  const current = order.indexOf(phase);
  return (
    <ol className="stepper">
      {steps.map((s, i) => (
        <li key={s.id} className={i === current ? "current" : i < current ? "done" : ""}>
          <span className="step-index">{i + 1}</span>
          {s.label}
        </li>
      ))}
    </ol>
  );
}

interface InputProps {
  text: string;
  setText: (t: string) => void;
  examples: FileObject[];
  busy: boolean;
  detecting: boolean;
  onDetect: () => void;
  onUpload: (f: File) => void;
  onExample: (f: FileObject) => void;
}

function InputStep({ text, setText, examples, busy, detecting, onDetect, onUpload, onExample }: InputProps) {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [loaded, setLoaded] = useState<Record<string, string>>({});

  const loadExampleText = async (file: FileObject) => {
    if (loaded[file.id]) {
      setText(loaded[file.id]);
      return;
    }
    const t = await api.fileText(file.id);
    setLoaded((prev) => ({ ...prev, [file.id]: t }));
    setText(t);
  };

  return (
    <section className="card">
      <h2>Add sequences</h2>
      <p className="muted">
        Paste FASTA or FASTQ, drop a file, or start from an example. Phase 1 accepts plain or
        gzip-compressed FASTA/FASTQ. Use at least two sequences.
      </p>

      <div
        className={`dropzone ${dragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const f = e.dataTransfer.files?.[0];
          if (f) onUpload(f);
        }}
      >
        <div>
          <strong>Drop a FASTA/FASTQ file</strong>
          <p className="muted small">.fa .fasta .fna .faa .fq .fastq, optionally .gz</p>
        </div>
        <button type="button" className="secondary" onClick={() => fileRef.current?.click()} disabled={busy}>
          Choose file…
        </button>
        <input
          ref={fileRef}
          type="file"
          hidden
          accept=".fa,.fasta,.fna,.faa,.fq,.fastq,.gz,.txt"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) onUpload(f);
            e.currentTarget.value = "";
          }}
        />
      </div>

      <div className="or"><span>or paste</span></div>

      <label className="sr-only" htmlFor="paste">
        Sequence text
      </label>
      <textarea
        id="paste"
        className="paste"
        placeholder={">seq1\nACGTACGTACGT\n>seq2\nACGTTACGT\n"}
        value={text}
        onChange={(e) => setText(e.target.value)}
        spellCheck={false}
        rows={9}
      />
      <div className="button-row right">
        {text && (
          <button type="button" className="ghost" onClick={() => setText("")}>
            Clear
          </button>
        )}
        <button type="button" className="primary" onClick={onDetect} disabled={detecting || !text.trim()}>
          {detecting ? "Analysing…" : "Detect & continue"}
        </button>
      </div>

      {examples.length > 0 && (
        <>
          <h3>Example datasets</h3>
          <p className="muted small">
            Real sequences (UniProt / NCBI RefSeq) bundled for exploration. Selecting one loads it into
            the editor and detects its format.
          </p>
          <div className="chips">
            {examples.map((f) => (
              <button
                key={f.id}
                type="button"
                className={`chip ${f.original_name?.includes(EXAMPLE_HINT) ? "" : ""}`}
                onClick={async () => {
                  await loadExampleText(f);
                  onExample(f);
                }}
                disabled={busy}
                title={`${f.total_bases.toLocaleString()} residues`}
              >
                <span>{f.original_name}</span>
                <span className="muted small">
                  {f.n_records} seqs · {f.molecule}
                </span>
              </button>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

interface ConfigureProps {
  detection: Detection;
  engines: EngineInfo[];
  engine: EngineInfo | undefined;
  engineId: string;
  onEngine: (id: string) => void;
  presetName: string | null;
  onPreset: (name: string) => void;
  params: Record<string, unknown>;
  setParams: (p: Record<string, unknown>) => void;
  engineOverridden: boolean;
  overrideReason: string;
  setOverrideReason: (s: string) => void;
  sourceLabel: string;
  onRun: () => void;
  busy: boolean;
  onBack: () => void;
}

function ConfigureStep(p: ConfigureProps) {
  const { detection } = p;
  const rec = detection.recommendation;
  return (
    <section className="card">
      <h2>Review detection</h2>

      <div className="detect-grid">
        <Fact label="Format" value={detection.format.toUpperCase()} />
        <Fact label="Molecule" value={detection.molecule} />
        <Fact label="Sequences" value={String(detection.n_records)} />
        <Fact
          label="Lengths"
          value={`${detection.lengths.min.toLocaleString()}–${detection.lengths.max.toLocaleString()} ${
            detection.molecule === "protein" ? "aa" : "bp"
          }`}
        />
        <Fact label="Total residues" value={detection.lengths.total_bases.toLocaleString()} />
        <Fact label="Source" value={p.sourceLabel} />
      </div>

      <details className="evidence">
        <summary>How this was detected</summary>
        <ul>
          {detection.evidence.map((e, i) => (
            <li key={i}>{e}</li>
          ))}
        </ul>
      </details>

      <div className="recommendation">
        <h3>Recommended approach</h3>
        <p>{rec.why}</p>
        {rec.warnings.length > 0 && (
          <ul className="warnings">
            {rec.warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        )}
        {rec.alternatives.length > 0 && (
          <p className="muted small">
            Alternatives:{" "}
            {rec.alternatives.map((a) => `${a.engine} (${a.preset}) — ${a.why}`).join(" · ")}
          </p>
        )}
      </div>

      <h3>Engine</h3>
      <div className="engine-grid" role="radiogroup" aria-label="Alignment engine">
        {p.engines.map((e) => {
          const suitable =
            detection.n_records === 1 ||
            (detection.n_records === 2 && e.capabilities.includes("pairwise")) ||
            (detection.n_records > 2 && e.capabilities.includes("msa"));
          return (
            <button
              key={e.id}
              type="button"
              role="radio"
              aria-checked={p.engineId === e.id}
              className={`engine-option ${p.engineId === e.id ? "active" : ""}`}
              onClick={() => p.onEngine(e.id)}
              disabled={!e.available || !suitable}
              title={
                !suitable
                  ? `Not suitable for ${detection.n_records} sequences`
                  : !e.available
                    ? e.unavailable_reason
                    : e.name
              }
            >
              <strong>{e.name}</strong>
              <span className="muted small">
                {e.resolved_version ?? e.version_pin} · {e.licence.spdx}
                {!e.available && " · unavailable"}
              </span>
              {e.id === rec.engine && <span className="rec-tag">recommended</span>}
            </button>
          );
        })}
      </div>

      {p.engine && (
        <>
          {Object.keys(p.engine.presets).length > 0 && (
            <div className="preset-row">
              <label htmlFor="preset">Preset</label>
              <select
                id="preset"
                value={p.presetName ?? ""}
                onChange={(e) => p.onPreset(e.target.value)}
              >
                {Object.entries(p.engine.presets).map(([name, preset]) => (
                  <option key={name} value={name}>
                    {name} — {preset.description}
                  </option>
                ))}
              </select>
            </div>
          )}

          <details open>
            <summary>Parameters</summary>
            <ParamForm
              schema={p.engine.params_schema as never}
              values={p.params}
              onChange={p.setParams}
            />
          </details>

          {p.engineOverridden && (
            <div className="override">
              <label htmlFor="override">
                You chose {p.engine.name} instead of the recommended {rec.engine}. Why? (required, stored
                in provenance)
              </label>
              <textarea
                id="override"
                rows={2}
                value={p.overrideReason}
                onChange={(e) => p.setOverrideReason(e.target.value)}
                placeholder="e.g. cross-checking gap placement with a second engine"
              />
            </div>
          )}

          <p className="muted small">
            Citation: {p.engine.citation}
          </p>
        </>
      )}

      <div className="button-row right">
        <button type="button" className="ghost" onClick={p.onBack}>
          Back
        </button>
        <button
          type="button"
          className="primary"
          onClick={p.onRun}
          disabled={p.busy || !p.engine?.available || (p.engineOverridden && !p.overrideReason.trim())}
        >
          Run alignment
        </button>
      </div>
    </section>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="fact">
      <span className="muted small">{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

const EXPORT_FORMATS = ["fasta", "clustal", "stockholm", "phylip", "csv", "svg", "png", "pdf"] as const;

interface ResultProps {
  run: Run;
  progress: { pct: number; message: string } | null;
  engine: EngineInfo | undefined;
  artifacts: Artifact[];
  alignment: Artifact | undefined;
  metrics: PairwiseMetrics | null;
  summary: MsaSummary | null;
  isPairwise: boolean;
  onReset: () => void;
  onRerun: () => void;
  onError: (s: string) => void;
}

function ResultStep(p: ResultProps) {
  const { run, alignment, metrics, summary } = p;
  const finished = run.status === "succeeded";
  const failed = run.status === "failed" || run.status === "cancelled";
  const molecule = (alignment?.metadata?.molecule as MsaSummary["molecule"]) ?? null;
  const [exporting, setExporting] = useState<string | null>(null);

  const doExport = async (fmt: string) => {
    if (!alignment) return;
    setExporting(fmt);
    try {
      const blob = await api.exportArtifact(alignment.id, fmt);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${run.engine}-${run.id.slice(0, 8)}.${fmt === "fasta" ? "fasta" : fmt}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      p.onError(e instanceof ApiError ? `${e.message}: ${e.detail}` : (e as Error).message);
    } finally {
      setExporting(null);
    }
  };

  return (
    <>
      <section className="card">
        <div className="row-between">
          <div>
            <h2>
              {run.engine} {run.engine_version && <span className="muted">· {run.engine_version}</span>}
            </h2>
            <p className="muted small mono">{run.id}</p>
          </div>
          <span className={`status status-${run.status}`}>{run.status}</span>
        </div>

        {!finished && !failed && (
          <div className="progress" role="progressbar" aria-valuenow={p.progress?.pct ?? 0} aria-valuemin={0} aria-valuemax={100}>
            <div className="progress-bar">
              <div className="progress-fill" style={{ width: `${p.progress?.pct ?? 3}%` }} />
            </div>
            <p className="muted small">
              {p.progress?.message ?? "Waiting for the executor…"} ({p.progress?.pct ?? 0}%)
            </p>
          </div>
        )}

        {failed && (
          <div className="notice error" role="alert">
            <strong>{run.error?.message ?? "The run failed."}</strong>
            {run.error?.hint && <p>{run.error.hint}</p>}
            {run.error?.stderr_tail && (
              <details>
                <summary>Engine stderr</summary>
                <pre className="code-block small">{run.error.stderr_tail}</pre>
              </details>
            )}
          </div>
        )}

        {finished && alignment && (
          <>
            {p.isPairwise || metrics ? (
              <PairwiseViewer artifactId={alignment.id} molecule={molecule} metrics={metrics} />
            ) : (
              <MsaViewer
                artifactId={alignment.id}
                nRows={Number(alignment.metadata.n_rows ?? 0)}
                nCols={Number(alignment.metadata.n_cols ?? 0)}
                molecule={molecule}
              />
            )}
          </>
        )}

        <div className="button-row">
          <button type="button" className="ghost" onClick={p.onReset}>
            New alignment
          </button>
          {finished && (
            <>
              <button type="button" className="secondary" onClick={p.onRerun}>
                Re-run with same settings
              </button>
            </>
          )}
        </div>
      </section>

      {summary && (
        <section className="card">
          <h3>Alignment summary</h3>
          <div className="detect-grid">
            <Fact label="Rows" value={summary.n_rows.toLocaleString()} />
            <Fact label="Columns" value={summary.n_cols.toLocaleString()} />
            <Fact label="Variable sites" value={summary.variable_sites.toLocaleString()} />
            <Fact label="Overall gap fraction" value={`${(summary.gap_fraction_overall * 100).toFixed(1)}%`} />
            <Fact label="Molecule" value={summary.molecule} />
          </div>
          <h4>Identity to consensus</h4>
          <div className="identity-bars">
            {(summary.identities ?? []).map((v, i) => (
              <div className="identity-bar" key={i}>
                <div className="bar-track">
                  <div className="bar-fill" style={{ width: `${Math.max(v * 100, 1)}%` }} />
                </div>
                <span className="mono small">
                  {(summary.sequence_ids?.[i] ?? String(i + 1)).slice(0, 24)}: {(v * 100).toFixed(1)}%
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      {finished && alignment && (
        <section className="card">
          <h3>Export</h3>
          <p className="muted small">
            Exports are rendered from the stored alignment artifact. Formats below are generated by SEQ-HELIX
            from that exact result.
          </p>
          <div className="chips">
            {EXPORT_FORMATS.map((fmt) => (
              <button
                key={fmt}
                type="button"
                className="chip"
                onClick={() => doExport(fmt)}
                disabled={exporting !== null}
              >
                {exporting === fmt ? "Preparing…" : fmt.toUpperCase()}
              </button>
            ))}
          </div>
          <h4>Artifacts</h4>
          <table className="table compact">
            <thead>
              <tr>
                <th>Role</th>
                <th>Format</th>
                <th>File</th>
                <th>Size</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {p.artifacts.map((a) => (
                <tr key={a.id}>
                  <td>{a.role}</td>
                  <td>{a.format}</td>
                  <td className="mono small">{a.filename}</td>
                  <td>{humanBytes(a.size_bytes)}</td>
                  <td>
                    <a href={a.content_url} download={a.filename}>
                      download
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {finished && <section className="card"><ProvenancePanel runId={run.id} /></section>}
    </>
  );
}
