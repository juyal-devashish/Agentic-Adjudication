import { Alert, Button, Group, Modal, Stack, TextInput, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { MemberFields, type Membership, type Option } from "../components/MemberFields";
import { ErrorNote, Loading, Quiet } from "../components/states";
import { api } from "../lib/api";
import { timeWords } from "../lib/words";

type Role = {
  study: string;
  study_name: string;
  role: string;
  role_words: string;
  site: string | null;
  site_name: string | null;
  chair: boolean;
};
type Person = { id: string; name: string; email: string; institution: string | null; studies: Role[] };
type Directory = {
  people: Person[];
  roles: Option[];
  studies: { id: string; name: string; sites: Option[] }[];
  log: { at: string; who: string; what: string; study: string | null }[];
};
type ProfileEdit = { id: string; name: string; email: string };
type RoleEdit = Membership & { study: string; name: string };

/** People, for the Admin (P-74): everyone who can sign in, their name and e-mail, and their
 * role in each study. The Database Programmer gives a person access to a study; the Admin
 * sets their role there. Every change is in the hash-chained study register. */
export function People() {
  const qc = useQueryClient();
  const dir = useQuery({ queryKey: ["people-directory"], queryFn: () => api<Directory>("/people") });
  const [profile, setProfile] = useState<ProfileEdit | null>(null);
  const [role, setRole] = useState<RoleEdit | null>(null);
  const [error, setError] = useState<{ where: string; text: string } | null>(null);
  const [saved, setSaved] = useState("");

  async function change(where: string, path: string, body: unknown, done: string) {
    setError(null);
    setSaved("");
    try {
      qc.setQueryData(["people-directory"], await api<Directory>(path, { method: "PATCH", body }));
      qc.invalidateQueries({ queryKey: ["session"] });
      setSaved(done);
      return true;
    } catch (e) {
      setError({ where, text: e instanceof Error ? e.message : String(e) });
      return false;
    }
  }

  if (dir.isLoading) return <Loading what="the people" />;
  if (dir.isError) return <ErrorNote error={dir.error} retry={() => dir.refetch()} />;
  const d = dir.data!;
  const problem = (where: string) =>
    error?.where === where && (
      <Alert color="red" variant="light">
        {error.text}
      </Alert>
    );
  const sitesOf = (study: string) => d.studies.find((s) => s.id === study)?.sites ?? [];

  return (
    <>
      <Title order={1} className="page-title">
        People
      </Title>
      <p className="lede">
        Everyone who can sign in to the tool, and their role in each study. A study's Database Programmer gives a person
        access to the study; you set or change their role there.
      </p>
      {saved && <span className="status good">{saved}</span>}

      <section className="section">
        <div style={{ overflowX: "auto" }}>
          <table className="table">
            <thead>
              <tr>
                <th>Person</th>
                <th>E-mail</th>
                <th>Role in each study</th>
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
                  <td>
                    {p.studies.length === 0 ? (
                      <span className="quiet">In no study yet</span>
                    ) : (
                      <Stack gap={4}>
                        {p.studies.map((r) => (
                          <Group key={r.study} gap="xs" wrap="nowrap">
                            <span>
                              {r.study}: {r.role_words}
                              {r.site_name ? `, ${r.site_name}` : ""}
                              {r.chair ? ", chairs the committee" : ""}
                            </span>
                            <Button
                              size="compact-xs"
                              variant="subtle"
                              onClick={() => {
                                setError(null);
                                setRole({ study: r.study, name: p.name, user: p.id, role: r.role, site: r.site, chair: r.chair });
                              }}
                            >
                              Change role
                            </Button>
                          </Group>
                        ))}
                      </Stack>
                    )}
                  </td>
                  <td>
                    <Button
                      size="xs"
                      variant="default"
                      onClick={() => {
                        setError(null);
                        setProfile({ id: p.id, name: p.name, email: p.email });
                      }}
                    >
                      Edit profile
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="section">
        <h2>Changes</h2>
        {d.log.length === 0 ? (
          <Quiet>No profile or role has been changed yet.</Quiet>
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
                  <td>{e.study ? `${e.study}: ${e.what}` : e.what}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <Modal opened={profile !== null} onClose={() => setProfile(null)} title="Edit profile">
        {profile && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (await change("profile", `/people/${profile.id}`, { name: profile.name, email: profile.email }, "Profile saved.")) setProfile(null);
            }}
          >
            <Stack>
              <TextInput label="Name" value={profile.name} maxLength={80} onChange={(e) => setProfile({ ...profile, name: e.currentTarget.value })} />
              <TextInput label="E-mail" value={profile.email} maxLength={120} onChange={(e) => setProfile({ ...profile, email: e.currentTarget.value })} />
              <Quiet>Notices go to this address. The password stays as it is.</Quiet>
              {problem("profile")}
              <Group justify="flex-end">
                <Button variant="subtle" color="gray.8" onClick={() => setProfile(null)}>
                  Cancel
                </Button>
                <Button type="submit">Save profile</Button>
              </Group>
            </Stack>
          </form>
        )}
      </Modal>

      <Modal opened={role !== null} onClose={() => setRole(null)} title={role ? `Change ${role.name}'s role in ${role.study}` : ""}>
        {role && (
          <Stack>
            <MemberFields m={role} set={(m) => setRole({ ...role, ...m })} roles={d.roles} sites={sitesOf(role.study)} />
            {problem("role")}
            <Group justify="flex-end">
              <Button variant="subtle" color="gray.8" onClick={() => setRole(null)}>
                Cancel
              </Button>
              <Button
                disabled={role.role === "site" && !role.site}
                onClick={async () => {
                  const body = { role: role.role, site: role.site, chair: role.chair };
                  if (await change("role", `/people/${role.user}/studies/${role.study}`, body, "Role changed.")) setRole(null);
                }}
              >
                Change role
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </>
  );
}
