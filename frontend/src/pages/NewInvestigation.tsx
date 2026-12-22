import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { FilePicker } from "../components/FilePicker";
import { api, useAIStatus, type FileInfo, type Purpose, useSettings, type Advice, type Investigation, type Limits, type Plan, type Scope } from "../api";
import { Advanced, Button, Field, inputClass, Page, Problem } from "../components/ui";

const limitFields: [keyof Limits, string, string, number][] = [
  ["max_minutes", "Time", "Minutes until it stops.", 720],
  ["max_sources", "Sources", "Public sources to consult.", 1000],
  ["max_tasks", "Steps", "Individual lookups.", 1000],
  ["max_depth", "Depth", "1 examines only your starting points.", 10],
];

function groupTitle(type: string, targets: string[]) {
  if (type === "username") return targets.map((name) => `@${name}`).join(", ");
  if (type === "search") return targets.map((phrase) => `Search for “${phrase}”`).join(", ");
  return targets.join(", ");
}

const aiSteps: [string, string, string][] = [
  ["research.follow_up", "Look further if it helps", "The AI may pick up to three discovered domains or addresses per round. The same steps then run for them, within your limits."],
  ["research.analysis", "Write a summary", "The AI answers your question from the findings. Statements without matching evidence are discarded."],
];

function AdviceBox({ advice, pending, error, skipped, onApply }: {
  advice?: Advice; pending: boolean; error: unknown; skipped: string[]; onApply: (ids: string[]) => void;
}) {
  const drop = advice?.steps.filter((step) => !step.keep).map((step) => step.step) ?? [];
  const open = drop.some((id) => !skipped.includes(id));
  return (
    <div role="status">
      {pending && <p className="mt-5 text-soft">The AI is reading your objective. You can start without waiting.</p>}
      {Boolean(error) && <p className="mt-5 text-soft">The AI could not review the plan: {(error as Error).message}</p>}
      {advice && (
        <div className="mt-6 max-w-2xl rounded-2xl bg-panel p-5">
          <h2 className="font-bold">What the AI understood</h2>
          <p className="mt-1">{advice.understanding}</p>
          {advice.cannot_answer && <p className="mt-2 text-soft">These steps cannot answer: {advice.cannot_answer}</p>}
          {drop.length === 0 && <p className="mt-2 text-soft">It suggests keeping all steps.</p>}
          {open && (
            <Button className="mt-4" onClick={() => onApply([...new Set([...skipped, ...drop])])}>
              Leave out {drop.length === 1 ? "the suggested step" : `the ${drop.length} suggested steps`}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

export function NewInvestigation() {
  const location = useLocation();
  const navigate = useNavigate();
  const client = useQueryClient();
  const settings = useSettings();
  const state = location.state as { start?: string; files?: FileInfo[] } | null;
  const given = state?.start ?? "";
  const [files, setFiles] = useState<FileInfo[]>(state?.files ?? []);
  const [name, setName] = useState("");
  const [objective, setObjective] = useState("");
  const [points, setPoints] = useState(given);
  const [scope, setScope] = useState<Scope>("full");
  const [limits, setLimits] = useState<Partial<Limits>>({});
  const [skipped, setSkipped] = useState<string[]>([]);
  const [purpose, setPurpose] = useState<Purpose | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  // One starting point per line. Phrases may contain spaces, so only lines separate them.
  const list = points.split("\n").map((line) => line.trim()).filter(Boolean);
  const usernames = list.some((line) => line.startsWith("@"));
  const fileIds = files.map((file) => file.id);
  const effective = settings.data && { ...settings.data.research, ...limits };

  const ai = useAIStatus().data;
  const ready = ai?.state === "ready";
  const advice = useMutation({
    mutationFn: () => api<Advice>("/plan/advice", "POST", { starting_points: list, files: fileIds, scope, objective }),
  });
  const askAdvice = advice.mutate;

  const plan = useMutation({
    mutationFn: () => api<Plan>("/plan", "POST", { starting_points: list, files: fileIds, scope }),
    onSuccess: (result) => {
      const usable = result.problems.length === 0 && result.targets.length > 0;
      setSkipped([]);
      setReviewing(usable);
      advice.reset();
      if (usable && ready && objective.trim().length >= 3) askAdvice();
    },
  });
  const create = useMutation({
    mutationFn: () => api<Investigation>("/investigations", "POST", {
      name, objective, starting_points: list, files: fileIds, scope, purpose: usernames ? purpose : null, skipped_steps: skipped, limits: effective,
    }),
    onSuccess: (created) => {
      client.setQueryData(["investigation", created.id], created);
      client.invalidateQueries({ queryKey: ["investigations"] });
      navigate(`/investigations/${created.id}`);
    },
  });
  useEffect(() => { if (reviewing) heading.current?.focus(); }, [reviewing]);
  // Someone who arrives with a starting point has already said what to look for.
  const planNow = plan.mutate;
  const arrivedWith = Boolean(given || state?.files?.length);
  useEffect(() => { if (arrivedWith) planNow(); }, [arrivedWith, planNow]);

  if (reviewing && plan.data) {
    // Follow-up steps count as well, but alone they would never start.
    const chosen = plan.data.groups
      .filter((group) => !group.follow_up)
      .flatMap((group) => group.steps)
      .filter((step) => step.ready && !skipped.includes(step.step)).length;
    const suggestion = (id: string) => advice.data?.steps.find((step) => step.step === id && !step.keep)?.reason;
    const toggle = (id: string) =>
      setSkipped(skipped.includes(id) ? skipped.filter((entry) => entry !== id) : [...skipped, id]);
    const groups = plan.data.groups.filter((group) => !group.follow_up || (effective?.max_depth ?? 2) > 1);
    return (
      <div>
        <h1 ref={heading} tabIndex={-1} className="text-3xl font-bold tracking-tight outline-none">Review the plan</h1>
        <p className="mt-2 max-w-[62ch] text-lg text-soft">
          Nothing has run yet. Untick any step you do not want.
        </p>
        <AdviceBox advice={advice.data} pending={advice.isPending} error={advice.error} skipped={skipped} onApply={setSkipped} />
        <div className="mt-8 space-y-10">
          {groups.map((group) => (
            <fieldset key={`${group.target_type}${group.follow_up}`}>
              <legend className="text-xl font-bold break-words">
                {group.follow_up
                  ? group.target_type === "page" ? "Then, for the pages found" : "Then, for the addresses found"
                  : groupTitle(group.target_type, group.targets)}
              </legend>
              {group.follow_up && (
                <p className="mt-1 text-soft">
                  {group.target_type === "page"
                    ? "The first three results of each search are read, if the site allows it."
                    : "Up to four internet addresses behind each domain are examined as well."}
                </p>
              )}
              <ul className="mt-3 divide-y divide-line border-y border-line">
                {group.steps.map((step) => (
                  <li key={step.step}>
                    <label className={`flex items-start gap-4 py-4 ${step.ready ? "cursor-pointer" : ""}`}>
                      <input type="checkbox" className="mt-1 size-5 accent-amber" disabled={!step.ready}
                        checked={step.ready && !skipped.includes(step.step)}
                        onChange={() => toggle(step.step)} />
                      <span>
                        <span className="block font-semibold">{step.title}</span>
                        <span className="text-soft">
                          {step.ready && `Asks ${step.contacts}`}
                          {step.missing === "key" && <>Not available until you save a key for {step.contacts}. <Link to="/settings/sources" className="text-ink underline">Add a key</Link></>}
                          {step.missing === "ai" && <>Needs your local AI. <Link to="/settings/ai" className="text-ink underline">Set up local AI</Link></>}
                          {step.missing === "vision" && <>Needs an AI model that understands images. <Link to="/settings/ai" className="text-ink underline">Choose one</Link></>}
                          {suggestion(step.step) && step.ready && (
                            <span className="block text-ink">The AI suggests leaving this out: {suggestion(step.step)}</span>
                          )}
                        </span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            </fieldset>
          ))}
        </div>
        <fieldset className="mt-10">
          <legend className="text-xl font-bold">Then, on this computer</legend>
          <p className="mt-1 text-soft">The findings are always compared with each other. Your local AI can do more.</p>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {aiSteps.filter(([id]) => id !== "research.follow_up" || (effective?.max_depth ?? 2) > 1).map(([id, title, help]) => (
              <li key={id}>
                <label className={`flex items-start gap-4 py-4 ${ready ? "cursor-pointer" : ""}`}>
                  <input type="checkbox" className="mt-1 size-5 accent-amber" disabled={!ready}
                    checked={ready && !skipped.includes(id)} onChange={() => toggle(id)} />
                  <span><span className="block font-semibold">{title}</span><span className="text-soft">{help}</span></span>
                </label>
              </li>
            ))}
          </ul>
          {!ready && ai && (
            <p className="mt-3">{ai.title}. <Link to="/settings/ai" className="underline">Set up local AI</Link></p>
          )}
        </fieldset>
        <p className="mt-6 max-w-[62ch] text-soft">
          The services named here learn which domain or address you look up. Your files, objective and results stay on this computer.
        </p>
        {usernames && (
          <fieldset className="mt-8 max-w-2xl rounded-2xl bg-panel p-5">
            <legend className="sr-only">Why do you look up these usernames?</legend>
            <p className="font-bold">Why do you look up these usernames?</p>
            <p className="mt-1 text-soft">Katzenauge does this only for these purposes. Your answer is recorded with the investigation.</p>
            {([
              ["own", "They are my own accounts"],
              ["authorized", "Authorized work, such as a security check with permission"],
              ["organization", "They belong to an organization, such as a company or project"],
            ] as const).map(([value, label]) => (
              <label key={value} className="flex min-h-11 cursor-pointer items-center gap-4">
                <input type="radio" name="purpose" checked={purpose === value} onChange={() => setPurpose(value)} className="size-5 accent-amber" />
                {label}
              </label>
            ))}
          </fieldset>
        )}
        <Problem error={create.error} />
        <div className="mt-6 flex flex-wrap gap-3">
          <Button tone="main" disabled={chosen === 0 || create.isPending || (usernames && !purpose)} onClick={() => create.mutate()}>Start investigation</Button>
          <Button disabled={create.isPending} onClick={() => setReviewing(false)}>Back to the description</Button>
        </div>
      </div>
    );
  }

  const submit = (event: FormEvent) => { event.preventDefault(); plan.mutate(); };
  const problems = plan.data?.problems ?? [];
  return (
    <Page title="New investigation" intro="Say where to start, or add files. You see every step before anything runs.">
      <form onSubmit={submit} className="max-w-2xl space-y-7">
        <div>
          <label htmlFor="points" className="font-semibold">Where should the search start?</label>
          <p id="points-help" className="text-soft">
            One per line: a domain, web address or IP address, @username, or words to search for.
          </p>
          <textarea id="points" required={files.length === 0} rows={3} value={points} autoCapitalize="none" spellCheck={false}
            aria-describedby="points-help" aria-invalid={problems.length > 0} placeholder={"example.com\n@username\nannual report acme"}
            onChange={(event) => { setPoints(event.target.value); plan.reset(); }}
            className={`${inputClass} mt-2 py-2.5`} />
          {problems.map((problem) => <Problem key={problem.text} error={new Error(`${problem.text}: ${problem.message}`)} />)}
        </div>
        <div>
          <p className="font-semibold">Files <span className="font-normal text-soft">Optional</span></p>
          <p className="mb-2 text-soft">Documents (PDF, Word, text, HTML) and images (JPEG, PNG, WebP, TIFF, GIF, BMP), up to 100 MB each.</p>
          <FilePicker files={files} onChange={(next) => { setFiles(next); plan.reset(); }} />
        </div>
        <div>
          <label htmlFor="objective" className="font-semibold">What do you want to find out? <span className="font-normal text-soft">Optional</span></label>
          <p id="objective-help" className="text-soft">Your local AI uses this to review the plan and write the summary.</p>
          <textarea id="objective" rows={2} maxLength={2000} value={objective} aria-describedby="objective-help"
            onChange={(event) => setObjective(event.target.value)} className={`${inputClass} mt-2 py-2.5`} />
        </div>
        <div>
          <label htmlFor="name" className="font-semibold">Name <span className="font-normal text-soft">Optional</span></label>
          <input id="name" maxLength={120} value={name} onChange={(event) => setName(event.target.value)} className={`${inputClass} mt-2`} />
        </div>
        <fieldset>
          <legend className="font-semibold">How thorough?</legend>
          {([
            ["full", "Thorough", "Every available step, including subdomains and estimated regions."],
            ["quick", "Quick", "Only registration, DNS and provider."],
          ] as const).map(([value, label, help]) => (
            <label key={value} className="flex min-h-11 cursor-pointer items-start gap-4 py-2">
              <input type="radio" name="scope" checked={scope === value} onChange={() => setScope(value)} className="mt-1 size-5 accent-amber" />
              <span><span className="block font-semibold">{label}</span><span className="text-soft">{help}</span></span>
            </label>
          ))}
        </fieldset>
        {effective && (
          <Advanced label="Limits for this investigation">
            <div className="divide-y divide-line border-y border-line">
              {limitFields.map(([key, label, help, max]) => (
                <Field key={key} id={key} label={label} help={help}>
                  <input id={key} type="number" required min={1} max={max} value={effective[key] || ""}
                    aria-describedby={`${key}-help`} className={inputClass}
                    onChange={(event) => setLimits({ ...limits, [key]: event.target.valueAsNumber || 0 })} />
                </Field>
              ))}
            </div>
          </Advanced>
        )}
        <Problem error={plan.error} />
        <Button tone="main" type="submit" disabled={plan.isPending || (list.length === 0 && files.length === 0)}>Review the plan</Button>
      </form>
    </Page>
  );
}
