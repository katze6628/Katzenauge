import { Search } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { useInvestigations, useModules, type Target } from "../api";
import { InvestigationList } from "../components/InvestigationList";
import { Button, buttonClass, inputClass, Loading, Page, Problem } from "../components/ui";

export function Investigations() {
  const { data, isPending, error } = useInvestigations();
  return (
    <Page title="Investigations">
      <Link to="/new" className={buttonClass("main")}>Start new investigation</Link>
      <div className="mt-8">
        {isPending && <Loading />}
        <Problem error={error} />
        {data && data.length > 0 && <InvestigationList items={data} />}
        {data?.length === 0 && (
          <p className="max-w-[60ch] text-soft">
            Nothing here yet. Start with a domain such as example.com, and Katzenauge shows who runs it and
            what is connected to it.
          </p>
        )}
      </div>
    </Page>
  );
}

const pages = {
  domain: { title: "Domains", module: "domains", label: "Domain or web address", placeholder: "example.com" },
  ip: { title: "IP addresses", module: "network", label: "IP address", placeholder: "93.184.216.34" },
};

/** A shortcut into the wizard, with the investigations of this kind below. */
export function TypePage({ type }: { type: Target["type"] }) {
  const page = pages[type];
  const navigate = useNavigate();
  const [value, setValue] = useState("");
  const module = useModules().data?.find((entry) => entry.id === page.module);
  const { data, error } = useInvestigations();
  const mine = data?.filter((item) => item.starting_points.some((point) => point.type === type)) ?? [];
  const submit = (event: FormEvent) => {
    event.preventDefault();
    navigate("/new", { state: { start: value.trim() } });
  };
  return (
    <Page title={page.title} intro={module?.summary}>
      <form onSubmit={submit}>
        <label htmlFor="value" className="font-semibold">{page.label}</label>
        <div className="mt-2 flex flex-wrap gap-3">
          <input id="value" required value={value} onChange={(event) => setValue(event.target.value)}
            placeholder={page.placeholder} autoCapitalize="none" spellCheck={false} className={`${inputClass} max-w-md`} />
          <Button tone="main" type="submit"><Search className="size-5" aria-hidden="true" />Plan the search</Button>
        </div>
      </form>
      {type === "ip" && (
        <p className="mt-6 max-w-[62ch] border-l-4 border-amber pl-4">
          An IP address leads to a provider and a rough region. It does not reveal who is using it or where they live.
        </p>
      )}
      {module && (
        <section className="mt-10">
          <h2 className="text-xl font-bold">What you will learn</h2>
          <ul className="mt-3 list-disc space-y-1 pl-5 text-soft">
            {module.capabilities.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </section>
      )}
      <Problem error={error} />
      {mine.length > 0 && (
        <section className="mt-10">
          <h2 className="mb-4 text-xl font-bold">Earlier investigations</h2>
          <InvestigationList items={mine} />
        </section>
      )}
    </Page>
  );
}
