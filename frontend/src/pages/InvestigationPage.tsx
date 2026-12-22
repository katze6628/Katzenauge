import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Clock, Download, FileText, LoaderCircle, Minus, Pause, Play, RotateCcw, Sparkles, Trash2, X } from "lucide-react";
import { AlertDialog, Collapsible } from "radix-ui";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { api, fileView, useInvestigation, type FileInfo, type Conclusion, type Evidence, type Investigation, type Task } from "../api";
import { Button, buttonClass, Loading, Problem } from "../components/ui";
import { reportUrl } from "./Reports";
import { count, levelLabel, natureLabel, statusText, taskLabel, topicLabel, verificationLabel, when } from "../labels";

export function InvestigationPage() {
  const id = useParams().id!;
  const { data, error, isPending } = useInvestigation(id);
  if (isPending) return <Loading />;
  if (!data) {
    return (
      <>
        <Problem error={error} />
        <Link to="/investigations" className={buttonClass("quiet")}>All investigations</Link>
      </>
    );
  }
  return (
    <div>
      <h1 className="text-3xl font-bold tracking-tight break-words">{data.name}</h1>
      {data.objective && <p className="mt-2 max-w-[62ch] text-lg text-soft break-words">{data.objective}</p>}
      <p className="mt-2 text-soft">
        Started {when(data.created_at)} with {data.starting_points.map((point) => data.files.find((file) => file.id === point.value)?.name ?? point.value).join(", ")}
      </p>
      <Progress item={data} />
      <Problem error={error} />
      <Results item={data} />
      <div className="mt-12 grid gap-x-12 gap-y-12 xl:grid-cols-[1fr_20rem]">
        <Findings item={data} />
        <Steps tasks={data.tasks} />
      </div>
    </div>
  );
}

type Action = "pause" | "resume" | "cancel" | "retry" | "analyse";

function Progress({ item }: { item: Investigation }) {
  const client = useQueryClient();
  const act = useMutation({
    mutationFn: (action: Action) => api<Investigation>(`/investigations/${item.id}/${action}`, "POST"),
    onSettled: () => client.invalidateQueries({ queryKey: ["investigation", item.id] }),
  });
  const run = (action: Action) => () => act.mutate(action);
  const hasSummary = item.conclusions.some((entry) => entry.origin === "ai");
  const active = item.status === "running" || item.status === "pausing";
  const current = item.tasks.filter((task) => task.status === "running" || task.status === "waiting");
  return (
    <section aria-label="Progress" className="mt-6 rounded-2xl bg-panel p-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div role="status">
          <h2 className="text-xl font-bold">{statusText(item)}</h2>
          <p className="text-soft">
            {item.steps_ended} of {count(item.steps_total, "step", "steps")} done, {count(item.evidence_count, "finding", "findings")}
          </p>
          {item.note && <p className="mt-1 max-w-[60ch]">{item.note}</p>}
        </div>
        <div className="flex flex-wrap gap-3">
          {item.status === "running" && (
            <Button onClick={run("pause")} disabled={act.isPending}><Pause className="size-5" aria-hidden="true" />Pause</Button>
          )}
          {item.status === "paused" && (
            <Button tone="main" onClick={run("resume")} disabled={act.isPending}><Play className="size-5" aria-hidden="true" />Continue</Button>
          )}
          {(active || item.status === "paused") && (
            <Button onClick={run("cancel")} disabled={act.isPending}><X className="size-5" aria-hidden="true" />Cancel</Button>
          )}
          {item.status === "completed" && item.steps_failed > 0 && (
            <Button tone="main" onClick={run("retry")} disabled={act.isPending}><RotateCcw className="size-5" aria-hidden="true" />Repeat failed steps</Button>
          )}
          {["completed", "cancelled"].includes(item.status) && item.evidence_count > 0 && (
            <Button onClick={run("analyse")} disabled={act.isPending}>
              <Sparkles className="size-5" aria-hidden="true" />{hasSummary ? "Write summary again" : "Write AI summary"}
            </Button>
          )}
          {!active && item.evidence_count > 0 && (
            <a href={reportUrl(item.id)} target="_blank" rel="noreferrer" className={buttonClass("quiet")}>
              <FileText className="size-5" aria-hidden="true" />Open report
            </a>
          )}
          {!active && item.evidence_count > 0 && (
            <a href={`/api/v1/investigations/${item.id}/export`} download className={buttonClass("quiet")}>
              <Download className="size-5" aria-hidden="true" />Export as JSON
            </a>
          )}
          <DeleteButton item={item} />
        </div>
      </div>
      <progress value={item.steps_ended} max={item.steps_total} aria-label="Steps done" className="steps mt-5" />
      {active && current.length > 0 && (
        <ul className="mt-3 text-soft">
          {current.map((task) => <li key={task.id} className="break-words">{task.title}: {task.label}</li>)}
        </ul>
      )}
      <Problem error={act.error} />
    </section>
  );
}

function DeleteButton({ item }: { item: Investigation }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const remove = useMutation({
    mutationFn: () => api<void>(`/investigations/${item.id}`, "DELETE"),
    onSuccess: () => {
      navigate("/investigations");
      client.removeQueries({ queryKey: ["investigation", item.id] });
      client.invalidateQueries({ queryKey: ["investigations"] });
      client.invalidateQueries({ queryKey: ["recent"] });
    },
  });
  return (
    <AlertDialog.Root>
      <AlertDialog.Trigger className={buttonClass("quiet")}><Trash2 className="size-5" aria-hidden="true" />Delete</AlertDialog.Trigger>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="fixed inset-0 z-40 bg-black/60" />
        <AlertDialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(30rem,calc(100vw-2rem))] -translate-1/2 rounded-2xl border border-line bg-panel p-6">
          <AlertDialog.Title className="text-xl font-bold">Delete this investigation?</AlertDialog.Title>
          <AlertDialog.Description className="mt-2 text-soft">
            “{item.name}” and its {count(item.evidence_count, "finding", "findings")} will be removed from this computer. This cannot be undone.
          </AlertDialog.Description>
          <Problem error={remove.error} />
          <div className="mt-6 flex flex-wrap justify-end gap-3">
            <AlertDialog.Cancel className={buttonClass("quiet")}>Keep it</AlertDialog.Cancel>
            <button type="button" onClick={() => remove.mutate()} disabled={remove.isPending}
              className="min-h-11 rounded-lg bg-bad px-4 font-semibold text-ground disabled:opacity-50">
              Delete permanently
            </button>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

/** Links to the evidence a statement relies on. */
const Citations = ({ ids }: { ids: string[] }) => (
  <span className="whitespace-normal">
    {ids.map((id) => (
      <Link key={id} to={`#${id}`} className="mr-2 inline-block text-amber underline underline-offset-4">{id}</Link>
    ))}
  </span>
);

function Results({ item }: { item: Investigation }) {
  const summary = item.conclusions.filter((entry) => entry.kind === "summary");
  const further = item.conclusions.filter((entry) => entry.kind !== "summary");
  const contradictions = item.links.filter((link) => link.kind === "contradicts");
  const agreements = item.links.filter((link) => link.kind === "supports");
  const connections = item.links.filter((link) => link.kind === "connects");
  const today = new Date().toISOString().slice(0, 10);
  const events = item.evidence
    .flatMap((entry) => entry.events.map((event) => ({ ...event, id: entry.id })))
    .filter((event, index, all) => all.findIndex((other) => other.date === event.date && other.label === event.label) === index)
    .sort((a, b) => a.date.localeCompare(b.date));
  if (item.conclusions.length + item.links.length + events.length === 0) return null;
  return (
    <div className="mt-10 max-w-3xl space-y-10">
      {summary.length > 0 && (
        <section aria-labelledby="summary">
          <h2 id="summary" className="text-2xl font-bold tracking-tight">Summary</h2>
          <div className="mt-3 space-y-2 text-lg">
            {summary.map((entry) => <p key={entry.statement}>{entry.statement} <Citations ids={entry.evidence} /></p>)}
          </div>
          <p className="mt-3 text-soft">
            Written by the AI on this computer ({item.ai_model}). Addresses, dates and numbers were checked against the
            evidence, the meaning was not.
            {item.analysis && item.analysis.rejected > 0 &&
              ` ${count(item.analysis.rejected, "statement was", "statements were")} discarded for lack of evidence.`}
            {item.analysis && item.analysis.left_out > 0 &&
              ` ${count(item.analysis.left_out, "finding", "findings")} did not fit into its working memory.`}
          </p>
        </section>
      )}
      {further.length > 0 && (
        <section aria-labelledby="conclusions">
          <h2 id="conclusions" className="text-2xl font-bold tracking-tight">Conclusions</h2>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {further.map((entry) => <ConclusionRow key={entry.statement} entry={entry} />)}
          </ul>
        </section>
      )}
      {item.analysis && item.analysis.open_questions.length > 0 && (
        <section aria-labelledby="questions">
          <h2 id="questions" className="text-xl font-bold">Open questions</h2>
          <ul className="mt-2 list-disc space-y-1 pl-5">{item.analysis.open_questions.map((text) => <li key={text}>{text}</li>)}</ul>
        </section>
      )}
      {contradictions.length > 0 && (
        <section aria-labelledby="contradictions">
          <h2 id="contradictions" className="text-xl font-bold">Where sources disagree</h2>
          <ul className="mt-2 space-y-4">
            {contradictions.map((link) => (
              <li key={link.title} className="border-l-4 border-amber pl-4">
                <p className="font-semibold break-words">{link.title}</p>
                <p className="text-soft">{link.explanation} <Citations ids={link.evidence} /></p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {agreements.length > 0 && (
        <section aria-labelledby="agreements">
          <h2 id="agreements" className="text-xl font-bold">Confirmed by two sources</h2>
          <ul className="mt-2 space-y-1">
            {agreements.map((link) => <li key={link.title} className="break-words">{link.title} <Citations ids={link.evidence} /></li>)}
          </ul>
        </section>
      )}
      {connections.length > 0 && (
        <section aria-labelledby="connections">
          <h2 id="connections" className="text-xl font-bold">Connections between files and pages</h2>
          <ul className="mt-2 space-y-2">
            {connections.map((link) => (
              <li key={link.title}>
                <p className="break-words">{link.title} <Citations ids={link.evidence} /></p>
                <p className="text-soft">{link.explanation}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {events.length > 0 && (
        <section aria-labelledby="timeline">
          <h2 id="timeline" className="text-xl font-bold">Timeline</h2>
          <ol className="mt-3 border-l-2 border-line">
            {events.map((event) => (
              <li key={event.date + event.label} className="relative pb-4 pl-6 last:pb-0">
                <span className={`absolute -left-[7px] top-2 size-3 rounded-full ${event.date > today ? "border-2 border-amber bg-ground" : "bg-amber"}`} aria-hidden="true" />
                <time dateTime={event.date} className="text-soft">
                  {new Date(`${event.date}T00:00`).toLocaleDateString(undefined, { dateStyle: "long" })}
                  {event.date > today && " (in the future)"}
                </time>
                <p className="break-words">{event.label} <Citations ids={[event.id]} /></p>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}

/** The picture itself, with the error level picture one click away. */
function ImagePanel({ file }: { file: FileInfo }) {
  const pictures = file.views.filter((view) => view !== "ela");
  const [view, setView] = useState<"image" | "ela">("image");
  if (pictures.length === 0) return null;
  const source = view === "ela" ? fileView(file.id, "ela") : fileView(file.id, pictures.includes("preview") ? "preview" : "original");
  return (
    <figure className="mt-3 mb-2">
      {file.views.includes("ela") && (
        <div role="group" aria-label="Picture" className="mb-2 inline-flex rounded-lg border border-line p-1">
          {(["image", "ela"] as const).map((entry) => (
            <button key={entry} type="button" aria-pressed={view === entry} onClick={() => setView(entry)}
              className={`min-h-9 rounded-md px-3 ${view === entry ? "bg-raised font-semibold" : "text-soft"}`}>
              {entry === "image" ? "Image" : "Error levels"}
            </button>
          ))}
        </div>
      )}
      <img src={source} alt={view === "ela" ? `Error level picture of ${file.name}` : file.name}
        className="max-h-[28rem] w-auto max-w-full rounded-lg border border-line bg-panel" />
      <figcaption className="mt-2 max-w-[62ch] text-soft">
        {view === "ela"
          ? "Brighter areas changed more when saved again. Compare similar surfaces: edges and text are always bright."
          : `${file.format}, ${file.size < 1e6 ? `${Math.max(1, Math.round(file.size / 1e3))} KB` : `${(file.size / 1e6).toFixed(1)} MB`}. Shown upright, as cameras record it.`}
      </figcaption>
    </figure>
  );
}

function ConclusionRow({ entry }: { entry: Conclusion }) {
  return (
    <li className="py-4">
      <p className="font-semibold break-words">{entry.statement}</p>
      {entry.detail && <p className="text-soft break-words">{entry.detail}</p>}
      <p className="mt-1 text-soft">
        {entry.kind === "hypothesis" ? "Unverified idea" : "Interpretation"} by {entry.origin === "ai" ? "the AI" : "a fixed rule"},{" "}
        {levelLabel[entry.confidence].toLowerCase()} confidence. Based on <Citations ids={entry.evidence} />
      </p>
    </li>
  );
}

function Findings({ item }: { item: Investigation }) {
  const targets = [...new Set(item.tasks.map((task) => task.label))];
  const targetOf = new Map(item.tasks.map((task) => [task.id, task.label]));
  return (
    <section aria-labelledby="findings" className="min-w-0">
      <h2 id="findings" className="text-2xl font-bold tracking-tight">Findings</h2>
      {item.evidence.length === 0 && (
        <p className="mt-3 max-w-[60ch] text-soft">
          {["completed", "cancelled"].includes(item.status)
            ? "Nothing was found. The list of steps shows what each source answered."
            : "Findings appear here as soon as a source answers."}
        </p>
      )}
      {targets.map((target) => {
        const found = item.evidence.filter((entry) => targetOf.get(entry.task_id) === target);
        if (found.length === 0) return null;
        return (
          <section key={target} className="mt-6">
            <h3 className="text-lg font-bold break-words">{target}</h3>
            {item.files.filter((file) => file.name === target && file.kind === "image").map((file) => <ImagePanel key={file.id} file={file} />)}
            <ul className="mt-2 divide-y divide-line border-y border-line">
              {found.map((entry) => <Finding key={entry.id} entry={entry} />)}
            </ul>
          </section>
        );
      })}
    </section>
  );
}

function Finding({ entry }: { entry: Evidence }) {
  const { hash, key } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (hash !== `#${entry.id}`) return;
    setOpen(true);
    document.getElementById(entry.id)?.scrollIntoView({ block: "center" });
  }, [hash, key, entry.id]);
  const [nature, natureHelp] = natureLabel[entry.nature];
  const safeUrl = entry.source_url?.startsWith("https://") ? entry.source_url : null;
  return (
    <li id={entry.id} className="py-5">
      <p className="text-soft">{topicLabel[entry.topic] ?? entry.topic}</p>
      <p className="max-w-[70ch] text-lg font-semibold leading-snug break-words">{entry.statement}</p>
      <p className="mt-1.5 max-w-[70ch] text-soft">{entry.meaning}</p>
      <Collapsible.Root open={open} onOpenChange={setOpen}>
        <div className="mt-2 flex flex-wrap items-center gap-x-5 text-soft">
          <span>{nature}</span>
          <span>{levelLabel[entry.confidence]} confidence</span>
          {entry.verification !== "single_source" && <span>{verificationLabel[entry.verification]}</span>}
          <Collapsible.Trigger className="min-h-11 text-ink underline underline-offset-4">
            {open ? "Hide evidence" : "Show evidence"}<span className="sr-only"> {entry.id}</span>
          </Collapsible.Trigger>
        </div>
        <Collapsible.Content>
          <dl className="mt-2 grid gap-x-6 gap-y-2 rounded-lg bg-panel p-4 sm:grid-cols-[9rem_1fr]">
            <Row label="Number">{entry.id}</Row>
            <Row label="Source">
              {safeUrl ? <a href={safeUrl} target="_blank" rel="noreferrer" className="underline underline-offset-4">{entry.source_name}</a> : entry.source_name}
            </Row>
            <Row label="Collected">{when(entry.retrieved_at)} by {entry.method}</Row>
            <Row label="Type">{nature}. {natureHelp}</Row>
            <Row label="Source quality">{levelLabel[entry.reliability]}</Row>
            <Row label="Cross-check">{verificationLabel[entry.verification]}</Row>
            <Row label="What it said"><pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words font-sans">{entry.excerpt}</pre></Row>
          </dl>
        </Collapsible.Content>
      </Collapsible.Root>
    </li>
  );
}

const Row = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <><dt className="text-soft">{label}</dt><dd className="min-w-0 break-words">{children}</dd></>
);

const taskIcon = { pending: Clock, running: LoaderCircle, waiting: Clock, done: Check, failed: X, skipped: Minus };
const taskColor = { pending: "text-soft", running: "text-amber animate-spin", waiting: "text-amber", done: "text-good", failed: "text-bad", skipped: "text-soft" };

function Steps({ tasks }: { tasks: Task[] }) {
  return (
    <section aria-labelledby="steps">
      <h2 id="steps" className="text-2xl font-bold tracking-tight">Steps</h2>
      <ol className="mt-4 space-y-4">
        {tasks.map((task) => {
          const Icon = taskIcon[task.status];
          return (
            <li key={task.id} className="flex gap-3">
              <Icon className={`mt-0.5 size-5 shrink-0 ${taskColor[task.status]}`} aria-hidden="true" />
              <div className="min-w-0">
                <p className="font-semibold leading-snug">{task.title}</p>
                <p className="text-soft break-words">{task.label}</p>
                <p className={task.status === "failed" ? "text-bad" : "text-soft"}>
                  {task.message ?? taskLabel[task.status]}
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
