/** Plain-language names for values that come from the backend. */
import type { Evidence, InvestigationStatus, Level, Summary, Task } from "./api";

export const statusLabel: Record<InvestigationStatus, string> = {
  running: "Searching public sources",
  pausing: "Finishing the current steps",
  paused: "Paused",
  completed: "Finished",
  cancelled: "Cancelled",
};

export function statusText(item: Summary): string {
  if (item.status !== "completed" || item.steps_failed === 0) return statusLabel[item.status];
  return `Finished, ${item.steps_failed} ${item.steps_failed === 1 ? "step" : "steps"} failed`;
}

export const taskLabel: Record<Task["status"], string> = {
  pending: "Waiting its turn",
  running: "Working",
  waiting: "Trying again soon",
  done: "Done",
  failed: "Failed",
  skipped: "Not run",
};

export const topicLabel: Record<string, string> = {
  registration: "Registration",
  dns: "Addresses and email (DNS)",
  certificates: "Certificates and subdomains",
  network: "Network and provider",
  location: "Estimated region",
  reputation: "Reports of misuse",
  file: "File details",
  metadata: "Location data in the file",
  content: "Content",
  mentions: "Mentioned addresses",
  dates: "Dates in the text",
  names: "Names",
  style: "Writing style",
  text: "Text in the image",
  checks: "Signs of editing",
  visual: "What the image shows",
  page: "Web page",
  links: "Links",
  search: "Search results",
  accounts: "Public accounts",
  variants: "Name variations",
};

export const natureLabel: Record<Evidence["nature"], [string, string]> = {
  observed: ["Observed directly", "Katzenauge measured this itself."],
  reported: ["Reported by a source", "The source says so. Katzenauge did not verify it independently."],
  interpretation: ["Interpretation", "A conclusion drawn from evidence, not a fact."],
  hypothesis: ["Unverified idea", "A possibility that still needs evidence."],
};

export const verificationLabel: Record<Evidence["verification"], string> = {
  single_source: "Not compared with a second source",
  corroborated: "A second source confirms a detail",
  disputed: "Another source disagrees on a detail",
};

export const levelLabel: Record<Level, string> = { high: "High", medium: "Medium", low: "Low" };

export const count = (number: number, one: string, many: string) => `${number} ${number === 1 ? one : many}`;

export const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
