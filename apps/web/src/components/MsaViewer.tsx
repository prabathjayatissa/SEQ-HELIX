import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Molecule, WindowData } from "../types";

const CHAR_W = 9;
const ROW_H = 18;
const GUTTER = 150;
const CONS_H = 34;
const CONSENSUS_H = 22;
const RULER_H = 18;
const HEADER = CONS_H + CONSENSUS_H + RULER_H;
const CHUNK_ROWS = 200;
const CHUNK_COLS = 1000;

const NT: Record<string, string> = {
  A: "#15803d", C: "#1d4ed8", G: "#b45309", T: "#b91c1c", U: "#b91c1c",
  "-": "#94a3b8", ".": "#94a3b8", N: "#475569", "?": "#475569",
};
const AA_CLASSES: Array<[string, Set<string>]> = [
  ["#b91c1c", new Set("AVILMFWY".split(""))],
  ["#1d4ed8", new Set("KRH".split(""))],
  ["#15803d", new Set("DE".split(""))],
  ["#6d28d9", new Set("STNQ".split(""))],
  ["#b45309", new Set("CGP".split(""))],
];

function colorFor(ch: string, molecule: Molecule | null, scheme: string, consensusCh?: string): string {
  if (scheme === "identity" && consensusCh) {
    if (ch === "-") return "#cbd5e1";
    return ch.toUpperCase() === consensusCh.toUpperCase() ? "#334155" : "#b91c1c";
  }
  if (!molecule || molecule === "protein" || molecule === "mixed") {
    for (const [color, set] of AA_CLASSES) if (set.has(ch)) return color;
    return "#475569";
  }
  return NT[ch] ?? "#475569";
}

function chunkKey(rs: number, cs: number) {
  return `${rs}:${cs}`;
}

interface Props {
  artifactId: string;
  nRows: number;
  nCols: number;
  molecule: Molecule | null;
}

export function MsaViewer({ artifactId, nRows, nCols, molecule }: Props) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [chunks, setChunks] = useState<Map<string, WindowData>>(new Map());
  const [scroll, setScroll] = useState({ top: 0, left: 0 });
  const [size, setSize] = useState({ width: 800, height: 420 });
  const [scheme, setScheme] = useState<"chemistry" | "clustal" | "identity">("chemistry");
  const inFlight = useRef<Set<string>>(new Set());
  const raf = useRef<number | null>(null);

  useLayoutEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      setSize({ width: el.clientWidth, height: el.clientHeight });
    });
    ro.observe(el);
    setSize({ width: el.clientWidth, height: el.clientHeight });
    return () => ro.disconnect();
  }, []);

  const firstRow = Math.max(0, Math.floor((scroll.top) / ROW_H) - 2);
  const firstCol = Math.max(0, Math.floor(scroll.left / CHAR_W) - 2);
  const rowChunk = Math.floor(firstRow / CHUNK_ROWS) * CHUNK_ROWS;
  const colChunk = Math.floor(firstCol / CHUNK_COLS) * CHUNK_COLS;

  useEffect(() => {
    const needed: Array<[number, number]> = [];
    const lastRow = Math.min(nRows - 1, Math.ceil((scroll.top + size.height) / ROW_H));
    const lastCol = Math.min(nCols - 1, Math.ceil((scroll.left + size.width) / CHAR_W));
    for (let r = rowChunk; r <= lastRow; r += CHUNK_ROWS) {
      for (let c = colChunk - CHUNK_COLS; c <= lastCol; c += CHUNK_COLS) {
        const cc = Math.max(0, Math.floor(c / CHUNK_COLS) * CHUNK_COLS);
        const key = chunkKey(r, cc);
        if (!chunks.has(key) && !inFlight.current.has(key) && r < nRows && cc < nCols) {
          needed.push([r, cc]);
        }
      }
    }
    for (const [r, c] of needed.slice(0, 4)) {
      const key = chunkKey(r, c);
      inFlight.current.add(key);
      api
        .window(artifactId, r, Math.min(CHUNK_ROWS, nRows - r), c, Math.min(CHUNK_COLS, nCols - c))
        .then((data) => {
          setChunks((prev) => {
            const next = new Map(prev);
            next.set(key, data);
            return next;
          });
        })
        .catch(() => undefined)
        .finally(() => inFlight.current.delete(key));
    }
  }, [artifactId, chunks, colChunk, nCols, rowChunk, scroll, size.height, size.width, nRows]);

  const getChar = (r: number, c: number): string | null => {
    const rs = Math.floor(r / CHUNK_ROWS) * CHUNK_ROWS;
    const cs = Math.floor(c / CHUNK_COLS) * CHUNK_COLS;
    const chunk = chunks.get(chunkKey(rs, cs));
    if (!chunk) return null;
    const row = chunk.rows[r - rs];
    if (!row) return null;
    return row.seq[c - cs] ?? null;
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = size.width * dpr;
    canvas.height = size.height * dpr;
    canvas.style.width = `${size.width}px`;
    canvas.style.height = `${size.height}px`;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size.width, size.height);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, size.width, size.height);
    ctx.font = "12px Menlo, Consolas, monospace";
    ctx.textBaseline = "middle";

    const startRow = Math.max(0, Math.floor(scroll.top / ROW_H));
    const endRow = Math.min(nRows, startRow + Math.ceil(size.height / ROW_H));
    const startCol = Math.max(0, Math.floor(scroll.left / CHAR_W));
    const endCol = Math.min(nCols, startCol + Math.ceil((size.width - GUTTER) / CHAR_W));

    // conservation strip
    ctx.fillStyle = "#f1f5f9";
    ctx.fillRect(GUTTER, 0, size.width - GUTTER, CONS_H);
    for (let c = startCol; c < endCol; c++) {
      const v = getConservation(c);
      if (v === null) continue;
      const h = Math.max(2, v * (CONS_H - 8));
      ctx.fillStyle = v > 0.85 ? "#0f766e" : v > 0.6 ? "#14b8a6" : "#99f6e4";
      ctx.fillRect(GUTTER + (c - startCol) * CHAR_W, CONS_H - h, CHAR_W - 1, h);
    }

    // consensus row
    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(GUTTER, CONS_H, size.width - GUTTER, CONSENSUS_H);
    ctx.fillStyle = "#334155";
    for (let c = startCol; c < endCol; c++) {
      const ch = getConsensus(c);
      if (ch) ctx.fillText(ch, GUTTER + (c - startCol) * CHAR_W + 1, CONS_H + CONSENSUS_H / 2);
    }

    // ruler
    const rulerY = CONS_H + CONSENSUS_H;
    ctx.fillStyle = "#64748b";
    ctx.font = "10px Menlo, Consolas, monospace";
    for (let c = startCol; c < endCol; c++) {
      if (c % 10 === 0) {
        ctx.fillRect(GUTTER + (c - startCol) * CHAR_W, rulerY + RULER_H - 6, 1, 6);
      }
      if (c % 50 === 0) {
        ctx.fillText(String(c + 1), GUTTER + (c - startCol) * CHAR_W, rulerY + 5);
      }
    }

    // rows
    ctx.font = "12px Menlo, Consolas, monospace";
    for (let r = startRow; r < endRow; r++) {
      const y = HEADER + (r - startRow) * ROW_H + ROW_H / 2;
      const label = getRowId(r);
      if (r % 2 === 0) {
        ctx.fillStyle = "#fafafa";
        ctx.fillRect(0, y - ROW_H / 2, size.width, ROW_H);
      }
      ctx.fillStyle = "#0f172a";
      ctx.fillText(label.slice(0, 22), 8, y);
      for (let c = startCol; c < endCol; c++) {
        const ch = getChar(r, c);
        if (ch === null) continue;
        const consensusCh = getConsensus(c) ?? "";
        ctx.fillStyle = colorFor(ch, molecule, scheme, consensusCh);
        ctx.fillText(ch === "-" ? "-" : ch, GUTTER + (c - startCol) * CHAR_W + 1, y);
      }
    }

    // gutter separator
    ctx.fillStyle = "#e2e8f0";
    ctx.fillRect(GUTTER - 4, 0, 1, size.height);
  }, [chunks, molecule, nCols, nRows, scheme, scroll, size]);

  const getRowId = (r: number): string => {
    const rs = Math.floor(r / CHUNK_ROWS) * CHUNK_ROWS;
    for (const chunk of chunks.values()) {
      const row = chunk.rows[r - rs];
      if (row) return row.id;
    }
    return "";
  };

  const getConsensus = (c: number): string | null => {
    const cs = Math.floor(c / CHUNK_COLS) * CHUNK_COLS;
    for (let r = 0; r < nRows; r += CHUNK_ROWS) {
      const chunk = chunks.get(chunkKey(r, cs));
      if (chunk) return chunk.consensus[c - cs] ?? null;
    }
    return null;
  };

  const getConservation = (c: number): number | null => {
    const cs = Math.floor(c / CHUNK_COLS) * CHUNK_COLS;
    for (let r = 0; r < nRows; r += CHUNK_ROWS) {
      const chunk = chunks.get(chunkKey(r, cs));
      if (chunk) return chunk.conservation[c - cs] ?? null;
    }
    return null;
  };

  const totalWidth = GUTTER + nCols * CHAR_W;
  const totalHeight = HEADER + nRows * ROW_H;
  const scrollWidth = Math.max(size.width, totalWidth);
  const scrollHeight = Math.max(size.height, totalHeight);

  return (
    <div className="viewer">
      <div className="viewer-toolbar">
        <span className="muted">
          {nRows.toLocaleString()} rows · {nCols.toLocaleString()} columns
        </span>
        <div className="segmented" role="group" aria-label="Colour scheme">
          {(["chemistry", "clustal", "identity"] as const).map((s) => (
            <button
              key={s}
              type="button"
              className={scheme === s ? "active" : ""}
              onClick={() => setScheme(s)}
              aria-pressed={scheme === s}
            >
              {s}
            </button>
          ))}
        </div>
      </div>
      <div
        ref={wrapRef}
        className="viewer-scroll"
        onScroll={(ev) => {
          const el = ev.currentTarget;
          if (raf.current !== null) return;
          raf.current = requestAnimationFrame(() => {
            raf.current = null;
            setScroll({ top: el.scrollTop, left: el.scrollLeft });
          });
        }}
      >
        <div style={{ width: scrollWidth, height: scrollHeight, position: "relative" }}>
          <canvas
            ref={canvasRef}
            role="img"
            aria-label={`Multiple sequence alignment viewer: ${nRows} sequences across ${nCols} columns. Use the export buttons to download a text or image alignment.`}
            style={{ position: "sticky", top: 0, left: 0 }}
          />
        </div>
      </div>
    </div>
  );
}
