/** Types and calls for the backend. The full contract is at /api/openapi.json. */
import { QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

export type Theme = "dark" | "light" | "system";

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
  research: { max_minutes: number; max_sources: number; max_tasks: number; max_depth: number };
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
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(data?.error?.message ?? `The request failed (${response.status}).`);
  }
  return data as T;
}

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

export function useSaveSettings<S extends keyof Settings>(section: S) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (changes: Partial<Settings[S]>) =>
      api<Settings>(`/settings/${section}`, "PATCH", changes),
    onSuccess: (settings) => {
      client.setQueryData(["settings"], settings);
      for (const key of ["ai", "checks", "activity"]) client.invalidateQueries({ queryKey: [key] });
    },
  });
}
