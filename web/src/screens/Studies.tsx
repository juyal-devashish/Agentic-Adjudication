import { Alert, Button, Group, Modal, Select, Stack, TextInput, Title } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Empty, ErrorNote, Loading, StatusWord } from "../components/states";
import { api, type Session } from "../lib/api";
import type { Ink } from "../lib/api";
import { useOpenStudy } from "../lib/studies";
import { plural } from "../lib/words";

type StudyRow = {
  id: string;
  name: string;
  protocol_number: string;
  sponsor: string;
  status: string;
  status_words: string;
  role_words: string;
  site_name: string | null;
  current: boolean;
  manage: boolean;
  cases: number;
  tasks: number;
  counts: { state: string; n: number; ink: Ink }[];
};

const NEW = { id: "", name: "", protocol_number: "", sponsor: "", settings_from: "" };

/** The studies the person belongs to, each with their role there and its cases by status
 * as they see them: the start of a dashboard per study (P-67). */
export function Studies({ session }: { session: Session }) {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const openStudy = useOpenStudy();
  const list = useQuery({
    queryKey: ["studies"],
    queryFn: () => api<{ studies: StudyRow[]; may_create_study: boolean }>("/studies"),
  });
  const [form, setForm] = useState<typeof NEW | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function create() {
    if (!form) return;
    setBusy(true);
    setError("");
    try {
      const r = await api<{ id: string; session: Session }>("/studies", { body: form });
      qc.clear();
      qc.setQueryData(["session"], r.session);
      navigate(`/studies/${r.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  if (list.isLoading) return <Loading what="your studies" />;
  if (list.isError) return <ErrorNote error={list.error} retry={() => list.refetch()} />;
  const d = list.data!;
  const managed = d.studies.filter((s) => s.manage);

  return (
    <>
      <Title order={1} className="page-title">
        Your studies
      </Title>
      <p className="lede">
        Choose the study to work in. You see only the studies you are a member of, each in the role it gives
        you{session.studies.length > 1 ? "; switch at any time from here" : ""}.
      </p>
      {d.may_create_study && (
        <div className="next">
          <span>A new study starts with a copy of another study's settings. You become its Study Administrator.</span>
          <Button
            variant="outline"
            onClick={() => {
              setForm({ ...NEW, settings_from: managed.find((s) => s.current)?.id ?? managed[0]?.id ?? "" });
              setError("");
            }}
          >
            New study
          </Button>
        </div>
      )}

      {d.studies.length === 0 ? (
        <Empty>You are not a member of any study yet. A study's Study Administrator can add you.</Empty>
      ) : (
        <div className="studies">
          {d.studies.map((s) => (
            <article key={s.id} className={`study-sheet${s.current ? " current" : ""}`} aria-label={s.name}>
              <header className="cover-head">
                <h2 className="case-id">{s.name}</h2>
                <span className="cover-mark">{s.id}</span>
                <span className="cover-mark">{s.status_words}</span>
              </header>
              <dl className="facts">
                <div>
                  <dt>Protocol</dt>
                  <dd>{s.protocol_number}</dd>
                </div>
                <div>
                  <dt>Sponsor</dt>
                  <dd>{s.sponsor}</dd>
                </div>
                <div>
                  <dt>Your role</dt>
                  <dd>{[s.role_words, s.site_name].filter(Boolean).join(", ")}</dd>
                </div>
                <div>
                  <dt>Waiting for you</dt>
                  <dd>{plural(s.tasks, "task")}</dd>
                </div>
              </dl>
              <div className="study-counts">
                <h3>{s.cases === 0 ? "No cases yet" : plural(s.cases, "case")}</h3>
                {s.counts.length > 0 && (
                  <ul>
                    {s.counts.map((c) => (
                      <li key={c.state}>
                        <strong>{c.n}</strong> <StatusWord word={c.state} ink={c.ink} />
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <Group gap="sm">
                {s.current ? (
                  <Button variant="light" onClick={() => openStudy(s.id)}>
                    Back to work in this study
                  </Button>
                ) : (
                  <Button onClick={() => openStudy(s.id)}>Work in this study</Button>
                )}
                {s.manage && (
                  <Button variant="default" onClick={() => openStudy(s.id, `/studies/${s.id}`)}>
                    Set up
                  </Button>
                )}
              </Group>
            </article>
          ))}
        </div>
      )}

      <Modal opened={form !== null} onClose={() => setForm(null)} title="New study">
        {form && (
          <Stack>
            <TextInput
              label="Study code"
              description="Capital letters and digits, for example CARD02. It starts every case ID and cannot change."
              value={form.id}
              onChange={(e) => setForm({ ...form, id: e.currentTarget.value.toUpperCase() })}
              data-autofocus
            />
            <TextInput
              label="Name"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.currentTarget.value })}
            />
            <TextInput
              label="Protocol number"
              value={form.protocol_number}
              onChange={(e) => setForm({ ...form, protocol_number: e.currentTarget.value })}
            />
            <TextInput
              label="Sponsor"
              value={form.sponsor}
              onChange={(e) => setForm({ ...form, sponsor: e.currentTarget.value })}
            />
            <Select
              label="Copy the settings of"
              description="Eligibility rules, de-identification policy, document checklist, sites and AI switches"
              data={managed.map((s) => ({ value: s.id, label: `${s.name} (${s.id})` }))}
              value={form.settings_from}
              allowDeselect={false}
              onChange={(v) => v && setForm({ ...form, settings_from: v })}
            />
            {error && (
              <Alert color="red" variant="light">
                {error}
              </Alert>
            )}
            <Group justify="flex-end">
              <Button variant="subtle" color="gray.8" onClick={() => setForm(null)}>
                Cancel
              </Button>
              <Button
                onClick={create}
                loading={busy}
                disabled={!form.id || !form.name.trim() || !form.protocol_number.trim() || !form.sponsor.trim()}
              >
                Create the study
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </>
  );
}
