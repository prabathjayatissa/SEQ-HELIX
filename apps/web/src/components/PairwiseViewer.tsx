import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { Molecule, PairwiseMetrics, WindowData } from "../types";

const BLOCK = 60;

interface Props {
  artifactId: string;
  molecule: Molecule | null;
  metrics: PairwiseMetrics | null;
}

export function PairwiseViewer({ artifactId, metrics }: Props) {
  const [data, setData] = useState<WindowData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setError(null);
    api
      .window(artifactId, 0, 2, 0, 20000)
      .then((w) => alive && setData(w))
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [artifactId]);

  const blocks = useMemo(() => {
    if (!data || data.rows.length < 2) return [];
    const a = data.rows[0].seq;
    const b = data.rows[1].seq;
    const out: Array<{ start: number; a: string; b: string; mid: string }> = [];
    for (let i = 0; i < a.length; i += BLOCK) {
      const segA = a.slice(i, i + BLOCK);
      const segB = b.slice(i, i + BLOCK);
      let mid = "";
      for (let j = 0; j < segA.length; j++) {
        if (segA[j] === "-" || segB[j] === "-") mid += " ";
        else mid += segA[j].toUpperCase() === segB[j].toUpperCase() ? "|" : "·";
      }
      out.push({ start: i, a: segA, b: segB, mid });
    }
    return out;
  }, [data]);

  if (error) return <div className="notice error">{error}</div>;
  if (!data) return <div className="notice">Loading alignment…</div>;

  const [q, t] = data.rows;

  const colorFor = (a: string, b: string) => {
    if (a === "-" || b === "-") return "gap";
    if (a.toUpperCase() === b.toUpperCase()) return "same";
    return "diff";
  };

  return (
    <div className="pairwise">
      {metrics && <MetricsBar metrics={metrics} />}
      <div className="pairwise-scroll">
        <div className="pairwise-table" role="table" aria-label="Pairwise alignment">
          <div className="pairwise-head" role="row">
            <span className="pairwise-id">{q.id}</span>
            <span className="muted">{q.seq.replace(/-/g, "").length} positions, gaps shown as “-”</span>
          </div>
          {blocks.map((b) => (
            <div key={b.start} className="pairwise-block">
              <div className="pairwise-ruler">
                <span>{b.start + 1}</span>
                <span>{b.start + b.a.length}</span>
              </div>
              <div className="pairwise-row">
                <span className="pairwise-id" title={q.id}>
                  {truncate(q.id)}
                </span>
                <span className="seq">
                  {[...b.a].map((ch, i) => (
                    <span key={i} className={`nt ${colorFor(ch, b.b[i])}`}>
                      {ch}
                    </span>
                  ))}
                </span>
              </div>
              <div className="pairwise-row mid">
                <span className="pairwise-id" />
                <span className="seq">{b.mid}</span>
              </div>
              <div className="pairwise-row">
                <span className="pairwise-id" title={t.id}>
                  {truncate(t.id)}
                </span>
                <span className="seq">
                  {[...b.b].map((ch, i) => (
                    <span key={i} className={`nt ${colorFor(b.a[i], ch)}`}>
                      {ch}
                    </span>
                  ))}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
      {metrics?.mode_note && <p className="muted small">{metrics.mode_note}</p>}
    </div>
  );
}

function truncate(id: string) {
  return id.length > 18 ? `${id.slice(0, 17)}…` : id;
}

function MetricsBar({ metrics }: { metrics: PairwiseMetrics }) {
  const pct = (v: number) => `${(v * 100).toFixed(1)}%`;
  return (
    <div className="metrics">
      <Metric label="Score" value={metrics.score.toLocaleString()} />
      <Metric label="Identity" value={pct(metrics.identity)} hint="identical columns / aligned columns" />
      <Metric
        label="Identity (no gaps)"
        value={pct(metrics.identity_excluding_gaps)}
        hint="identical columns / columns where both sequences have a residue"
      />
      <Metric label="Gap columns" value={metrics.gap_columns.toLocaleString()} />
      <Metric label="Length" value={`${metrics.query_length} / ${metrics.target_length}`} />
      <Metric label="Mode" value={metrics.mode} />
      <Metric label="Matrix" value={metrics.matrix} />
      <Metric label="Engine" value={`${metrics.engine} ${metrics.engine_version}`} />
      {metrics.evalue === null ? (
        <Metric label="E-value" value="not computed" hint={metrics.evalue_note} />
      ) : (
        <Metric label="E-value" value={metrics.evalue.toExponential(2)} />
      )}
    </div>
  );
}

function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="metric" title={hint}>
      <span className="metric-label">{label}</span>
      <span className="metric-value">{value}</span>
    </div>
  );
}
