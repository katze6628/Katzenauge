import { Link } from "react-router";
import { useModules } from "../api";
import { buttonClass, Page } from "../components/ui";
import type { Destination } from "../navigation";

export function Planned({ destination }: { destination: Destination }) {
  const { stage, summary, module: id } = destination.planned!;
  const module = useModules().data?.find((entry) => entry.id === id);
  return (
    <Page title={destination.label} intro={summary}>
      <p className="max-w-[62ch] border-l-4 border-amber pl-4">
        This section is not built yet. It is planned for stage {stage} of 7.
      </p>
      {module && (
        <section className="mt-8">
          <h2 className="text-xl font-bold">Planned features</h2>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-soft">
            {module.capabilities.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </section>
      )}
      <Link to="/" className={`${buttonClass("quiet")} mt-8`}>Back to the dashboard</Link>
    </Page>
  );
}
