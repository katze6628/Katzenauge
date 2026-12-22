import { Link } from "react-router";
import { useAIStatus, useChecks, useInvestigations, useModules, useRecentEvidence, type AIStatus } from "../api";
import { Eye } from "../components/Eye";
import { InvestigationList } from "../components/InvestigationList";
import { buttonClass, Loading, Problem, StatusIcon } from "../components/ui";

const nextStep: Record<AIStatus["state"], string> = {
  ready: "Test the AI model",
  not_installed: "Set up local AI",
  not_running: "Check local AI",
  no_models: "Set up local AI",
  no_model_selected: "Choose an AI model",
  model_missing: "Choose an AI model",
  model_blocked: "Choose an AI model",
  error: "Check local AI",
};

export function Dashboard() {
  const ai = useAIStatus();
  const checks = useChecks();
  const modules = useModules();
  const investigations = useInvestigations();
  const evidence = useRecentEvidence();
  const open = checks.data?.filter((check) => check.status !== "ok" && check.id !== "ai") ?? [];

  return (
    <div className="space-y-14">
      <section className="grid items-center gap-8 md:grid-cols-[1fr_auto]">
        <div>
          <h1 className="text-4xl font-bold leading-tight tracking-tight sm:text-5xl">See beyond the surface</h1>
          <p className="mt-4 max-w-[58ch] text-lg text-soft">
            Katzenauge gathers public information, shows where each finding comes from, and keeps the
            analysis on this computer.
          </p>
          <Link to="/new" className={`${buttonClass("main")} mt-6`}>Start new investigation</Link>
        </div>
        <Eye awake={ai.data?.state === "ready"} className="w-44 sm:w-56" />
      </section>

      {investigations.data && investigations.data.length > 0 && (
        <div className="grid gap-x-14 gap-y-12 lg:grid-cols-[3fr_2fr]">
          <section aria-labelledby="recent-heading">
            <h2 id="recent-heading" className="mb-4 text-xl font-bold">Recent investigations</h2>
            <InvestigationList items={investigations.data.slice(0, 4)} />
          </section>
          {evidence.data && evidence.data.length > 0 && (
            <section aria-labelledby="evidence-heading">
              <h2 id="evidence-heading" className="mb-4 text-xl font-bold">Latest findings</h2>
              <ul className="space-y-4">
                {evidence.data.map((entry) => (
                  <li key={entry.investigation_id + entry.id}>
                    <Link to={`/investigations/${entry.investigation_id}`} className="block hover:underline">
                      <span className="line-clamp-2 break-words">{entry.statement}</span>
                      <span className="text-soft">{entry.investigation_name}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
      <Problem error={investigations.error ?? evidence.error} />

      <div className="grid gap-x-14 gap-y-12 lg:grid-cols-[3fr_2fr]">
        <section aria-labelledby="modules-heading">
          <h2 id="modules-heading" className="text-xl font-bold">What you can investigate</h2>
          <p className="mt-1 text-soft">
            This is stage 3 of 7. The rest arrives in the stages shown.
          </p>
          {modules.isPending && <Loading />}
          <Problem error={modules.error} />
          <ul className="mt-4 divide-y divide-line border-y border-line">
            {modules.data?.map((module) => (
              <li key={module.id} className="flex items-baseline justify-between gap-6 py-4">
                <div>
                  <h3 className="font-semibold">{module.name}</h3>
                  <p className="text-soft">{module.summary}</p>
                </div>
                <span className="shrink-0 text-sm text-soft">
                  {module.available ? "Available" : `Stage ${module.stage}`}
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="system-heading">
          <h2 id="system-heading" className="text-xl font-bold">This computer</h2>
          <div role="status" className="mt-4">
            {ai.data && (
              <div className="flex gap-3">
                <StatusIcon status={ai.data.state === "ready" ? "ok" : "attention"} />
                <div>
                  <h3 className="font-semibold leading-snug">{ai.data.title}</h3>
                  <p className="text-soft">{ai.data.message}{ai.data.state !== "ready" && " Investigations work without it, but without a written summary."}</p>
                  <Link to="/settings/ai" className="underline underline-offset-4">{nextStep[ai.data.state]}</Link>
                </div>
              </div>
            )}
            <Problem error={ai.error} />
          </div>
          {checks.isPending && <Loading />}
          <Problem error={checks.error} />
          {checks.data && open.length === 0 && (
            <p className="mt-4 flex gap-3"><StatusIcon status="ok" />The system check found nothing else to do.</p>
          )}
          <ul className="mt-4 space-y-4">
            {open.map((check) => (
              <li key={check.id} className="flex gap-3">
                <StatusIcon status={check.status} />
                <div>
                  <h3 className="font-semibold leading-snug">{check.label}</h3>
                  <p className="text-soft">{check.message}</p>
                </div>
              </li>
            ))}
          </ul>
          {checks.data && (
            <Link to="/settings/system" className={`${buttonClass("quiet")} mt-5`}>Open the system check</Link>
          )}
        </section>
      </div>
    </div>
  );
}
