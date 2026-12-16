import { Alert, Anchor, Button, Checkbox, Group, Modal, Select, Stack, TextInput, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api, type Session } from "../lib/api";
import { timeWords } from "../lib/words";

type Option = { value: string; label: string };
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
  settings: {
    copied_from: string | null;
    folder: string;
    sites: string[];
    ai_mode: string;
    forms: Record<string, string>;
  };
  log: { at: string; who: string; what: string }[];
};
type Membership = { user: string; role: string; site: string | null; chair: boolean };

/** The role, and for a site user the site, for an adjudicator whether they chair. */
function MemberFields({ m, set, setup }: { m: Membership; set: (m: Membership) => void; setup: Setup }) {
  return (
    <>
      <Select
        label="Role in this study"
        data={setup.roles}
        value={m.role}
        allowDeselect={false}
        onChange={(v) => v && set({ ...m, role: v, site: v === "site" ? m.site : null, chair: v === "adjudicator" && m.chair })}
      />
      {m.role === "site" && (
        <Select
          label="Site"
          data={setup.sites}
          value={m.site}
          allowDeselect={false}
          onChange={(v) => set({ ...m, site: v })}
        />
      )}
      {m.role === "adjudicator" && (
        <Checkbox
          label="Chairs the adjudication committee"
          checked={m.chair}
          onChange={(e) => set({ ...m, chair: e.currentTarget.checked })}
        />
      )}
    </>
  );
}

/** One study's set-up, for its Study Administrator or Database Programmer (P-67): its
 * details, who is a member in which role, its settings, and the audit trail of every change. */
export function StudySetup(_props: { session: Session }) {
  const { studyId = "" } = useParams();
  const qc = useQueryClient();
  const setup = useQuery({ queryKey: ["study-setup", studyId], queryFn: () => api<Setup>(`/studies/${studyId}/setup`) });
  const [details, setDetails] = useState<Details | null>(null);
  const [adding, setAdding] = useState<Membership>({ user: "", role: "data_manager", site: null, chair: false });
  const [editing, setEditing] = useState<Membership | null>(null);
  const [removing, setRemoving] = useState<Member | null>(null);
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
              <TextInput label="Name" value={details.name} onChange={(e) => setDetails({ ...details, name: e.currentTarget.value })} />
              <TextInput
                label="Protocol number"
                value={details.protocol_number}
                onChange={(e) => setDetails({ ...details, protocol_number: e.currentTarget.value })}
              />
              <TextInput label="Sponsor" value={details.sponsor} onChange={(e) => setDetails({ ...details, sponsor: e.currentTarget.value })} />
              <Select
                label="Status"
                data={d.statuses}
                value={details.status}
                allowDeselect={false}
                onChange={(v) => v && setDetails({ ...details, status: v })}
              />
            </div>
            <Group mt="md">
              <Button type="submit" disabled={unchanged}>
                Save details
              </Button>
              {saved === "Details saved." && <span className="status good">{saved}</span>}
            </Group>
            {problem("details")}
          </form>
        )}
      </section>

      <section className="section">
        <h2>Members</h2>
        <Quiet>A person sees this study only as a member, and only what their role here allows.</Quiet>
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
                      <Button size="xs" variant="default" onClick={() => setEditing({ user: m.user, role: m.role, site: m.site, chair: m.chair })}>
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
            <MemberFields m={adding} set={setAdding} setup={d} />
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
          The study's settings are its configuration files in {d.settings.folder}
          {d.settings.copied_from ? `, copied from ${d.settings.copied_from} when the study was created` : ""}. A
          change to them is a configuration change, which needs a second approver, so it is made there and not on this
          screen.
        </Quiet>
        <dl className="answers">
          <div>
            <dt>Sites</dt>
            <dd>{d.settings.sites.join("; ") || "None"}</dd>
          </div>
          <div>
            <dt>AI</dt>
            <dd>{d.settings.ai_mode === "off" ? "Off" : `On (${d.settings.ai_mode})`}</dd>
          </div>
          {Object.entries(d.settings.forms).map(([kind, words]) => (
            <div key={kind}>
              <dt>{kind}</dt>
              <dd>{words}</dd>
            </div>
          ))}
        </dl>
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

      <Modal opened={editing !== null} onClose={() => setEditing(null)} title="Change role">
        {editing && (
          <Stack>
            <MemberFields m={editing} set={setEditing} setup={d} />
            {problem("edit")}
            <Group justify="flex-end">
              <Button variant="subtle" color="gray.8" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button
                disabled={editing.role === "site" && !editing.site}
                onClick={async () => {
                  if (await change("edit", `/studies/${studyId}/members/${editing.user}`, "PATCH", editing)) setEditing(null);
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
