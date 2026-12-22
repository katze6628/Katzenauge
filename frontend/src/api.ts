/** Types and calls for the backend. The full contract is at /api/openapi.json. */
import { QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

export type Theme = "dark" | "light" | "system";

export interface Limits { max_minutes: number; max_sources: number; max_tasks: number; max_depth: number }
export type SourceKey = "abuseipdb_key" | "certspotter_key" | "brave_key";

export interface Settings {
  appearance: { theme: Theme };
  ai: {
    base_url: string;
    model: string | null;
    temperature: number;
    context_tokens: number;
    timeout_seconds: number;
    vision: "auto" | "on" | "off";
  };
  research: Limits;
  /** True when a key is saved. The key itself is never sent to the browser. */
  sources: Record<SourceKey, boolean> & { searxng_url: string | null };
  export: { paper: "A4" | "Letter"; include_source_text: boolean };
  privacy: { activity_retention_days: number };
  logging: { level: "DEBUG" | "INFO" | "WARNING" | "ERROR" };
}

export interface Model {
  name: string;
  size_bytes: number;
  parameter_size: string | null;
  quantization: string | null;
  context_length: number | null;
  capabilities: string[];
  runs_locally: boolean;
}

export interface AIStatus {
  state:
    | "ready" | "not_installed" | "not_running" | "no_models" | "no_model_selected"
    | "model_missing" | "model_blocked" | "error";
  title: string;
  message: string;
  version: string | null;
  active_model: string | null;
  vision: boolean;
  models: Model[];
}

export interface AITest {
  ok: boolean;
  message: string;
  duration_ms: number | null;
  gpu_fraction: number | null;
}

export interface Module {
  id: string;
  name: string;
  summary: string;
  capabilities: string[];
  stage: number;
  available: boolean;
}

export interface Check {
  id: string;
  label: string;
  status: "ok" | "attention" | "problem";
  message: string;
  fix: string | null;
}

export interface Storage { data_dir: string; database_bytes: number; log_file: string }
export interface Activity { id: number; at: string; action: string; detail: Record<string, unknown> }

export type Scope = "quick" | "full";
export interface Target { type: "domain" | "ip" | "document" | "image" | "page" | "search" | "username"; value: string }
export type Purpose = "own" | "authorized" | "organization";

export interface FileInfo {
  id: string;
  name: string;
  kind: "document" | "image";
  format: string;
  size: number;
  sha256: string;
  views: ("original" | "preview" | "ela")[];
}

export async function uploadFile(file: File): Promise<FileInfo> {
  let response: Response;
  try {
    response = await fetch(`/api/v1/files?name=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: { "X-Katzenauge": "1", "Content-Type": "application/octet-stream" },
      body: file,
    });
  } catch {
    throw new ApiError("Katzenauge is not answering. Check that it is still running in the terminal.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(`${file.name}: ${data?.error?.message ?? `upload failed (${response.status})`}`);
  return data as FileInfo;
}

export const fileView = (id: string, view: FileInfo["views"][number]) => `/api/v1/files/${id}/view/${view}`;

export interface PlannedStep { step: string; title: string; contacts: string; ready: boolean; missing: "key" | "ai" | "vision" | null }
export interface Plan {
  targets: Target[];
  problems: { text: string; message: string }[];
  groups: { target_type: Target["type"]; targets: string[]; follow_up: boolean; steps: PlannedStep[] }[];
}

export type InvestigationStatus = "running" | "pausing" | "paused" | "completed" | "cancelled";

export interface Summary {
  id: string;
  name: string;
  objective: string;
  starting_points: Target[];
  status: InvestigationStatus;
  note: string | null;
  created_at: string;
  finished_at: string | null;
  evidence_count: number;
  steps_total: number;
  steps_ended: number;
  steps_failed: number;
}

export interface Task {
  id: number;
  label: string;
  step: string;
  title: string;
  contacts: string;
  target: string;
  depth: number;
  status: "pending" | "running" | "waiting" | "done" | "failed" | "skipped";
  attempts: number;
  message: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export type Level = "high" | "medium" | "low";
export interface Entity { type: string; value: string }

export interface Evidence {
  id: string;
  task_id: number;
  topic: string;
  statement: string;
  meaning: string;
  nature: "observed" | "reported" | "interpretation" | "hypothesis";
  verification: "single_source" | "corroborated" | "disputed";
  confidence: Level;
  reliability: Level;
  source_name: string;
  source_url: string | null;
  method: string;
  excerpt: string;
  events: { date: string; label: string }[];
  retrieved_at: string;
  entities: Entity[];
}

export interface Relation { source: Entity; type: string; target: Entity; evidence: string }

export interface Investigation extends Summary {
  purpose: Purpose | null;
  scope: Scope;
  limits: Limits;
  active_seconds: number;
  tasks: Task[];
  evidence: Evidence[];
  relations: Relation[];
  files: FileInfo[];
  use_ai: boolean;
  ai_model: string | null;
  links: SourceLink[];
  conclusions: Conclusion[];
  analysis: { open_questions: string[]; rejected: number; left_out: number } | null;
}

export interface SourceLink { kind: "supports" | "contradicts" | "connects"; title: string; explanation: string; evidence: string[] }

export interface Conclusion {
  kind: "summary" | "interpretation" | "hypothesis";
  origin: "ai" | "rule";
  statement: string;
  detail: string;
  evidence: string[];
  confidence: Level;
}

export interface Advice {
  understanding: string;
  cannot_answer: string;
  steps: { step: string; keep: boolean; reason: string }[];
}

export interface RecentEvidence {
  investigation_id: string; investigation_name: string; id: string; statement: string; retrieved_at: string;
}

export class ApiError extends Error {}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers: { "X-Katzenauge": "1", "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Katzenauge is not answering. Check that it is still running in the terminal.");
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(data?.error?.message ?? `The request failed (${response.status}).`);
  }
  return data as T;
}

/** Keys are written as text (or null to remove them) but read back as true or false. */
export type SettingsChange<S extends keyof Settings> =
  S extends "sources" ? Partial<Record<SourceKey | "searxng_url", string | null>> : Partial<Settings[S]>;

export const createQueryClient = () =>
  new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 5_000 } } });

export const useSettings = () =>
  useQuery({ queryKey: ["settings"], queryFn: () => api<Settings>("/settings") });
export const useAIStatus = () =>
  useQuery({ queryKey: ["ai"], queryFn: () => api<AIStatus>("/ai/status"), refetchInterval: 15_000 });
export const useModules = () =>
  useQuery({ queryKey: ["modules"], queryFn: () => api<Module[]>("/modules") });
export const useChecks = () =>
  useQuery({ queryKey: ["checks"], queryFn: () => api<Check[]>("/diagnostics") });
export const useStorage = () =>
  useQuery({ queryKey: ["storage"], queryFn: () => api<Storage>("/storage") });
export const useActivity = () =>
  useQuery({ queryKey: ["activity"], queryFn: () => api<Activity[]>("/activity?limit=30") });

export const useInvestigations = () =>
  useQuery({
    queryKey: ["investigations"],
    queryFn: () => api<Summary[]>("/investigations"),
    refetchInterval: (query) =>
      query.state.data?.some((item) => ["running", "pausing"].includes(item.status)) ? 2_000 : false,
  });
export const useRecentEvidence = () =>
  useQuery({ queryKey: ["recent"], queryFn: () => api<RecentEvidence[]>("/evidence/recent?limit=4") });

/** One investigation, kept up to date by the server while it runs. */
export function useInvestigation(id: string) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["investigation", id],
    queryFn: () => api<Investigation>(`/investigations/${id}`),
  });
  const live = query.data ? ["running", "pausing"].includes(query.data.status) : false;
  useEffect(() => {
    if (!live) return;
    const stream = new EventSource(`/api/v1/investigations/${id}/events`);
    stream.onmessage = () => client.invalidateQueries({ queryKey: ["investigation", id] });
    return () => {
      stream.close();
      client.invalidateQueries({ queryKey: ["investigations"] });
      client.invalidateQueries({ queryKey: ["recent"] });
    };
  }, [client, id, live]);
  return query;
}

export function useSaveSettings<S extends keyof Settings>(section: S) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (changes: SettingsChange<S>) =>
      api<Settings>(`/settings/${section}`, "PATCH", changes),
    onSuccess: (settings) => {
      client.setQueryData(["settings"], settings);
      for (const key of ["ai", "checks", "activity"]) client.invalidateQueries({ queryKey: [key] });
    },
  });
}
