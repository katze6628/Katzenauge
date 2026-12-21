import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createQueryClient } from "./api";
import { App } from "./App";
import { destinations } from "./navigation";

const model = (name: string, extra = {}) => ({
  name, size_bytes: 5e9, parameter_size: "8B", quantization: null, context_length: 8192,
  capabilities: ["completion"], runs_locally: true, ...extra,
});

let replies: Record<string, unknown>;
let sent: { url: string; method: string; body: unknown }[];

beforeEach(() => {
  sent = [];
  replies = {
    "/settings": {
      appearance: { theme: "dark" },
      ai: { base_url: "http://127.0.0.1:11434", model: null, temperature: 0.2, context_tokens: 8192, timeout_seconds: 180, vision: "auto" },
      research: { max_minutes: 30, max_sources: 60, max_tasks: 80, max_depth: 3 },
      privacy: { activity_retention_days: 90 }, logging: { level: "INFO" },
    },
    "/ai/status": {
      state: "no_model_selected", title: "Choose an AI model", message: "Pick one.", version: "1",
      active_model: null, vision: false,
      models: [model("small:8b"), model("far:cloud", { runs_locally: false })],
    },
    "/modules": [], "/diagnostics": [], "/activity?limit=30": [],
    "/storage": { data_dir: "/x", database_bytes: 1, log_file: "/x/log" },
  };
  window.scrollTo = vi.fn() as never;
  window.matchMedia = vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })) as never;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = url.replace("/api/v1", "");
    const method = init.method ?? "GET";
    if (method !== "GET") sent.push({ url: path, method, body: init.body && JSON.parse(String(init.body)) });
    const reply = method === "PATCH" ? (replies.patch ?? replies["/settings"]) : replies[path];
    const failed = reply !== null && typeof reply === "object" && "error" in reply;
    return new Response(JSON.stringify(reply ?? null), { status: failed ? 422 : 200 });
  });
});
afterEach(() => { cleanup(); localStorage.clear(); });

const open = (path: string) =>
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
    </QueryClientProvider>,
  );

test("every sidebar entry opens a page, and unfinished ones say so", async () => {
  open("/");
  const nav = screen.getByRole("navigation", { name: "Main" });
  for (const entry of destinations) {
    const name = entry.planned ? `${entry.label}, planned` : entry.label;
    await userEvent.click(within(nav).getByRole("link", { name }));
    await screen.findByRole("heading", { level: 1, name: entry.path === "/" ? /surface/ : entry.label });
    expect(screen.queryByText(/not built yet/) !== null).toBe(Boolean(entry.planned));
  }
});

test("a collapsed sidebar keeps its names and is remembered", async () => {
  const first = open("/");
  await userEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
  first.unmount();
  open("/");
  expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Settings" })).toBeTruthy();
});

test("choosing a model saves it, and remote models cannot be chosen", async () => {
  open("/settings/ai");
  await userEvent.click(await screen.findByRole("radio", { name: /small:8b/ }));
  expect(sent).toEqual([{ url: "/settings/ai", method: "PATCH", body: { model: "small:8b" } }]);
  expect(screen.getByRole<HTMLInputElement>("radio", { name: /far:cloud/ }).disabled).toBe(true);
});

test("only changed limits are sent", async () => {
  open("/settings/limits");
  const field = await screen.findByLabelText("Sources");
  await userEvent.clear(field);
  await userEvent.type(field, "25");
  await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(sent[0]?.body).toEqual({ max_sources: 25 });
});

test("a refused change shows the reason", async () => {
  replies.patch = { error: { code: "x", message: "This model is blocked." } };
  open("/settings/ai");
  await userEvent.click(await screen.findByRole("radio", { name: /small:8b/ }));
  expect((await screen.findByRole("alert")).textContent).toContain("This model is blocked.");
});
