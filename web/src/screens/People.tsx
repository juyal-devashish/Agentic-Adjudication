import { Alert, Button, Group, Modal, Select, Stack, TextInput, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { Option } from "../components/MemberFields";
import { ErrorNote, Loading, Quiet } from "../components/states";
import { api } from "../lib/api";
import { timeWords } from "../lib/words";

type Person = {
  id: string;
  name: string;
  email: string;
  institution: string | null;
  access: string;
  access_words: string;
  tool_admin: boolean;
  studies: { study: string; role_words: string }[];
};
type StudyRow = {
  id: string;
  name: string;
  protocol_number: string;
  sponsor: string;
  status_words: string;
  members: { user: string; name: string; role_words: string; site: string | null; site_name: string | null }[];
};
type Directory = {
  people: Person[];
  access_levels: Option[];
  studies: StudyRow[];
  log: { at: string; who: string; what: string }[];
};
type Edit = { id: string; name: string; email: string; access: string; adding: boolean };

const BLANK: Edit = { id: "", name: "", email: "", access: "editor", adding: true };

/** The admin area, for the tool's Admin (P-75): everyone who can sign in with their access
 * level (study manager, study editor or viewer), adding a person, and every study with its
 * status and members. Roles in a study are its Database Programmer's to give, so they are
 * shown here, not changed. Every change is in the hash-chained study register. */
export function People() {
  const qc = useQueryClient();
  const dir = useQuery({ queryKey: ["people-directory"], queryFn: () => api<Directory>("/people") });
  const [edit, setEdit] = useState<Edit | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);
  const saving = useRef(false); // a double click sends one change, not two (D-19)

  async function save(e: Edit) {
    if (saving.current) return;
    saving.current = true;
    setBusy(true);
    setError("");
    setSaved("");
    try {
      const body = { name: e.name, email: e.email, access: e.access };
      const next = e.adding
        ? await api<Directory>("/people", { method: "POST", body: { id: e.id, ...body } })
        : await api<Directory>(`/people/${e.id}`, { method: "PATCH", body });
      qc.setQueryData(["people-directory"], next);
      qc.invalidateQueries({ queryKey: ["session"] });
      setSaved(e.adding ? `${e.name} added. They sign in with the demo password.` : "Saved.");
      setEdit(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  if (dir.isLoading) return <Loading what="the people" />;
  if (dir.isError) return <ErrorNote error={dir.error} retry={() => dir.refetch()} />;
  const d = dir.data!;

  return (
    <>
      <Title order={1} className="page-title">
        Admin
      </Title>
      <p className="lede">
        Everyone who can sign in to the tool and their access level, and every study with its members. A study's
        Database Programmer adds people to the study and gives them their role and site.
      </p>
      {saved && <span className="status good">{saved}</span>}

      <section className="section">
        <Group justify="space-between" align="baseline">
          <h2>People</h2>
          <Button
            size="xs"
            onClick={() => {
              setError("");
              setEdit({ ...BLANK });
            }}
          >
            Add a person
          </Button>
        </Group>
        <div style={{ overflowX: "auto" }}>
          <table className="table">
            <thead>
              <tr>
                <th>Person</th>
                <th>E-mail</th>
                <th>Access level</th>
                <th>Studies</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {d.people.map((p) => (
                <tr key={p.id}>
                  <td>
                    <strong>{p.name}</strong>
                    <div className="quiet">{p.institution ? `${p.id}, ${p.institution}` : p.id}</div>
                  </td>
                  <td>{p.email}</td>
                  <td>{p.tool_admin ? "Admin" : p.access_words}</td>
                  <td>
                    {p.studies.length === 0 ? (
                      <span className="quiet">{p.tool_admin ? "None: manages the tool" : "In no study yet"}</span>
                    ) : (
                      p.studies.map((r) => `${r.study}: ${r.role_words}`).join("; ")
                    )}
                  </td>
                  <td>
                    {!p.tool_admin && (
                      <Button
                        size="xs"
                        variant="default"
                        onClick={() => {
                          setError("");
                          setEdit({ id: p.id, name: p.name, email: p.email, access: p.access, adding: false });
                        }}
                      >
                        Edit
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="section">
        <h2>Studies</h2>
        {d.studies.length === 0 ? (
          <Quiet>No study yet. A Database Programmer with the study manager level creates one.</Quiet>
        ) : (
          d.studies.map((s) => (
            <div key={s.id} className="section">
              <h3>
                {s.name} ({s.id}): {s.status_words}
              </h3>
              <p className="quiet">
                Protocol {s.protocol_number}, {s.sponsor}
              </p>
              <table className="table">
                <thead>
                  <tr>
                    <th>Member</th>
                    <th>Role</th>
                    <th>Site</th>
                  </tr>
                </thead>
                <tbody>
                  {s.members.map((m) => (
                    <tr key={m.user}>
                      <td>{m.name}</td>
                      <td>{m.role_words}</td>
                      <td>{m.site ? `${m.site}: ${m.site_name}` : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))
        )}
      </section>

      <section className="section">
        <h2>Changes</h2>
        {d.log.length === 0 ? (
          <Quiet>No one has been added or changed yet.</Quiet>
        ) : (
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
        )}
      </section>

      <Modal opened={edit !== null} onClose={() => setEdit(null)} title={edit?.adding ? "Add a person" : "Edit person"}>
        {edit && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void save(edit);
            }}
          >
            <Stack>
              {edit.adding && (
                <TextInput
                  label="User ID"
                  description="Small letters, digits and dots, for example dm.kim"
                  value={edit.id}
                  maxLength={40}
                  onChange={(e) => setEdit({ ...edit, id: e.currentTarget.value })}
                />
              )}
              <TextInput label="Name" value={edit.name} maxLength={80} onChange={(e) => setEdit({ ...edit, name: e.currentTarget.value })} />
              <TextInput label="E-mail" value={edit.email} maxLength={120} onChange={(e) => setEdit({ ...edit, email: e.currentTarget.value })} />
              <Select
                label="Access level"
                data={d.access_levels}
                value={edit.access}
                allowDeselect={false}
                onChange={(v) => v && setEdit({ ...edit, access: v })}
              />
              <Quiet>
                A study manager creates studies and edits their details; a study editor works inside a study; a viewer only
                reads.
              </Quiet>
              {error && (
                <Alert color="red" variant="light">
                  {error}
                </Alert>
              )}
              <Group justify="flex-end">
                <Button variant="subtle" color="gray.8" onClick={() => setEdit(null)}>
                  Cancel
                </Button>
                <Button type="submit" loading={busy}>
                  {edit.adding ? "Add person" : "Save"}
                </Button>
              </Group>
            </Stack>
          </form>
        )}
      </Modal>
    </>
  );
}
