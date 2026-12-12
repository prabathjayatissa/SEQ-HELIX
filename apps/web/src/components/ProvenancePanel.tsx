import { useEffect, useState } from "react";
import { api } from "../api";

interface Props {
  runId: string;
}

export function ProvenancePanel({ runId }: Props) {
  const [doc, setDoc] = useState<Record<string, unknown> | null>(null);
  const [raw, setRaw] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setDoc(null);
    setError(null);
    api
      .provenance(runId)
      .then((d) => alive && setDoc(d))
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [runId]);

  if (error) return <div className="notice error">{error}</div>;
  if (!doc) return <div className="notice">Loading provenance…</div>;

  const engine = (doc.engine ?? {}) as Record<string, unknown>;
  const params = (doc.parameters ?? {}) as Record<string, unknown>;
  const timing = (doc.timing ?? {}) as Record<string, unknown>;
  const outputs = (doc.outputs ?? []) as Array<Record<string, unknown>>;
  const inputs = (doc.inputs ?? []) as Array<Record<string, unknown>>;
  const executor = (doc.executor ?? {}) as Record<string, unknown>;

  const download = () => {
    const blob = new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `provenance-${runId.slice(0, 8)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="provenance">
      <div className="row-between">
        <h4>Provenance</h4>
        <div className="button-row">
          <button type="button" className="ghost" onClick={() => setRaw((v) => !v)}>
            {raw ? "Show summary" : "Show JSON"}
          </button>
          <button type="button" className="ghost" onClick={download}>
            Download JSON
          </button>
        </div>
      </div>

      {raw ? (
        <pre className="code-block" aria-label="Provenance JSON">
          {JSON.stringify(doc, null, 2)}
        </pre>
      ) : (
        <>
          <dl className="kv">
            <dt>Run</dt>
            <dd className="mono">{String(doc.run_id)}</dd>
            <dt>Status</dt>
            <dd>{String(doc.status)}</dd>
            <dt>Engine</dt>
            <dd>
              {String(engine.id)} {String(engine.resolved_version ?? engine.version ?? "")}
            </dd>
            <dt>Licence</dt>
            <dd>{String(engine.licence ?? "—")}</dd>
            <dt>Citation</dt>
            <dd className="small">{String(engine.citation ?? "—")}</dd>
            <dt>Parameters</dt>
            <dd className="mono small">{JSON.stringify(params)}</dd>
            <dt>Parameters SHA-256</dt>
            <dd className="mono small">{String(doc.parameters_sha256 ?? "")}</dd>
            <dt>Started</dt>
            <dd className="small">{String(timing.created ?? "—")}</dd>
            <dt>Finished</dt>
            <dd className="small">{String(timing.finished ?? "—")}</dd>
            <dt>Executor</dt>
            <dd className="small">
              {String(executor.kind ?? "—")} · {String(executor.host ?? "")}
            </dd>
            <dt>Document SHA-256</dt>
            <dd className="mono small">{String(doc.document_sha256 ?? "(computed on request)")}</dd>
          </dl>

          <h5>Inputs</h5>
          <table className="table compact">
            <thead>
              <tr>
                <th>Role</th>
                <th>Format</th>
                <th>Records</th>
                <th>SHA-256</th>
              </tr>
            </thead>
            <tbody>
              {inputs.map((i, idx) => (
                <tr key={idx}>
                  <td>{String(i.role)}</td>
                  <td>{String(i.format)}</td>
                  <td>{String(i.n_records ?? "—")}</td>
                  <td className="mono small">{String(i.sha256 ?? "").slice(0, 16)}…</td>
                </tr>
              ))}
            </tbody>
          </table>

          <h5>Outputs</h5>
          <table className="table compact">
            <thead>
              <tr>
                <th>Role</th>
                <th>Format</th>
                <th>Bytes</th>
                <th>SHA-256</th>
              </tr>
            </thead>
            <tbody>
              {outputs.map((o, idx) => (
                <tr key={idx}>
                  <td>{String(o.role)}</td>
                  <td>{String(o.format)}</td>
                  <td>{Number(o.size_bytes ?? 0).toLocaleString()}</td>
                  <td className="mono small">{String(o.sha256 ?? "").slice(0, 16)}…</td>
                </tr>
              ))}
            </tbody>
          </table>

          {Boolean(doc.override_reason) && (
            <div className="notice">
              <strong>Recommendation overridden.</strong> {String(doc.override_reason)}
            </div>
          )}
          {doc.recommendation ? (
            <details>
              <summary>Engine recommendation recorded at run time</summary>
              <pre className="code-block small">{JSON.stringify(doc.recommendation, null, 2)}</pre>
            </details>
          ) : null}
        </>
      )}
    </div>
  );
}
