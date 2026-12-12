import type {
  Artifact,
  Detection,
  EngineInfo,
  FileObject,
  PairwiseMetrics,
  Run,
  RunEvent,
  WindowData,
  MsaSummary,
} from "./types";

const BASE = "/api/v1";
const KEY_STORAGE = "seqal.apiKey";

let apiKey = typeof localStorage !== "undefined" ? localStorage.getItem(KEY_STORAGE) ?? "" : "";

export function getApiKey(): string {
  return apiKey;
}

export function setApiKey(value: string): void {
  apiKey = value.trim();
  if (apiKey) localStorage.setItem(KEY_STORAGE, apiKey);
  else localStorage.removeItem(KEY_STORAGE);
}

function withAuth(base: Record<string, string>): Record<string, string> {
  return apiKey ? { ...base, "X-API-Key": apiKey } : base;
}

export class ApiError extends Error {
  status: number;
  code: string;
  hint: string;
  detail: string;

  constructor(status: number, code: string, title: string, detail: string, hint: string) {
    super(title);
    this.status = status;
    this.code = code;
    this.detail = detail;
    this.hint = hint;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = withAuth((init?.headers as Record<string, string> | undefined) ?? {});
  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let body: Record<string, unknown> = {};
    try {
      body = await res.json();
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(
      res.status,
      String(body.code ?? "http.error"),
      String(body.title ?? `Request failed (${res.status})`),
      String(body.detail ?? ""),
      String(body.hint ?? ""),
    );
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  engines: () => request<{ items: EngineInfo[] }>("/engines"),
  detectText: (text: string) =>
    request<Detection>("/detect", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ text }),
    }),
  listFiles: () => request<{ items: FileObject[] }>("/files"),
  examples: () => request<{ items: FileObject[] }>("/examples"),
  detectFile: (fileId: string) => request<Detection>(`/files/${fileId}/detect`, { method: "POST" }),
  upload: async (file: File): Promise<FileObject> => {
    const form = new FormData();
    form.append("file", file);
    return request<FileObject>("/files", { method: "POST", body: form });
  },
  createRun: (payload: Record<string, unknown>) =>
    request<Run>("/runs", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getRun: (runId: string) => request<Run>(`/runs/${runId}`),
  listRuns: (limit = 25) => request<{ items: Run[] }>(`/runs?limit=${limit}`),
  artifacts: (runId: string) => request<{ items: Artifact[] }>(`/runs/${runId}/artifacts`),
  window: (artifactId: string, rowStart: number, rowCount: number, colStart: number, colCount: number) =>
    request<WindowData>(
      `/artifacts/${artifactId}/window?row_start=${rowStart}&row_count=${rowCount}` +
        `&col_start=${colStart}&col_count=${colCount}`,
    ),
  metricJson: async (artifactId: string) =>
    (await fetch(`${BASE}/artifacts/${artifactId}/content`, { headers: withAuth({}) })).json() as Promise<PairwiseMetrics>,
  summaryJson: async (artifactId: string) =>
    (await fetch(`${BASE}/artifacts/${artifactId}/content`, { headers: withAuth({}) })).json() as Promise<MsaSummary>,
  exportArtifact: async (artifactId: string, format: string) => {
    const res = await fetch(`${BASE}/artifacts/${artifactId}/exports`, {
      method: "POST",
      headers: withAuth({ "content-type": "application/json" }),
      body: JSON.stringify({ format }),
    });
    if (!res.ok) {
      let body: Record<string, unknown> = {};
      try {
        body = await res.json();
      } catch {
        /* ignore */
      }
      throw new ApiError(
        res.status,
        String(body.code ?? "export.failed"),
        String(body.title ?? "Export failed"),
        String(body.detail ?? ""),
        String(body.hint ?? ""),
      );
    }
    return res.blob();
  },
  fileText: async (fileId: string) => {
    const res = await fetch(`${BASE}/files/${fileId}/content`, { headers: withAuth({}) });
    if (!res.ok) {
      throw new ApiError(res.status, "file.download", "Could not load the file", fileId, "");
    }
    return res.text();
  },
  provenance: (runId: string) => request<Record<string, unknown>>(`/runs/${runId}/provenance`),
  downloadArtifact: async (artifactId: string, filename: string) => {
    const res = await fetch(`${BASE}/artifacts/${artifactId}/content`, { headers: withAuth({}) });
    if (!res.ok) throw new ApiError(res.status, "artifact.download", "Download failed", filename, "");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  },
  rerun: (runId: string) => request<Run>(`/runs/${runId}/rerun`, { method: "POST" }),
  cancel: (runId: string) => request<Run>(`/runs/${runId}`, { method: "DELETE" }),
};

export function subscribe(runId: string, onEvent: (kind: string, data: RunEvent) => void): () => void {
  // Streamed fetch rather than EventSource so the API key stays in a header instead of a URL.
  const controller = new AbortController();
  let stopped = false;

  const run = async () => {
    const res = await fetch(`${BASE}/runs/${runId}/events`, {
      headers: withAuth({ accept: "text/event-stream" }),
      signal: controller.signal,
    });
    if (!res.ok || !res.body) return;
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (!stopped) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.indexOf("\n\n");
      while (boundary >= 0) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        let kind = "message";
        const data: string[] = [];
        for (const line of frame.split("\n")) {
          if (line.startsWith("event:")) kind = line.slice(6).trim();
          else if (line.startsWith("data:")) data.push(line.slice(5).trim());
        }
        if (kind === "end") {
          stopped = true;
          controller.abort();
          return;
        }
        if (data.length) {
          try {
            onEvent(kind, JSON.parse(data.join("\n")) as RunEvent);
          } catch {
            /* ignore malformed frame */
          }
        }
        boundary = buffer.indexOf("\n\n");
      }
    }
  };

  run().catch(() => {
    /* aborted or network error — the run view polls as a fallback */
  });
  return () => {
    stopped = true;
    controller.abort();
  };
}
