import { Download, FileText } from "lucide-react";
import { Link } from "react-router";
import { useInvestigations } from "../api";
import { buttonClass, Loading, Page, Problem } from "../components/ui";
import { count, statusText, when } from "../labels";

export const reportUrl = (id: string) => `/api/v1/investigations/${id}/report.pdf`;

export function Reports() {
  const { data, isPending, error } = useInvestigations();
  const ready = data?.filter((item) => item.evidence_count > 0 && !["running", "pausing"].includes(item.status)) ?? [];
  return (
    <Page title="Reports" intro="Every investigation that found something can become a report with sources, timeline and confidence levels.">
      {isPending && <Loading />}
      <Problem error={error} />
      {data && ready.length === 0 && (
        <>
          <p className="text-soft">There is nothing to report yet.</p>
          <Link to="/new" className={`${buttonClass("main")} mt-5`}>Start new investigation</Link>
        </>
      )}
      {ready.length > 0 && (
        <ul className="divide-y divide-line border-y border-line">
          {ready.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center justify-between gap-4 py-4">
              <div className="min-w-0">
                <Link to={`/investigations/${item.id}`} className="font-semibold break-words hover:underline">{item.name}</Link>
                <p className="text-soft">{statusText(item)}, {count(item.evidence_count, "finding", "findings")}, {when(item.created_at)}</p>
              </div>
              <div className="flex flex-wrap gap-3">
                <a href={reportUrl(item.id)} target="_blank" rel="noreferrer" className={buttonClass("quiet")}>
                  <FileText className="size-5" aria-hidden="true" />Open PDF<span className="sr-only"> for {item.name}</span>
                </a>
                <a href={`/api/v1/investigations/${item.id}/export`} download className={buttonClass("quiet")}>
                  <Download className="size-5" aria-hidden="true" />JSON<span className="sr-only"> for {item.name}</span>
                </a>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}
