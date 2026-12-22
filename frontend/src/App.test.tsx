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
      sources: { abuseipdb_key: false, certspotter_key: false, brave_key: false, searxng_url: null },
      export: { paper: "A4", include_source_text: true },
      privacy: { activity_retention_days: 90 }, logging: { level: "INFO" },
    },
    "/ai/status": {
      state: "no_model_selected", title: "Choose an AI model", message: "Pick one.", version: "1",
      active_model: null, vision: false,
      models: [model("small:8b"), model("far:cloud", { runs_locally: false })],
    },
    "/modules": [], "/investigations": [], "/evidence/recent?limit=4": [], "/diagnostics": [], "/activity?limit=30": [],
    "/storage": { data_dir: "/x", database_bytes: 1, log_file: "/x/log" },
  };
  vi.stubGlobal("EventSource", class { close() {} });
  window.scrollTo = vi.fn() as never;
  window.matchMedia = vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })) as never;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = url.replace("/api/v1", "");
    const method = init.method ?? "GET";
    if (method !== "GET") sent.push({ url: path, method, body: init.body && JSON.parse(String(init.body)) });
    const reply = method === "PATCH" ? (replies.patch ?? replies["/settings"]) : replies[`${method} ${path}`] ?? replies[path];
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

const plan = {
  targets: [{ type: "domain", value: "example.com" }], problems: [],
  groups: [
    { target_type: "domain", targets: ["example.com"], follow_up: false, steps: [
      { step: "domain.dns", title: "Read DNS", contacts: "your DNS server", ready: true, missing: null },
      { step: "domain.certificates", title: "Search certificates", contacts: "Cert Spotter", ready: true, missing: null }] },
    { target_type: "ip", targets: [], follow_up: true, steps: [
      { step: "ip.reputation", title: "Check reports", contacts: "AbuseIPDB", ready: false, missing: "key" }] },
  ],
};
const investigation = {
  id: "abc", name: "My case", objective: "", starting_points: [{ type: "domain", value: "example.com" }],
  status: "completed", note: null, created_at: "2026-12-21T10:00:00Z", finished_at: null, evidence_count: 1,
  steps_total: 2, steps_ended: 2, steps_failed: 1, scope: "full", limits: {}, active_seconds: 1, relations: [], files: [], use_ai: false, ai_model: null, links: [], conclusions: [], analysis: null,
  tasks: [
    { id: 1, label: "example.com", step: "domain.dns", title: "Read DNS", contacts: "", target: "example.com", depth: 1, status: "done", attempts: 1, message: null },
    { id: 2, label: "example.com", step: "domain.certificates", title: "Search certificates", contacts: "", target: "example.com", depth: 1, status: "failed", attempts: 3, message: "It has a temporary problem." }],
  evidence: [{ id: "E-001", task_id: 1, topic: "dns", statement: "It leads somewhere.", meaning: "Explained.", nature: "observed",
    verification: "single_source", confidence: "high", reliability: "high", source_name: "DNS", source_url: "javascript:alert(1)",
    method: "DNS query", excerpt: "<b>raw</b>", retrieved_at: "2026-12-21T10:00:00Z", entities: [], events: [] }],
};

test("the wizard shows the plan first and sends only the chosen steps", async () => {
  replies["POST /plan"] = plan;
  replies["POST /investigations"] = investigation;
  replies["/investigations/abc"] = investigation;
  open("/new");
  await userEvent.type(screen.getByLabelText(/Where should the search start/), "example.com");
  await userEvent.click(screen.getByRole("button", { name: "Review the plan" }));
  await screen.findByRole("heading", { name: "Review the plan" });
  expect(sent.map((entry) => entry.url)).toEqual(["/plan"]);
  expect(screen.getByRole<HTMLInputElement>("checkbox", { name: /Check reports/ }).disabled).toBe(true);
  await userEvent.click(screen.getByRole("checkbox", { name: /Search certificates/ }));
  await userEvent.click(screen.getByRole("button", { name: "Start investigation" }));
  await screen.findByRole("heading", { level: 1, name: "My case" });
  expect(sent[1]?.body).toMatchObject({ starting_points: ["example.com"], skipped_steps: ["domain.certificates"] });
});

test("unusable input is explained and the plan stays closed", async () => {
  replies["POST /plan"] = { targets: [], groups: [], problems: [{ text: "10.0.0.1", message: "Private address." }] };
  open("/new");
  await userEvent.type(screen.getByLabelText(/Where should the search start/), "10.0.0.1");
  await userEvent.click(screen.getByRole("button", { name: "Review the plan" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Private address.");
});

test("findings show their evidence as plain text and never link to unsafe addresses", async () => {
  replies["/investigations/abc"] = investigation;
  open("/investigations/abc");
  await userEvent.click(await screen.findByRole("button", { name: /Show evidence/ }));
  expect(screen.getByText("<b>raw</b>")).toBeTruthy();
  expect(document.querySelector('a[href^="javascript"]')).toBeNull();
  expect(screen.getByText("It has a temporary problem.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Repeat failed steps" })).toBeTruthy();
});

test("deleting asks first", async () => {
  replies["/investigations/abc"] = investigation;
  replies["DELETE /investigations/abc"] = null;
  open("/investigations/abc");
  await userEvent.click(await screen.findByRole("button", { name: "Delete" }));
  expect(sent).toEqual([]);
  await userEvent.click(await screen.findByRole("button", { name: "Delete permanently" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Investigations" })).toBeTruthy();
  expect(sent[0]?.method).toBe("DELETE");
});

const readyAI = { state: "ready", title: "Local AI is ready", message: "", version: "1", active_model: "small:8b", vision: false, models: [] };

test("AI advice is shown but only applied when the user agrees", async () => {
  replies["/ai/status"] = readyAI;
  replies["POST /plan"] = plan;
  replies["POST /plan/advice"] = { understanding: "You want the owner.", cannot_answer: "", steps: [{ step: "domain.certificates", keep: false, reason: "No subdomains needed." }] };
  open("/new");
  await userEvent.type(screen.getByLabelText(/Where should the search start/), "example.com");
  await userEvent.type(screen.getByLabelText(/What do you want to find out/), "Who owns it?");
  await userEvent.click(screen.getByRole("button", { name: "Review the plan" }));
  await screen.findByText("You want the owner.");
  const box = () => screen.getByRole<HTMLInputElement>("checkbox", { name: /Search certificates/ });
  expect(box().checked).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "Leave out the suggested step" }));
  expect(box().checked).toBe(false);
  expect(screen.getByRole<HTMLInputElement>("checkbox", { name: /Write a summary/ }).checked).toBe(true);
});

test("conclusions name their author and lead to the evidence", async () => {
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
  replies["/investigations/abc"] = { ...investigation, ai_model: "small:8b",
    analysis: { open_questions: [], rejected: 2, left_out: 0 },
    links: [{ kind: "contradicts", title: "They differ", explanation: "Why.", evidence: ["E-001"] }],
    conclusions: [
      { kind: "summary", origin: "ai", statement: "In short.", detail: "", evidence: ["E-001"], confidence: "medium" },
      { kind: "hypothesis", origin: "rule", statement: "Maybe related.", detail: "", evidence: ["E-001"], confidence: "low" }] };
  open("/investigations/abc");
  await screen.findByText(/In short/);
  expect(screen.getByText(/Written by the AI on this computer \(small:8b\)/).textContent).toContain("2 statements were discarded");
  expect(screen.getByText(/Unverified idea by a fixed rule/)).toBeTruthy();
  expect(screen.getByText("They differ")).toBeTruthy();
  await userEvent.click(screen.getAllByRole("link", { name: "E-001" })[0]!);
  expect(await screen.findByText("<b>raw</b>")).toBeTruthy();
});

test("files are uploaded first and go into the plan request", async () => {
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = url.replace("/api/v1", "");
    const method = init.method ?? "GET";
    if (path.startsWith("/files?name=")) {
      expect(init.body).toBeInstanceOf(File);
      return new Response(JSON.stringify({ id: "f".repeat(32), name: "photo.jpg", kind: "image", format: "JPEG", size: 2e6, sha256: "", views: [] }), { status: 201 });
    }
    if (method !== "GET") sent.push({ url: path, method, body: init.body && JSON.parse(String(init.body)) });
    const reply = method === "POST" && path === "/plan"
      ? { targets: [{ type: "image", value: "f".repeat(32) }], problems: [], groups: [{ target_type: "image", targets: ["photo.jpg"], follow_up: false,
          steps: [{ step: "image.describe", title: "Describe the image", contacts: "your local AI", ready: false, missing: "vision" }] }] }
      : replies[path];
    return new Response(JSON.stringify(reply ?? null), { status: 200 });
  });
  open("/new");
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  await userEvent.upload(input, new File(["x"], "photo.jpg", { type: "image/jpeg" }));
  expect(await screen.findByText("photo.jpg")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Review the plan" }));
  expect(await screen.findByText(/Needs an AI model that understands images/)).toBeTruthy();
  expect(sent[0]?.body).toMatchObject({ starting_points: [], files: ["f".repeat(32)] });
});

test("looking up a username needs a stated purpose", async () => {
  replies["POST /plan"] = { targets: [{ type: "username", value: "octo" }], problems: [], groups: [
    { target_type: "username", targets: ["octo"], follow_up: false, steps: [
      { step: "username.accounts", title: "Look for public accounts", contacts: "8 sites", ready: true, missing: null }] }] };
  replies["POST /investigations"] = investigation;
  replies["/investigations/abc"] = investigation;
  open("/new");
  await userEvent.type(screen.getByLabelText(/Where should the search start/), "@octo");
  await userEvent.click(screen.getByRole("button", { name: "Review the plan" }));
  await screen.findByRole("heading", { name: "@octo" }).catch(() => screen.findByText("@octo"));
  const startButton = screen.getByRole<HTMLButtonElement>("button", { name: "Start investigation" });
  expect(startButton.disabled).toBe(true);
  await userEvent.click(screen.getByRole("radio", { name: /my own accounts/ }));
  await userEvent.click(startButton);
  expect(sent.at(-1)?.body).toMatchObject({ starting_points: ["@octo"], purpose: "own" });
});
