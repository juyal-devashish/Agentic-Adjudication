import { AppShell, Burger, Button, Group } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { api, type Session, type Task } from "../lib/api";
import { personNote } from "../lib/people";

/** Pages in the folder, per role, after My tasks and Cases. */
const ROLE_LINKS: Record<string, { to: string; label: string }[]> = {
  data_manager: [{ to: "/import", label: "AE import" }],
};

export function Shell({ session, children }: { session: Session; children: ReactNode }) {
  const [opened, { toggle, close }] = useDisclosure();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const tasks = useQuery({
    queryKey: ["tasks"],
    queryFn: () => api<{ tasks: Task[] }>("/tasks"),
    refetchInterval: 10_000,
  });
  const { person } = session;
  const count = tasks.data?.tasks.length ?? 0;

  async function signOut() {
    await api("/session", { method: "DELETE" });
    qc.clear();
    navigate("/signin");
  }

  // The study set-up roles build the study forms and see no case (P-62, P-65, P-66).
  const links =
    person.permissions.includes("build_forms")
      ? [{ to: "/forms", label: "Study forms" }]
      : [
          { to: "/tasks", label: "My tasks", count },
          { to: "/cases", label: person.role === "adjudicator" ? "My cases" : "Cases" },
          ...(ROLE_LINKS[person.role] ?? []),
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
              <dd>{session.study}</dd>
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
        <main className="sheet">{children}</main>
      </AppShell.Main>
    </AppShell>
  );
}
