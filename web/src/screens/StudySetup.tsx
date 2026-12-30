import { Alert, Anchor, Button, Group, Modal, Select, Stack, TextInput, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MemberFields, type Membership, type Option } from "../components/MemberFields";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api, type Session } from "../lib/api";
import { timeWords } from "../lib/words";

type Member = {
  user: string;
  name: string;
  role: string;
  role_words: string;
  site: string | null;
  site_name: string | null;
  chair: boolean;
};
type Details = { name: string; protocol_number: string; sponsor: string; status: string };
type Setup = {
  study: Details & { id: string; status_words: string; created_at: string; settings_from: string | null };
  statuses: Option[];
  members: Member[];
  people: Option[];
  roles: Option[];
  sites: Option[];
  may_manage_study: boolean; // the study manager level: details and status (P-75)
  settings: {
    copied_from: string | null;
    folder: string;
    sites: string[];
    ai_mode: string;
    forms: Record<string, string>;
  };
  log: { at: string; who: string; what: string }[];
};
/** One study's members and set-up, for its Database Programmer (P-67, P-75): its details
 * (changed by a study manager), who is a member in which role and site (only the Database
 * Programmer gives and changes roles), its settings, and the audit trail of every change. */
export function StudySetup({ session }: { session: Session }) {
  const { studyId = "" } = useParams();
  const qc = useQueryClient();
  const setup = useQuery({ queryKey: ["study-setup", studyId], queryFn: () => api<Setup>(`/studies/${studyId}/setup`) });
  const [details, setDetails] = useState<Details | null>(null);
  const [adding, setAdding] = useState<Membership>({ user: "", role: "data_manager", site: null, chair: false });
  const [removing, setRemoving] = useState<Member | null>(null);
  const [changing, setChanging] = useState<(Membership & { name: string }) | null>(null);
  const [error, setError] = useState<{ where: string; text: string } | null>(null);
  const [saved, setSaved] = useState("");

  useEffect(() => {
    if (setup.data) {
      const { name, protocol_number, sponsor, status } = setup.data.study;
      setDetails({ name, protocol_number, sponsor, status });
    }
  }, [setup.data]);

  async function change(where: string, path: string, method: string, body?: unknown, done = "") {
    setError(null);
    setSaved("");
    try {
      const fresh = await api<Setup>(path, { method, body });
      qc.setQueryData(["study-setup", studyId], fresh);
      qc.invalidateQueries({ queryKey: ["session"] });
      qc.invalidateQueries({ queryKey: ["studies"] });
      setSaved(done);
      return true;
    } catch (e) {
      setError({ where, text: e instanceof Error ? e.message : String(e) });
      return false;
    }
  }

  if (setup.isLoading) return <Loading what="the study's set-up" />;
  if (setup.isError) return <ErrorNote error={setup.error} retry={() => setup.refetch()} />;
  const d = setup.data!;
  const problem = (where: string) =>
    error?.where === where && (
      <Alert color="red" variant="light">
        {error.text}
      </Alert>
    );
  const unchanged =
    !details ||
    (details.name === d.study.name &&
      details.protocol_number === d.study.protocol_number &&
      details.sponsor === d.study.sponsor &&
      details.status === d.study.status);

  return (
    <>
      <Anchor component={Link} to="/studies" size="sm">
        Your studies
      </Anchor>
      <Title order={1} className="page-title">
        {d.study.name}
      </Title>
      <p className="lede">
        Study {d.study.id}: its details, who works on it in which role, and its settings. Every change is recorded
        below with who made it and when.
      </p>

      <section className="section">
        <h2>Details</h2>
        {details && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void change("details", `/studies/${studyId}`, "PATCH", details, "Details saved.");
            }}
          >
            <div className="study-details">
              <TextInput label="Name" value={details.name} readOnly={!d.may_manage_study} onChange={(e) => setDetails({ ...details, name: e.currentTarget.value })} />
              <TextInput
                label="Protocol number"
                value={details.protocol_number}
                readOnly={!d.may_manage_study}
                onChange={(e) => setDetails({ ...details, protocol_number: e.currentTarget.value })}
              />
              <TextInput label="Sponsor" value={details.sponsor} readOnly={!d.may_manage_study} onChange={(e) => setDetails({ ...details, sponsor: e.currentTarget.value })} />
              <Select
                label="Status"
                data={d.statuses}
                value={details.status}
                readOnly={!d.may_manage_study}
                allowDeselect={false}
                onChange={(v) => v && setDetails({ ...details, status: v })}
              />
            </div>
            <Group mt="md">
              {d.may_manage_study ? (
                <Button type="submit" disabled={unchanged}>
                  Save details
                </Button>
              ) : (
                <Quiet>A study manager changes the details; the Admin gives that access level.</Quiet>
              )}
              {saved === "Details saved." && <span className="status good">{saved}</span>}
            </Group>
            {problem("details")}
          </form>
        )}
      </section>

      <section className="section">
        <h2>Members</h2>
        <Quiet>A person sees this study only as a member, and only what their role here allows. You give each member their role and site.</Quiet>
        {saved === "Role changed." && <span className="status good">{saved}</span>}
        <div style={{ overflowX: "auto" }}>
          <table className="table">
            <thead>
              <tr>
                <th>Person</th>
                <th>Role in this study</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {d.members.map((m) => (
                <tr key={m.user}>
                  <td>
                    <strong>{m.name}</strong>
                    <div className="quiet">{m.user}</div>
                  </td>
                  <td>
                    {m.role_words}
                    {m.site_name && <div className="quiet">{m.site_name}</div>}
                    {m.chair && <div className="quiet">Chairs the committee</div>}
                  </td>
                  <td>
                    <Group gap="xs" justify="flex-end" wrap="nowrap">
                      <Button
                        size="xs"
                        variant="default"
                        onClick={() => {
                          setError(null);
                          setChanging({ user: m.user, name: m.name, role: m.role, site: m.site, chair: m.chair });
                        }}
                      >
                        Change role
                      </Button>
                      <Button size="xs" variant="subtle" color="red" onClick={() => setRemoving(m)}>
                        Remove
                      </Button>
                    </Group>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h3 className="subhead">Add a person</h3>
        {d.people.length === 0 ? (
          <Empty>Everyone in the directory is already a member.</Empty>
        ) : (
          <form
            className="study-details"
            onSubmit={async (e) => {
              e.preventDefault();
              if (await change("add", `/studies/${studyId}/members`, "POST", adding)) {
                setAdding({ user: "", role: adding.role, site: null, chair: false });
              }
            }}
          >
            <Select
              label="Person"
              data={d.people}
              value={adding.user || null}
              searchable
              onChange={(v) => setAdding({ ...adding, user: v ?? "" })}
            />
            <MemberFields m={adding} set={setAdding} roles={d.roles} sites={d.sites} />
            <div>
              <Button type="submit" disabled={!adding.user || (adding.role === "site" && !adding.site)}>
                Add to the study
              </Button>
            </div>
          </form>
        )}
        {problem("add")}
      </section>

      <section className="section">
        <h2>Settings</h2>
        <Quiet>
          How the study runs (its forms, flow steps, qualification rules, assignment, AI and EDC) is set under{" "}
          {d.study.id === session.study ? (
            <Anchor component={Link} to="/setup">
              Study configuration
            </Anchor>
          ) : (
            "Study configuration, once you open the study"
          )}
          , in versions, each with who changed what and why.
          {d.settings.copied_from ? ` Its starting settings were copied from ${d.settings.copied_from}.` : ""}
        </Quiet>
      </section>

      <section className="section">
        <h2>Audit trail</h2>
        <table className="table">
          <thead>
            <tr>
              <th>When</th>
              <th>Who</th>
              <th>What</th>
            </tr>
          </thead>
          <tbody>
            {d.log.map((e, i) => (
              <tr key={i}>
                <td style={{ whiteSpace: "nowrap" }}>{timeWords(e.at)}</td>
                <td>{e.who}</td>
                <td>{e.what}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <Modal opened={changing !== null} onClose={() => setChanging(null)} title={changing ? `Change ${changing.name}'s role` : ""}>
        {changing && (
          <Stack>
            <MemberFields m={changing} set={(m) => setChanging({ ...changing, ...m })} roles={d.roles} sites={d.sites} />
            {problem("role")}
            <Group justify="flex-end">
              <Button variant="subtle" color="gray.8" onClick={() => setChanging(null)}>
                Cancel
              </Button>
              <Button
                disabled={changing.role === "site" && !changing.site}
                onClick={async () => {
                  const body = { role: changing.role, site: changing.site, chair: changing.chair };
                  if (await change("role", `/studies/${studyId}/members/${changing.user}`, "PATCH", body, "Role changed.")) setChanging(null);
                }}
              >
                Change role
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>

      <Modal opened={removing !== null} onClose={() => setRemoving(null)} title="Remove from the study">
        {removing && (
          <Stack>
            <p>
              {removing.name} will no longer see study {d.study.id} or anything in it. What they did stays in the record.
            </p>
            {problem("remove")}
            <Group justify="flex-end">
              <Button variant="subtle" color="gray.8" onClick={() => setRemoving(null)}>
                Cancel
              </Button>
              <Button
                color="red"
                onClick={async () => {
                  if (await change("remove", `/studies/${studyId}/members/${removing.user}`, "DELETE")) setRemoving(null);
                }}
              >
                Remove {removing.name}
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </>
  );
}
