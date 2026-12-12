import { Alert, Button, Group, Modal, Stack, TextInput, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api, type Session } from "../lib/api";
import { dateWords, plural } from "../lib/words";

type Template = { id: string; title: string; description: string; sections: number; fields: number };
type StudyForm = {
  form_id: string;
  title: string;
  based_on: string | null;
  fields: number;
  versions: number;
  latest: number | null;
  unpublished_changes: boolean;
  in_use: number | null;
  changed_at: string;
};
type Home = {
  study: string;
  library: Template[];
  forms: StudyForm[];
  in_use: { form_id: string; version: number } | null;
};

/** A form ID from a title: "AE form for DEMO01" -> "ae_form_for_demo01". */
function idFrom(title: string): string {
  const id = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 40);
  return /^[a-z]/.test(id) ? id : `form_${id}`.slice(0, 40);
}

/** The Study Administrator's AE forms: the study's forms and the library to start from (P-62). */
export function Forms(_props: { session: Session }) {
  const navigate = useNavigate();
  const home = useQuery({ queryKey: ["forms"], queryFn: () => api<Home>("/forms") });
  const [start, setStart] = useState<{ template: Template | null } | null>(null);
  const [title, setTitle] = useState("");
  const [formId, setFormId] = useState("");
  const [idTouched, setIdTouched] = useState(false);
  const [error, setError] = useState("");

  function open(template: Template | null) {
    const t = template ? `${template.title} (${home.data?.study ?? "study"})` : "";
    setStart({ template });
    setTitle(t);
    setFormId(t ? idFrom(t) : "");
    setIdTouched(false);
    setError("");
  }

  async function create() {
    try {
      await api("/forms", { body: { form_id: formId, title, template: start?.template?.id ?? null } });
      navigate(`/forms/${formId}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  if (home.isLoading) return <Loading what="the AE forms" />;
  if (home.isError) return <ErrorNote error={home.error} retry={() => home.refetch()} />;
  const d = home.data!;
  const inUse = d.forms.find((f) => f.form_id === d.in_use?.form_id);

  return (
    <>
      <Title order={1} className="page-title">
        AE forms
      </Title>
      <p className="lede">
        The form that holds each case's adverse event data in study {d.study}. Fields mapped to the EDC are filled in
        when a case is opened; the Data Manager completes the rest.
      </p>
      <div className="next">
        <span>
          {inUse
            ? `${d.study} cases use ${inUse.title}, version ${d.in_use!.version}.`
            : `${d.study} has no published AE form yet. Start one from the library or from scratch, then publish it.`}
        </span>
        <Button variant="outline" onClick={() => open(null)}>
          Start from scratch
        </Button>
      </div>

      <section className="section">
        <h2>Forms in {d.study}</h2>
        {d.forms.length === 0 ? (
          <Empty>No forms yet. Pick a template from the library below, or start from scratch.</Empty>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Form</th>
                  <th>Fields</th>
                  <th>Published</th>
                  <th>Draft</th>
                  <th>Started from</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {d.forms.map((f) => (
                  <tr key={f.form_id} className="link-row" onClick={() => navigate(`/forms/${f.form_id}`)}>
                    <td>
                      <strong>{f.title}</strong>
                      <div className="quiet">{f.form_id}</div>
                    </td>
                    <td>{f.fields}</td>
                    <td>
                      {f.latest ? `Version ${f.latest}` : "Not yet"}
                      {f.in_use && <div className="status good">In use</div>}
                    </td>
                    <td>
                      {f.unpublished_changes ? (
                        <span className="status wait">Unpublished changes</span>
                      ) : (
                        "Same as published"
                      )}
                      <div className="quiet">Changed {dateWords(f.changed_at)}</div>
                    </td>
                    <td>{f.based_on ? `Library: ${f.based_on.replace("library:", "")}` : "Scratch"}</td>
                    <td>
                      <Button size="xs" onClick={() => navigate(`/forms/${f.form_id}`)}>
                        Open
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="section">
        <h2>Library</h2>
        <Quiet>Start a form from a template. The copy is yours to change; the template stays as it is.</Quiet>
        <div className="library">
          {d.library.map((t) => (
            <div key={t.id} className="library-item">
              <h3>{t.title}</h3>
              <p>{t.description}</p>
              <p className="quiet">
                {plural(t.sections, "section")}, {plural(t.fields, "field")}
              </p>
              <Button onClick={() => open(t)}>Use this template</Button>
            </div>
          ))}
        </div>
      </section>

      <Modal
        opened={start !== null}
        onClose={() => setStart(null)}
        title={start?.template ? `Start from ${start.template.title}` : "Start from scratch"}
      >
        <Stack>
          <TextInput
            label="Title"
            description="What the Data Manager sees at the top of the form"
            value={title}
            onChange={(e) => {
              setTitle(e.currentTarget.value);
              if (!idTouched) setFormId(idFrom(e.currentTarget.value));
            }}
            data-autofocus
          />
          <TextInput
            label="Form ID"
            description="Lower-case letters, digits and underscores; it cannot change later"
            value={formId}
            onChange={(e) => {
              setFormId(e.currentTarget.value);
              setIdTouched(true);
            }}
          />
          {error && (
            <Alert color="red" variant="light">
              {error}
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="subtle" color="gray.8" onClick={() => setStart(null)}>
              Cancel
            </Button>
            <Button onClick={create} disabled={!formId.trim() || !title.trim()}>
              Create the form
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
