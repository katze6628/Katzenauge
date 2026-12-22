import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { NavLink, Navigate, useParams } from "react-router";
import {
  api, useActivity, useAIStatus, useChecks, useSaveSettings, useSettings, useStorage,
  type Activity, type AITest, type Settings as AllSettings, type SettingsChange, type SourceKey, type Theme,
} from "../api";
import {
  Advanced, Button, Field, gigabytes, inputClass, Loading, Page, Problem, StatusIcon,
} from "../components/ui";

const sections = [
  { id: "appearance", label: "Appearance" },
  { id: "ai", label: "Local AI" },
  { id: "limits", label: "Research limits" },
  { id: "sources", label: "Outside services" },
  { id: "reports", label: "Reports" },
  { id: "privacy", label: "Privacy and storage" },
  { id: "system", label: "System check" },
];

export function SettingsPage() {
  const { section } = useParams();
  const settings = useSettings();
  if (!sections.some((entry) => entry.id === section)) return <Navigate to="/settings/appearance" replace />;
  return (
    <Page title="Settings">
      <div className="grid gap-8 md:grid-cols-[12rem_1fr] md:gap-12">
        <nav aria-label="Settings" className="self-start">
          <ul className="flex flex-wrap gap-1 md:flex-col">
            {sections.map((entry) => (
              <li key={entry.id}>
                <NavLink to={`/settings/${entry.id}`}
                  className={({ isActive }) =>
                    `flex min-h-11 items-center rounded-lg px-3 hover:bg-raised ${isActive ? "bg-raised font-semibold" : "text-soft"}`}>
                  {entry.label}
                </NavLink>
              </li>
            ))}
          </ul>
          <p className="mt-4 hidden px-3 text-sm text-soft md:block">
            The connection graph arrives in stage 6.
          </p>
        </nav>
        <div className="min-w-0">
          {settings.isPending && <Loading />}
          <Problem error={settings.error} />
          {settings.data && section === "appearance" && <Appearance settings={settings.data} />}
          {settings.data && section === "ai" && <LocalAI settings={settings.data} />}
          {settings.data && section === "limits" && <Limits settings={settings.data} />}
          {settings.data && section === "sources" && <Sources settings={settings.data} />}
          {settings.data && section === "reports" && <Reports settings={settings.data} />}
          {settings.data && section === "privacy" && <Privacy settings={settings.data} />}
          {settings.data && section === "system" && <System settings={settings.data} />}
        </div>
      </div>
    </Page>
  );
}

const Heading = ({ title, children }: { title: string; children?: ReactNode }) => (
  <div className="mb-4">
    <h2 className="text-xl font-bold">{title}</h2>
    {children && <p className="mt-1 max-w-[62ch] text-soft">{children}</p>}
  </div>
);

function Appearance({ settings }: { settings: AllSettings }) {
  const save = useSaveSettings("appearance");
  const options: [Theme, string, string][] = [
    ["dark", "Dark", "Charcoal with amber. The standard look."],
    ["light", "Light", "Bright backgrounds for well-lit rooms."],
    ["system", "Same as this computer", "Follows your desktop setting."],
  ];
  return (
    <fieldset disabled={save.isPending}>
      <legend className="mb-4 text-xl font-bold">Theme</legend>
      <div className="divide-y divide-line border-y border-line">
        {options.map(([value, label, help]) => (
          <label key={value} className="flex min-h-11 cursor-pointer items-start gap-4 py-4">
            <input type="radio" name="theme" checked={settings.appearance.theme === value}
              onChange={() => save.mutate({ theme: value })} className="mt-1 size-5 accent-amber" />
            <span><span className="block font-semibold">{label}</span><span className="text-soft">{help}</span></span>
          </label>
        ))}
      </div>
      <Problem error={save.error} />
    </fieldset>
  );
}

interface NumberSetting { key: string; label: string; help: string; min: number; max: number; step?: number }

/** Edits several numbers and saves them together. */
function NumberForm<S extends "ai" | "research" | "privacy">({
  section, values, fields, children,
}: { section: S; values: AllSettings[S]; fields: NumberSetting[]; children?: ReactNode }) {
  const save = useSaveSettings(section);
  const current = values as unknown as Record<string, number>;
  const [draft, setDraft] = useState<Record<string, string>>({});
  const changed = Object.entries(draft).filter(([key, value]) => value !== String(current[key]));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const changes = Object.fromEntries(changed.map(([key, value]) => [key, Number(value)]));
    save.mutate(changes as SettingsChange<S>, { onSuccess: () => setDraft({}) });
  };
  return (
    <form onSubmit={submit}>
      <div className="divide-y divide-line border-y border-line">
        {fields.map((field) => (
          <Field key={field.key} id={field.key} label={field.label} help={field.help}>
            <input id={field.key} type="number" required min={field.min} max={field.max} step={field.step ?? 1}
              aria-describedby={`${field.key}-help`} className={inputClass}
              value={draft[field.key] ?? String(current[field.key])}
              onChange={(event) => setDraft({ ...draft, [field.key]: event.target.value })} />
          </Field>
        ))}
        {children}
      </div>
      <Problem error={save.error} />
      <div className="mt-4 flex items-center gap-4">
        <Button type="submit" disabled={changed.length === 0 || save.isPending}>Save changes</Button>
        <span role="status" className="text-good">{save.isSuccess && changed.length === 0 ? "Changes saved" : ""}</span>
      </div>
    </form>
  );
}

function LocalAI({ settings }: { settings: AllSettings }) {
  const status = useAIStatus();
  const save = useSaveSettings("ai");
  const client = useQueryClient();
  const test = useMutation({
    mutationFn: () => api<AITest>("/ai/test", "POST"),
    onSuccess: () => client.invalidateQueries({ queryKey: ["activity"] }),
  });
  const [address, setAddress] = useState(settings.ai.base_url);
  const { model } = settings.ai;
  const resetTest = test.reset;
  useEffect(() => resetTest(), [model, resetTest]);
  const data = status.data;

  return (
    <>
      <Heading title={data?.title ?? "Checking local AI"}>{data?.message}</Heading>
      <Problem error={status.error} />
      <div className="flex flex-wrap gap-3">
        <Button onClick={() => status.refetch()} disabled={status.isFetching}>
          {status.isFetching ? "Checking" : "Check again"}
        </Button>
        {data?.state === "ready" && (
          <Button tone="main" onClick={() => test.mutate()} disabled={test.isPending}>
            {test.isPending ? "Testing the model" : "Test the model"}
          </Button>
        )}
      </div>
      <div role="status">
        {test.isPending && <p className="mt-4 text-soft">The first answer can take a minute while the model loads.</p>}
        {test.data && (
          <div className="mt-4 flex gap-3">
            <StatusIcon status={test.data.ok ? "ok" : "problem"} />
            <div>
              <p>{test.data.message}</p>
              {test.data.duration_ms !== null && (
                <p className="text-soft">
                  It took {(test.data.duration_ms / 1000).toFixed(1)} seconds.
                  {test.data.gpu_fraction !== null &&
                    ` ${Math.round(test.data.gpu_fraction * 100)}% of the model fits in graphics memory.`}
                </p>
              )}
            </div>
          </div>
        )}
      </div>
      <Problem error={test.error} />

      {data && data.models.length > 0 && (
        <fieldset className="mt-8" disabled={save.isPending}>
          <legend className="mb-3 text-xl font-bold">Your models</legend>
          <div className="divide-y divide-line border-y border-line">
            {data.models.map((entry) => (
              <label key={entry.name} className={`flex items-start gap-4 py-4 ${entry.runs_locally ? "cursor-pointer" : ""}`}>
                <input type="radio" name="model" disabled={!entry.runs_locally} checked={model === entry.name}
                  onChange={() => save.mutate({ model: entry.name })} className="mt-1 size-5 accent-amber" />
                <span className="min-w-0">
                  <span className="block font-semibold break-words">{entry.name}</span>
                  <span className="text-soft">
                    {entry.runs_locally
                      ? `${gigabytes(entry.size_bytes)}, ${entry.capabilities.includes("vision") ? "understands text and images" : "text only"}`
                      : "Blocked because it runs on a remote server"}
                  </span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <Problem error={save.error} />

      <Advanced label="Advanced AI settings">
        <form className="mb-6" onSubmit={(event) => { event.preventDefault(); save.mutate({ base_url: address }); }}>
          <label htmlFor="address" className="font-semibold">Ollama address</label>
          <p id="address-help" className="text-soft">Must be on this computer, so that your data stays here.</p>
          <div className="mt-2 flex flex-wrap gap-3">
            <input id="address" value={address} onChange={(event) => setAddress(event.target.value)}
              aria-describedby="address-help" className={`${inputClass} max-w-sm`} />
            <Button type="submit" disabled={address === settings.ai.base_url || save.isPending}>Save address</Button>
          </div>
        </form>
        <NumberForm section="ai" values={settings.ai} fields={[
          { key: "temperature", label: "Creativity", help: "Lower is more consistent. 0.2 suits research.", min: 0, max: 2, step: 0.1 },
          { key: "context_tokens", label: "Working memory", help: "How much text the model considers at once, in tokens. More needs more graphics memory.", min: 2048, max: 131072 },
          { key: "timeout_seconds", label: "Longest wait", help: "Seconds before a request is given up.", min: 10, max: 1800 },
        ]}>
          <Field id="vision" label="Image understanding" help="Automatic uses what the model reports about itself.">
            <select id="vision" value={settings.ai.vision} aria-describedby="vision-help" className={inputClass}
              onChange={(event) => save.mutate({ vision: event.target.value as "auto" | "on" | "off" })}>
              <option value="auto">Automatic</option>
              <option value="on">Always on</option>
              <option value="off">Always off</option>
            </select>
          </Field>
        </NumberForm>
      </Advanced>
    </>
  );
}

const Limits = ({ settings }: { settings: AllSettings }) => (
  <>
    <Heading title="Research limits">
      The search stops when it reaches any of these. The comparison and summary still run. Changes apply to new investigations.
    </Heading>
    <NumberForm section="research" values={settings.research} fields={[
      { key: "max_minutes", label: "Time", help: "Minutes per investigation.", min: 1, max: 720 },
      { key: "max_sources", label: "Sources", help: "Public sources to consult.", min: 1, max: 1000 },
      { key: "max_tasks", label: "Steps", help: "Individual lookups. No further ones are added beyond this number.", min: 1, max: 1000 },
      { key: "max_depth", label: "Depth", help: "1 examines only your starting points. 2 also examines what they lead to.", min: 1, max: 10 },
    ]} />
  </>
);

function Sources({ settings }: { settings: AllSettings }) {
  return (
    <>
      <Heading title="Outside services">
        Most lookups need no key. Web search needs your own SearXNG or a Brave key. Keys are stored on this computer and sent
        only to the service they belong to.
      </Heading>
      <div className="divide-y divide-line border-y border-line">
        <KeyForm name="abuseipdb_key" label="AbuseIPDB" saved={settings.sources.abuseipdb_key}
          help="Shows whether an IP address was reported for misuse. Needs a key from abuseipdb.com, which offers free accounts." />
        <SearchAddress current={settings.sources.searxng_url} />
        <KeyForm name="brave_key" label="Brave Search" saved={settings.sources.brave_key}
          help="Another way to search the web, if you have no SearXNG. Needs a key from brave.com/search/api. Searches then go to Brave." />
        <KeyForm name="certspotter_key" label="Cert Spotter" saved={settings.sources.certspotter_key}
          help="Finds subdomains in public certificates. Works without a key for occasional personal use. A key from sslmate.com allows more searches." />
      </div>
    </>
  );
}

function Reports({ settings }: { settings: AllSettings }) {
  const save = useSaveSettings("export");
  return (
    <>
      <Heading title="Reports">How PDF reports are made.</Heading>
      <div className="divide-y divide-line border-y border-line">
        <Field id="paper" label="Paper size" help="A4 is usual in Europe, Letter in North America.">
          <select id="paper" value={settings.export.paper} aria-describedby="paper-help" className={inputClass}
            onChange={(event) => save.mutate({ paper: event.target.value as "A4" | "Letter" })}>
            <option value="A4">A4</option>
            <option value="Letter">Letter</option>
          </select>
        </Field>
        <label className="flex cursor-pointer items-start gap-4 py-4">
          <input type="checkbox" className="mt-1 size-5 accent-amber" checked={settings.export.include_source_text}
            onChange={(event) => save.mutate({ include_source_text: event.target.checked })} />
          <span>
            <span className="block font-semibold">Include what each source said</span>
            <span className="text-soft">Makes reports longer but easier to check.</span>
          </span>
        </label>
      </div>
      <Problem error={save.error} />
    </>
  );
}

function SearchAddress({ current }: { current: string | null }) {
  const save = useSaveSettings("sources");
  const [value, setValue] = useState(current ?? "");
  return (
    <form className="py-5" onSubmit={(event) => { event.preventDefault(); save.mutate({ searxng_url: value.trim() || null }); }}>
      <label htmlFor="searxng" className="font-semibold">Your SearXNG</label>
      <p id="searxng-help" className="max-w-[62ch] text-soft">
        Web searches go through your own SearXNG server, which may run on this computer or in your network. Its settings
        must allow JSON answers. Leave empty to turn it off.
      </p>
      <div className="mt-3 flex flex-wrap gap-3">
        <input id="searxng" value={value} placeholder="http://127.0.0.1:8888" spellCheck={false} aria-describedby="searxng-help"
          onChange={(event) => setValue(event.target.value)} className={`${inputClass} max-w-sm`} />
        <Button type="submit" disabled={value.trim() === (current ?? "") || save.isPending}>Save address</Button>
      </div>
      <Problem error={save.error} />
    </form>
  );
}

function KeyForm({ name, label, help, saved }: { name: SourceKey; label: string; help: string; saved: boolean }) {
  const save = useSaveSettings("sources");
  const [value, setValue] = useState("");
  const change = (key: string | null) => save.mutate({ [name]: key }, { onSuccess: () => setValue("") });
  return (
    <form className="py-5" onSubmit={(event) => { event.preventDefault(); change(value.trim()); }}>
      <label htmlFor={name} className="font-semibold">{label}</label>
      <p id={`${name}-help`} className="max-w-[62ch] text-soft">{help}</p>
      <div className="mt-3 flex flex-wrap gap-3">
        <input id={name} type="password" autoComplete="off" spellCheck={false} value={value}
          aria-describedby={`${name}-help`} placeholder={saved ? "A key is saved" : "Paste your key"}
          onChange={(event) => setValue(event.target.value)} className={`${inputClass} max-w-sm`} />
        <Button type="submit" disabled={!value.trim() || save.isPending}>{saved ? "Replace key" : "Save key"}</Button>
        {saved && <Button onClick={() => change(null)} disabled={save.isPending}>Remove key</Button>}
      </div>
      <Problem error={save.error} />
    </form>
  );
}

function describe(entry: Activity): string {
  const { section, fields, model, ok, version } = entry.detail as {
    section?: string; fields?: string[]; model?: string; ok?: boolean; version?: string;
  };
  if (entry.action === "app.started") return `Katzenauge ${version} started`;
  const actions: Record<string, string> = {
    "investigation.created": "Started an investigation",
    "investigation.completed": "Finished an investigation",
    "investigation.cancelled": "Cancelled an investigation",
    "investigation.deleted": "Deleted an investigation",
    "investigation.reported": "Created a report",
    "investigation.exported": "Exported an investigation",
  };
  if (actions[entry.action]) return actions[entry.action]!;
  if (entry.action === "ai.tested") return `Tested ${model ?? "the AI"}: ${ok ? "passed" : "failed"}`;
  if (entry.action === "settings.changed")
    return `Changed ${section === "ai" ? "AI" : section} settings: ${(fields ?? []).join(", ").replaceAll("_", " ")}`;
  return entry.action;
}

function Privacy({ settings }: { settings: AllSettings }) {
  const storage = useStorage();
  const activity = useActivity();
  return (
    <>
      <Heading title="Where your data is">
        Everything stays in one folder on this computer that only your user account can open.
      </Heading>
      <Problem error={storage.error} />
      {storage.data && (
        <dl className="space-y-3">
          <div><dt className="font-semibold">Folder</dt><dd className="break-all text-soft">{storage.data.data_dir}</dd></div>
          <div><dt className="font-semibold">Database size</dt><dd className="text-soft">{(storage.data.database_bytes / 1024).toFixed(0)} KB</dd></div>
        </dl>
      )}
      <div className="mt-10"><Heading title="Activity record">What Katzenauge did, without the content of your work.</Heading></div>
      <NumberForm section="privacy" values={settings.privacy} fields={[
        { key: "activity_retention_days", label: "Keep for", help: "Days before old entries are deleted.", min: 1, max: 3650 },
      ]} />
      <Problem error={activity.error} />
      <ul className="mt-6 divide-y divide-line">
        {activity.data?.map((entry) => (
          <li key={entry.id} className="flex flex-wrap justify-between gap-x-6 py-2.5">
            <span>{describe(entry)}</span>
            <time dateTime={entry.at} className="text-soft">
              {new Date(entry.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
            </time>
          </li>
        ))}
      </ul>
    </>
  );
}

function System({ settings }: { settings: AllSettings }) {
  const checks = useChecks();
  const storage = useStorage();
  const save = useSaveSettings("logging");
  return (
    <>
      <Heading title="System check">The parts of this computer that Katzenauge relies on.</Heading>
      <Button onClick={() => checks.refetch()} disabled={checks.isFetching}>
        {checks.isFetching ? "Checking" : "Check again"}
      </Button>
      <Problem error={checks.error} />
      <ul className="mt-5 divide-y divide-line border-y border-line">
        {checks.data?.map((check) => (
          <li key={check.id} className="flex gap-4 py-4">
            <StatusIcon status={check.status} />
            <div className="min-w-0">
              <h3 className="font-semibold leading-snug">{check.label}</h3>
              <p className="text-soft">{check.message}</p>
              {check.fix && <p className="mt-1 break-words">To fix: {check.fix}</p>}
            </div>
          </li>
        ))}
      </ul>
      <Advanced label="Log file">
        <Field id="level" label="Detail" help={`Written to ${storage.data?.log_file ?? "the data folder"}`}>
          <select id="level" value={settings.logging.level} aria-describedby="level-help" className={inputClass}
            onChange={(event) => save.mutate({ level: event.target.value as AllSettings["logging"]["level"] })}>
            <option value="DEBUG">Everything</option>
            <option value="INFO">Normal</option>
            <option value="WARNING">Warnings and errors</option>
            <option value="ERROR">Errors only</option>
          </select>
        </Field>
        <Problem error={save.error} />
      </Advanced>
    </>
  );
}
