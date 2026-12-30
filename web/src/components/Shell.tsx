import { AppShell, Burger, Button, Group } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { api, type Session, type Task } from "../lib/api";
import { personNote } from "../lib/people";
import { seesCases } from "../lib/studies";

/** Pages in the folder, per role, after My tasks and Cases (the Data Manager's Dashboard
 * comes first, P-75). */
const ROLE_LINKS: Record<string, { to: string; label: string }[]> = {
  data_manager: [{ to: "/import", label: "AE import" }],
};
const REPORTS = { to: "/reports", label: "Reports" }; // every role, the Admin too (P-75)

export function Shell({ session, children }: { session: Session; children: ReactNode }) {
  const [opened, { toggle, close }] = useDisclosure();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const tasks = useQuery({
    queryKey: ["tasks"],
    queryFn: () => api<{ tasks: Task[] }>("/tasks"),
    refetchInterval: 10_000,
    enabled: seesCases(session),
  });
  const { person } = session;
  const count = tasks.data?.tasks.length ?? 0;

  async function signOut() {
    await api("/session", { method: "DELETE" });
    qc.clear();
    navigate("/signin");
  }

  // The set-up roles see no case (P-62). The Admin is in no study: the admin area and the
  // reports (P-75). The Database Programmer sets the study up, builds its forms and gives
  // its members their roles; only they have Study configuration. Everyone in more than one
  // study, or who may create one, has Studies.
  const studies =
    session.studies.length > 1 || session.may_create_study ? [{ to: "/studies", label: "Studies" }] : [];
  const links = !session.study
    ? session.admin
      ? [{ to: "/people", label: "Admin" }, REPORTS]
      : [{ to: "/studies", label: "Studies" }]
    : person.permissions.includes("manage_study")
      ? [
          { to: "/setup", label: "Study configuration" },
          { to: "/forms", label: "Study forms" },
          { to: `/studies/${session.study}`, label: "Study members" },
          REPORTS,
          ...studies,
        ]
      : [
          ...(person.role === "data_manager" ? [{ to: "/dashboard", label: "Dashboard" }] : []),
          { to: "/tasks", label: "My tasks", count },
          { to: "/cases", label: person.role === "adjudicator" ? "My cases" : "Cases" },
          ...(ROLE_LINKS[person.role] ?? []),
          REPORTS,
          ...studies,
        ];

  return (
    <AppShell
      header={{ height: 80 }}
      navbar={{ width: 208, breakpoint: "sm", collapsed: { mobile: !opened } }}
      padding={0}
    >
      <AppShell.Header withBorder={false}>
        <div className="band">Synthetic data only. Demo sign-in: not for real patients.</div>
        <div className="topbar">
          <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" color="white" aria-label="Menu" />
          <dl>
            <div>
              <dt>Study</dt>
              <dd>{session.study ? `${session.study_name} (${session.study})` : "None yet"}</dd>
            </div>
            {person.site_name && (
              <div>
                <dt>Site</dt>
                <dd>{person.site_name}</dd>
              </div>
            )}
          </dl>
          <Group ml="auto" gap="md">
            <span>
              <strong>{person.name}</strong>
              <span className="quiet topbar-role">
                {" "}
                {personNote({ ...person, site_name: null })}
              </span>
            </span>
            <Button variant="outline" color="white" size="xs" onClick={signOut}>
              Sign out
            </Button>
          </Group>
        </div>
      </AppShell.Header>
      <AppShell.Navbar className="folder">
        <div className="folder-title">
          Event adjudication
          <span className="folder-org">{session.organisation}</span>
        </div>
        <nav aria-label="Main">
          {links.map((l) => (
            <NavLink
              key={l.to}
              to={l.to}
              end={l.to === "/studies"}
              onClick={close}
              className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
            >
              <span>{l.label}</span>
              {"count" in l && l.count ? <span className="nav-count">{l.count}</span> : null}
            </NavLink>
          ))}
        </nav>
      </AppShell.Navbar>
      <AppShell.Main>
        <main className="sheet">
          {person.access === "viewer" && !person.tool_admin && (
            <p className="status wait">Read-only access (Viewer): you can open and download, not change.</p>
          )}
          {children}
        </main>
      </AppShell.Main>
    </AppShell>
  );
}
