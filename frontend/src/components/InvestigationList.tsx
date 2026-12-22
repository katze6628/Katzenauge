import { Link } from "react-router";
import type { Summary } from "../api";
import { count, statusText, when } from "../labels";

export function InvestigationList({ items }: { items: Summary[] }) {
  return (
    <ul className="divide-y divide-line border-y border-line">
      {items.map((item) => (
        <li key={item.id}>
          <Link to={`/investigations/${item.id}`}
            className="-mx-3 grid gap-x-6 gap-y-1 rounded-lg px-3 py-4 hover:bg-raised sm:grid-cols-[1fr_auto]">
            <span className="min-w-0">
              <span className="block font-semibold break-words">{item.name}</span>
              <span className="text-soft">
                {statusText(item)}
                {["running", "pausing"].includes(item.status) && `, ${item.steps_ended} of ${item.steps_total} steps done`}
              </span>
            </span>
            <span className="text-soft sm:text-right">
              <span className="block">{count(item.evidence_count, "finding", "findings")}</span>
              <time dateTime={item.created_at}>{when(item.created_at)}</time>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
