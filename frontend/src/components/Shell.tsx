import { Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { Tooltip } from "radix-ui";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router";
import { useAIStatus, useSettings } from "../api";
import { destinations } from "../navigation";
import { Eye } from "./Eye";

const STORAGE_KEY = "katzenauge.sidebar";

function useTheme() {
  const theme = useSettings().data?.appearance.theme;
  useEffect(() => {
    if (!theme) return;
    const light = window.matchMedia("(prefers-color-scheme: light)");
    const apply = () => {
      const chosen = theme === "system" ? (light.matches ? "light" : "dark") : theme;
      document.documentElement.dataset.theme = chosen;
    };
    apply();
    light.addEventListener("change", apply);
    return () => light.removeEventListener("change", apply);
  }, [theme]);
}

function Navigation({ narrow }: { narrow: boolean }) {
  return (
    <ul className="space-y-0.5">
      {destinations.map(({ path, label, icon: Icon, planned }) => {
        const name = planned ? `${label}, planned` : label;
        const link = (
          <NavLink
            to={path}
            end={path === "/"}
            aria-label={name}
            className={({ isActive }) =>
              `flex min-h-11 items-center gap-3 rounded-lg px-3 transition-colors hover:bg-raised ${
                isActive ? "bg-raised font-semibold text-ink" : "text-soft"
              }`
            }
          >
            <Icon className="size-5 shrink-0" aria-hidden="true" />
            {!narrow && <span className="grow whitespace-nowrap">{label}</span>}
            {!narrow && planned && <span className="text-sm font-normal">Planned</span>}
          </NavLink>
        );
        return (
          <li key={path}>
            {narrow ? (
              <Tooltip.Root>
                {/* The span keeps NavLink's className function out of Radix's class merging. */}
                <Tooltip.Trigger asChild><span className="block">{link}</span></Tooltip.Trigger>
                <Tooltip.Portal>
                  <Tooltip.Content side="right" sideOffset={8}
                    className="z-50 rounded-md border border-line bg-panel px-3 py-1.5 text-ink shadow-lg">
                    {name}
                  </Tooltip.Content>
                </Tooltip.Portal>
              </Tooltip.Root>
            ) : link}
          </li>
        );
      })}
    </ul>
  );
}

function AILine({ narrow }: { narrow: boolean }) {
  const { data, isError } = useAIStatus();
  const text = isError ? "Katzenauge is not answering" : (data?.title ?? "Checking local AI");
  return (
    <Link to="/settings/ai" aria-label={`Local AI: ${text}`} title={text}
      className="flex min-h-14 items-center gap-3 rounded-lg px-2 hover:bg-raised">
      <Eye awake={data?.state === "ready" && !isError} className="w-7 shrink-0" />
      {!narrow && (
        <span className="min-w-0 leading-tight">
          <span className="block font-semibold">{text}</span>
          {data?.active_model && <span className="block truncate text-sm text-soft">{data.active_model}</span>}
        </span>
      )}
    </Link>
  );
}

export function Shell() {
  useTheme();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [narrow, setNarrow] = useState(() => {
    try { return localStorage.getItem(STORAGE_KEY) === "narrow"; } catch { return false; }
  });
  useEffect(() => {
    try { localStorage.setItem(STORAGE_KEY, narrow ? "narrow" : "wide"); } catch { /* not essential */ }
  }, [narrow]);
  useEffect(() => {
    setOpen(false);
    window.scrollTo(0, 0);
  }, [pathname]);
  useEffect(() => {
    const close = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, []);
  const Toggle = narrow ? PanelLeftOpen : PanelLeftClose;

  return (
    <Tooltip.Provider delayDuration={200}>
      <a href="#content" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-panel focus:p-3">
        Skip to content
      </a>
      <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-line bg-ground px-4 lg:hidden">
        <span className="text-xl font-bold tracking-tight">Katzenauge</span>
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-controls="sidebar"
          aria-label={open ? "Close menu" : "Open menu"} className="grid size-11 place-items-center rounded-lg hover:bg-raised">
          {open ? <X /> : <Menu />}
        </button>
      </header>
      <div className="lg:flex">
        <aside id="sidebar"
          className={`${open ? "flex" : "hidden"} fixed inset-x-0 bottom-0 top-16 z-10 flex-col overflow-y-auto border-line bg-panel p-3 lg:sticky lg:top-0 lg:flex lg:h-dvh lg:shrink-0 lg:border-r ${narrow ? "lg:w-[4.75rem]" : "lg:w-72"}`}>
          <div className="mb-4 hidden items-center justify-between lg:flex">
            {!narrow && <span className="px-3 text-xl font-bold tracking-tight">Katzenauge</span>}
            <button type="button" onClick={() => setNarrow(!narrow)}
              aria-label={narrow ? "Expand sidebar" : "Collapse sidebar"}
              className="grid size-11 place-items-center rounded-lg text-soft hover:bg-raised">
              <Toggle className="size-5" />
            </button>
          </div>
          <nav aria-label="Main" className="grow"><Navigation narrow={narrow && !open} /></nav>
          <div className="mt-4 border-t border-line pt-3"><AILine narrow={narrow && !open} /></div>
        </aside>
        <main id="content" tabIndex={-1} className="min-w-0 grow px-5 py-8 outline-none sm:px-10 lg:py-12">
          <div className="max-w-5xl"><Outlet /></div>
        </main>
      </div>
    </Tooltip.Provider>
  );
}
