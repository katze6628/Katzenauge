import { Link, Route, Routes } from "react-router";
import { Shell } from "./components/Shell";
import { buttonClass, Page } from "./components/ui";
import { destinations } from "./navigation";
import { Dashboard } from "./pages/Dashboard";
import { InvestigationPage } from "./pages/InvestigationPage";
import { Investigations, TypePage } from "./pages/Investigations";
import { Reports } from "./pages/Reports";
import { NewInvestigation } from "./pages/NewInvestigation";
import { Planned } from "./pages/Planned";
import { SettingsPage } from "./pages/Settings";

export function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="new" element={<NewInvestigation />} />
        <Route path="investigations" element={<Investigations />} />
        <Route path="investigations/:id" element={<InvestigationPage />} />
        <Route path="reports" element={<Reports />} />
        <Route path="domains" element={<TypePage key="domain" type="domain" />} />
        <Route path="images" element={<TypePage key="image" type="image" />} />
        <Route path="documents" element={<TypePage key="document" type="document" />} />
        <Route path="web" element={<TypePage key="search" type="search" />} />
        <Route path="usernames" element={<TypePage key="username" type="username" />} />
        <Route path="network" element={<TypePage key="ip" type="ip" />} />
        <Route path="settings/:section?" element={<SettingsPage />} />
        {destinations.filter((entry) => entry.planned).map((entry) => (
          <Route key={entry.path} path={entry.path} element={<Planned key={entry.path} destination={entry} />} />
        ))}
        <Route path="*" element={
          <Page title="This page does not exist" intro="The address may be mistyped.">
            <Link to="/" className={buttonClass("quiet")}>Back to the dashboard</Link>
          </Page>
        } />
      </Route>
    </Routes>
  );
}
