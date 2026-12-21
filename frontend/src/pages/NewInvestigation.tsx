import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { api, useSettings, type Investigation, type Limits, type Plan, type Scope } from "../api";
import { Advanced, Button, Field, inputClass, Page, Problem } from "../components/ui";

const limitFields: [keyof Limits, string, string, number][] = [
  ["max_minutes", "Time", "Minutes until it stops.", 720],
  ["max_sources", "Sources", "Public sources to consult.", 1000],
  ["max_tasks", "Steps", "Individual lookups.", 1000],
  ["max_depth", "Depth", "1 examines only your starting points.", 10],
];

export function NewInvestigation() {
  const location = useLocation();
  const navigate = useNavigate();
  const client = useQueryClient();
  const settings = useSettings();
  const given = (location.state as { start?: string } | null)?.start ?? "";
  const [name, setName] = useState("");
  const [objective, setObjective] = useState("");
  const [points, setPoints] = useState(given);
  const [scope, setScope] = useState<Scope>("full");
  const [limits, setLimits] = useState<Partial<Limits>>({});
  const [skipped, setSkipped] = useState<string[]>([]);
  const [reviewing, setReviewing] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const list = points.split(/[\s,;]+/).filter(Boolean);
  const effective = settings.data && { ...settings.data.research, ...limits };

  const plan = useMutation({
    mutationFn: () => api<Plan>("/plan", "POST", { starting_points: list, scope }),
    onSuccess: (result) => {
      setSkipped([]);
      setReviewing(result.problems.length === 0 && result.targets.length > 0);
    },
  });
  const create = useMutation({
    mutationFn: () => api<Investigation>("/investigations", "POST", {
      name, objective, starting_points: list, scope, skipped_steps: skipped, limits: effective,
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
  useEffect(() => { if (given) planNow(); }, [given, planNow]);

  if (reviewing && plan.data) {
    // Follow-up steps count as well, but alone they would never start.
    const chosen = plan.data.groups
      .filter((group) => !group.follow_up)
      .flatMap((group) => group.steps)
      .filter((step) => step.ready && !skipped.includes(step.step)).length;
    const groups = plan.data.groups.filter((group) => !group.follow_up || (effective?.max_depth ?? 2) > 1);
    return (
      <div>
        <h1 ref={heading} tabIndex={-1} className="text-3xl font-bold tracking-tight outline-none">Review the plan</h1>
        <p className="mt-2 max-w-[62ch] text-lg text-soft">
          Nothing has been searched yet. These steps follow fixed rules. Planning by the AI arrives in stage 3.
        </p>
        <div className="mt-8 space-y-10">
          {groups.map((group) => (
            <fieldset key={`${group.target_type}${group.follow_up}`}>
              <legend className="text-xl font-bold break-words">
                {group.follow_up ? "Then, for the addresses found" : group.targets.join(", ")}
              </legend>
              {group.follow_up && (
                <p className="mt-1 text-soft">Up to four internet addresses behind each domain are examined as well.</p>
              )}
              <ul className="mt-3 divide-y divide-line border-y border-line">
                {group.steps.map((step) => (
                  <li key={step.step}>
                    <label className={`flex items-start gap-4 py-4 ${step.ready ? "cursor-pointer" : ""}`}>
                      <input type="checkbox" className="mt-1 size-5 accent-amber" disabled={!step.ready}
                        checked={step.ready && !skipped.includes(step.step)}
                        onChange={(event) => setSkipped(event.target.checked
                          ? skipped.filter((id) => id !== step.step) : [...skipped, step.step])} />
                      <span>
                        <span className="block font-semibold">{step.title}</span>
                        <span className="text-soft">
                          {step.ready ? `Asks ${step.contacts}` : `Not available until you save a key for ${step.contacts}. `}
                          {!step.ready && <Link to="/settings/sources" className="text-ink underline">Add a key</Link>}
                        </span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            </fieldset>
          ))}
        </div>
        <p className="mt-6 max-w-[62ch] text-soft">
          The services named here learn which domain or address you look up. Your objective and results stay on this computer.
        </p>
        <Problem error={create.error} />
        <div className="mt-6 flex flex-wrap gap-3">
          <Button tone="main" disabled={chosen === 0 || create.isPending} onClick={() => create.mutate()}>Start investigation</Button>
          <Button disabled={create.isPending} onClick={() => setReviewing(false)}>Back to the description</Button>
        </div>
      </div>
    );
  }

  const submit = (event: FormEvent) => { event.preventDefault(); plan.mutate(); };
  const problems = plan.data?.problems ?? [];
  return (
    <Page title="New investigation" intro="Say where to start. You see every step before anything is searched.">
      <form onSubmit={submit} className="max-w-2xl space-y-7">
        <div>
          <label htmlFor="points" className="font-semibold">Where should the search start?</label>
          <p id="points-help" className="text-soft">Domains, web addresses or IP addresses. Put each on its own line.</p>
          <textarea id="points" required rows={3} value={points} autoCapitalize="none" spellCheck={false}
            aria-describedby="points-help" aria-invalid={problems.length > 0} placeholder="example.com"
            onChange={(event) => { setPoints(event.target.value); plan.reset(); }}
            className={`${inputClass} mt-2 py-2.5`} />
          {problems.map((problem) => <Problem key={problem.text} error={new Error(`${problem.text}: ${problem.message}`)} />)}
        </div>
        <div>
          <label htmlFor="objective" className="font-semibold">What do you want to find out? <span className="font-normal text-soft">Optional</span></label>
          <p id="objective-help" className="text-soft">A note for you and the export. It does not change the steps yet.</p>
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
        <Button tone="main" type="submit" disabled={plan.isPending || list.length === 0}>Review the plan</Button>
      </form>
    </Page>
  );
}
