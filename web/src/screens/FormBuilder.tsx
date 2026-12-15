import {
  ActionIcon,
  Alert,
  Anchor,
  Button,
  Checkbox,
  Grid,
  Group,
  Modal,
  NumberInput,
  Select,
  Stack,
  Switch,
  Tabs,
  Textarea,
  TextInput,
  Title,
} from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AeFieldInput,
  isWide,
  CHOICE_TYPES,
  VARIABLE,
  type AeField,
  type AeFieldType,
  type AeFormBody,
  type Value,
} from "../components/AeFields";
import { DataTable } from "../components/DataTable";
import { ErrorNote, Loading, Quiet } from "../components/states";
import { api, type Session } from "../lib/api";
import { plural, timeWords } from "../lib/words";

type Detail = {
  form_id: string;
  draft: AeFormBody;
  problems: string[];
  versions: { version: number; at: string; by: string; reason: string }[];
  in_use: number | null;
  unpublished_changes: boolean;
  history: { at: string; who: string; what: string; reason: string }[];
};
type Catalogue = {
  types: { value: AeFieldType; label: string }[];
  sources: { value: string; label: string; group: string }[];
};
type Pos = { s: number; f: number };

const BLANK_VALIDATION: AeField["validation"] = {
  max_length: null,
  min: null,
  max: null,
  integer: false,
  not_in_future: false,
};

function newField(taken: Set<string>): AeField {
  let n = 1;
  while (taken.has(`FIELD${n}`)) n += 1;
  return {
    id: `FIELD${n}`,
    label: "New field",
    type: "text",
    required: false,
    help: "",
    options: [],
    validation: { ...BLANK_VALIDATION },
    source: null,
    cdisc: null,
  };
}

function move<T>(list: T[], from: number, to: number): T[] {
  if (to < 0 || to >= list.length) return list;
  const out = [...list];
  const [item] = out.splice(from, 1);
  out.splice(to, 0, item);
  return out;
}

/** What is wrong with a variable name, checked as it is typed (the server checks again). */
function variableProblem(body: AeFormBody, at: Pos): string | null {
  const field = body.sections[at.s].fields[at.f];
  if (!VARIABLE.test(field.id))
    return "Start with a letter; use only letters, digits and underscores, at most 32 characters.";
  const clash = body.sections
    .flatMap((s, si) => s.fields.map((f, fi) => ({ f, si, fi })))
    .find((x) => x.f.id.toUpperCase() === field.id.toUpperCase() && !(x.si === at.s && x.fi === at.f));
  return clash ? `Already used by "${clash.f.label}". Variable names must be unique.` : null;
}

/** The Study Administrator's form builder: fields in sections, their attributes, a
 * preview, drafts and published versions (P-62, docs/form-builder.md). */
export function FormBuilder(_props: { session: Session }) {
  const { formId = "" } = useParams();
  const qc = useQueryClient();
  const detail = useQuery({ queryKey: ["form", formId], queryFn: () => api<Detail>(`/forms/${formId}`) });
  const catalogue = useQuery({ queryKey: ["form-catalogue"], queryFn: () => api<Catalogue>("/forms/catalogue") });
  const [body, setBody] = useState<AeFormBody | null>(null);
  const [dirty, setDirty] = useState(false);
  const [at, setAt] = useState<Pos | null>(null);
  const [tab, setTab] = useState<string | null>("build");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (detail.data && !dirty) {
      setBody(detail.data.draft);
      setAt((cur) => cur ?? (detail.data.draft.sections[0]?.fields.length ? { s: 0, f: 0 } : null));
    }
  }, [detail.data, dirty]);

  const sourceData = useMemo(() => {
    const groups: Record<string, { value: string; label: string }[]> = {};
    for (const s of catalogue.data?.sources ?? [])
      (groups[s.group] ??= []).push({ value: s.value, label: `${s.label} (${s.value})` });
    return Object.entries(groups).map(([group, items]) => ({ group, items }));
  }, [catalogue.data]);

  if (detail.isLoading || !body) return <Loading what="the form" />;
  if (detail.isError) return <ErrorNote error={detail.error} retry={() => detail.refetch()} />;
  const d = detail.data!;

  function change(next: AeFormBody) {
    setBody(next);
    setDirty(true);
    setMessage(null);
  }
  function setSections(sections: AeFormBody["sections"]) {
    change({ ...body!, sections });
  }
  function setField(patch: Partial<AeField>) {
    if (!at) return;
    setSections(
      body!.sections.map((s, si) =>
        si !== at.s ? s : { ...s, fields: s.fields.map((f, fi) => (fi === at.f ? { ...f, ...patch } : f)) },
      ),
    );
  }
  function taken(): Set<string> {
    return new Set(body!.sections.flatMap((s) => s.fields.map((f) => f.id.toUpperCase())));
  }
  function addField(si: number) {
    const sections = body!.sections.map((s, i) => (i === si ? { ...s, fields: [...s.fields, newField(taken())] } : s));
    setSections(sections);
    setAt({ s: si, f: sections[si].fields.length - 1 });
  }
  function addSection() {
    const sections = [...body!.sections, { title: `Section ${body!.sections.length + 1}`, fields: [newField(taken())] }];
    setSections(sections);
    setAt({ s: sections.length - 1, f: 0 });
  }
  function moveField(si: number, fi: number, by: number) {
    setSections(body!.sections.map((s, i) => (i === si ? { ...s, fields: move(s.fields, fi, fi + by) } : s)));
    if (at && at.s === si && at.f === fi) setAt({ s: si, f: Math.min(Math.max(fi + by, 0), body!.sections[si].fields.length - 1) });
  }
  function removeField(si: number, fi: number) {
    setSections(body!.sections.map((s, i) => (i === si ? { ...s, fields: s.fields.filter((_, j) => j !== fi) } : s)));
    setAt(null);
  }
  function moveToSection(target: number) {
    if (!at || target === at.s) return;
    const field = body!.sections[at.s].fields[at.f];
    const sections = body!.sections.map((s, i) =>
      i === at.s ? { ...s, fields: s.fields.filter((_, j) => j !== at.f) } : i === target ? { ...s, fields: [...s.fields, field] } : s,
    );
    setSections(sections);
    setAt({ s: target, f: sections[target].fields.length - 1 });
  }

  async function save(): Promise<boolean> {
    setBusy(true);
    try {
      await api(`/forms/${formId}/draft`, { method: "PUT", body: { form: body } });
      setDirty(false);
      await qc.invalidateQueries({ queryKey: ["form", formId] });
      setMessage({ ok: true, text: "Draft saved. Nothing changes for any case until you publish." });
      return true;
    } catch (e) {
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function publish() {
    if (dirty && !(await save())) return;
    setBusy(true);
    try {
      const r = await api<{ text: string }>(`/forms/${formId}/publish`, { body: { reason } });
      setPublishing(false);
      setReason("");
      setMessage({ ok: true, text: r.text });
      await qc.invalidateQueries({ queryKey: ["form", formId] });
      await qc.invalidateQueries({ queryKey: ["forms"] });
    } catch (e) {
      setPublishing(false);
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  const field = at ? body.sections[at.s]?.fields[at.f] : undefined;
  const varProblem = at && field ? variableProblem(body, at) : null;
  const fieldCount = body.sections.reduce((n, s) => n + s.fields.length, 0);
  const latest = d.versions[0]?.version ?? null;

  return (
    <>
      <Anchor component={Link} to="/forms" size="sm">
        AE forms
      </Anchor>
      <Title order={1} className="page-title">
        {body.title || "Untitled form"}
      </Title>
      <p className="lede">
        {body.form_id}, {plural(fieldCount, "field")}.{" "}
        {latest
          ? `Version ${latest} is published${d.in_use === latest ? " and in use" : ""}.`
          : "Not published yet."}{" "}
        {dirty ? "You have changes that are not saved." : d.unpublished_changes ? "The draft has changes that are not published." : ""}
      </p>

      <div className="next">
        <span>
          {dirty
            ? "Save the draft to keep your changes; publish to use them in the study's cases."
            : d.unpublished_changes
              ? "Publish the draft as a new version when it is ready."
              : "The draft is the published version. Change it to start the next version."}
        </span>
        <Group gap="sm">
          <Button variant="outline" onClick={save} disabled={!dirty} loading={busy && !publishing}>
            Save draft
          </Button>
          <Button onClick={() => setPublishing(true)} disabled={!dirty && !d.unpublished_changes}>
            Publish version {(latest ?? 0) + 1}
          </Button>
        </Group>
      </div>

      {message && (
        <Alert color={message.ok ? "green" : "red"} variant="light" mt="md" withCloseButton onClose={() => setMessage(null)}>
          {message.text}
        </Alert>
      )}
      {!dirty && d.problems.length > 0 && (
        <Alert color="yellow" variant="light" mt="md" title="To fix before publishing">
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {d.problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </Alert>
      )}

      <Tabs value={tab} onChange={setTab} mt="lg">
        <Tabs.List>
          <Tabs.Tab value="build">Build</Tabs.Tab>
          <Tabs.Tab value="preview">Preview</Tabs.Tab>
          <Tabs.Tab value="versions">Versions and history</Tabs.Tab>
        </Tabs.List>

        <Tabs.Panel value="build" pt="lg">
          <Grid gutter="xl">
            <Grid.Col span={{ base: 12, md: 5 }}>
              <Stack gap="sm" mb="lg">
                <TextInput label="Title" value={body.title} onChange={(e) => change({ ...body, title: e.currentTarget.value })} />
                <Textarea
                  label="Description"
                  autosize
                  minRows={2}
                  value={body.description}
                  onChange={(e) => change({ ...body, description: e.currentTarget.value })}
                />
              </Stack>
              {body.sections.map((s, si) => (
                <div key={si} className="builder-section">
                  <Group gap={4} wrap="nowrap" align="flex-end">
                    <TextInput
                      label={`Section ${si + 1}`}
                      value={s.title}
                      onChange={(e) =>
                        setSections(body.sections.map((x, i) => (i === si ? { ...x, title: e.currentTarget.value } : x)))
                      }
                      style={{ flex: 1 }}
                    />
                    <ActionIcon variant="subtle" color="gray.8" aria-label="Move section up" onClick={() => setSections(move(body.sections, si, si - 1))}>
                      ↑
                    </ActionIcon>
                    <ActionIcon variant="subtle" color="gray.8" aria-label="Move section down" onClick={() => setSections(move(body.sections, si, si + 1))}>
                      ↓
                    </ActionIcon>
                    <ActionIcon
                      variant="subtle"
                      color="red"
                      aria-label="Remove section"
                      disabled={s.fields.length > 0}
                      title={s.fields.length > 0 ? "Move or remove its fields first" : "Remove section"}
                      onClick={() => setSections(body.sections.filter((_, i) => i !== si))}
                    >
                      ✕
                    </ActionIcon>
                  </Group>
                  <ol className="builder-fields">
                    {s.fields.map((f, fi) => {
                      const selected = at?.s === si && at?.f === fi;
                      const bad = variableProblem(body, { s: si, f: fi });
                      return (
                        <li key={`${fi}-${f.id}`} className={selected ? "selected" : undefined}>
                          <button type="button" className="builder-field" onClick={() => setAt({ s: si, f: fi })}>
                            <span className="builder-label">
                              {f.label || "No label"}
                              {f.required && <span className="quiet"> *</span>}
                            </span>
                            <span className={bad ? "status bad" : "quiet"}>
                              {f.id || "no variable"}, {(catalogue.data?.types.find((t) => t.value === f.type)?.label ?? f.type).toLowerCase()}
                              {f.source ? ", filled from the EDC" : ""}
                            </span>
                          </button>
                          <Group gap={0} wrap="nowrap">
                            <ActionIcon variant="subtle" color="gray.8" aria-label={`Move ${f.label} up`} onClick={() => moveField(si, fi, -1)}>
                              ↑
                            </ActionIcon>
                            <ActionIcon variant="subtle" color="gray.8" aria-label={`Move ${f.label} down`} onClick={() => moveField(si, fi, 1)}>
                              ↓
                            </ActionIcon>
                            <ActionIcon variant="subtle" color="red" aria-label={`Remove ${f.label}`} onClick={() => removeField(si, fi)}>
                              ✕
                            </ActionIcon>
                          </Group>
                        </li>
                      );
                    })}
                  </ol>
                  <Button variant="subtle" size="xs" onClick={() => addField(si)}>
                    Add a field to {s.title || `section ${si + 1}`}
                  </Button>
                </div>
              ))}
              <Button variant="outline" mt="md" onClick={addSection}>
                Add a section
              </Button>
            </Grid.Col>

            <Grid.Col span={{ base: 12, md: 7 }}>
              {!field || !at ? (
                <Quiet>Choose a field on the left to set its attributes, or add one.</Quiet>
              ) : (
                <div className="field-editor">
                  <h2>Field</h2>
                  <Stack gap="md">
                    <TextInput label="Label" description="The question as the Data Manager reads it" value={field.label} onChange={(e) => setField({ label: e.currentTarget.value })} />
                    <TextInput
                      label="Variable name"
                      description="Its name in the stored values, exports and the database. Unique in the form."
                      value={field.id}
                      error={varProblem}
                      onChange={(e) => setField({ id: e.currentTarget.value.trim() })}
                      w={320}
                    />
                    <Group align="flex-end">
                      <Select
                        label="Type"
                        data={catalogue.data?.types ?? []}
                        value={field.type}
                        allowDeselect={false}
                        onChange={(v) =>
                          v &&
                          setField({
                            type: v as AeFieldType,
                            options: CHOICE_TYPES.includes(v as AeFieldType) ? field.options : [],
                            validation: { ...BLANK_VALIDATION },
                          })
                        }
                        w={220}
                      />
                      <Switch label="Required" checked={field.required} onChange={(e) => setField({ required: e.currentTarget.checked })} mb={8} />
                    </Group>
                    <Textarea label="Help text" description="Shown under the label" autosize minRows={1} value={field.help} onChange={(e) => setField({ help: e.currentTarget.value })} />

                    {CHOICE_TYPES.includes(field.type) && (
                      <div>
                        <h3 className="editor-sub">Choices (codelist)</h3>
                        <Quiet>The value is what is stored and what the EDC sends; the label is what people read.</Quiet>
                        <Stack gap={6}>
                          {field.options.map((o, oi) => (
                            <Group key={oi} gap="xs" wrap="nowrap">
                              <TextInput
                                aria-label={`Value of choice ${oi + 1}`}
                                placeholder="Value"
                                value={o.value}
                                onChange={(e) =>
                                  setField({ options: field.options.map((x, j) => (j === oi ? { ...x, value: e.currentTarget.value } : x)) })
                                }
                                w={200}
                              />
                              <TextInput
                                aria-label={`Label of choice ${oi + 1}`}
                                placeholder="Label"
                                value={o.label}
                                onChange={(e) =>
                                  setField({ options: field.options.map((x, j) => (j === oi ? { ...x, label: e.currentTarget.value } : x)) })
                                }
                                style={{ flex: 1 }}
                              />
                              <ActionIcon variant="subtle" color="gray.8" aria-label="Move choice up" onClick={() => setField({ options: move(field.options, oi, oi - 1) })}>
                                ↑
                              </ActionIcon>
                              <ActionIcon variant="subtle" color="red" aria-label={`Remove choice ${oi + 1}`} onClick={() => setField({ options: field.options.filter((_, j) => j !== oi) })}>
                                ✕
                              </ActionIcon>
                            </Group>
                          ))}
                        </Stack>
                        <Button variant="subtle" size="xs" mt={6} onClick={() => setField({ options: [...field.options, { value: "", label: "" }] })}>
                          Add a choice
                        </Button>
                      </div>
                    )}

                    {(field.type === "text" || field.type === "long_text") && (
                      <NumberInput
                        label="Longest length (characters)"
                        min={1}
                        value={field.validation.max_length ?? ""}
                        onChange={(v) => setField({ validation: { ...field.validation, max_length: v === "" ? null : Number(v) } })}
                        w={220}
                      />
                    )}
                    {field.type === "number" && (
                      <Group align="flex-end">
                        <NumberInput label="Lowest" value={field.validation.min ?? ""} onChange={(v) => setField({ validation: { ...field.validation, min: v === "" ? null : Number(v) } })} w={140} />
                        <NumberInput label="Highest" value={field.validation.max ?? ""} onChange={(v) => setField({ validation: { ...field.validation, max: v === "" ? null : Number(v) } })} w={140} />
                        <Checkbox label="Whole numbers only" checked={field.validation.integer} onChange={(e) => setField({ validation: { ...field.validation, integer: e.currentTarget.checked } })} mb={8} />
                      </Group>
                    )}
                    {field.type === "date" && (
                      <Checkbox label="Cannot be in the future" checked={field.validation.not_in_future} onChange={(e) => setField({ validation: { ...field.validation, not_in_future: e.currentTarget.checked } })} />
                    )}

                    <h3 className="editor-sub">Mapping</h3>
                    <Select
                      label="Filled from (EDC and case data)"
                      description="When a case opens the form, this field starts with that value"
                      placeholder="Not filled: the Data Manager enters it"
                      data={sourceData}
                      value={field.source}
                      onChange={(v) => setField({ source: v })}
                      clearable
                      searchable
                      w={420}
                    />
                    <TextInput
                      label="CDISC variable"
                      description="Metadata, e.g. AE.AESTDTC; it does not change how the field works"
                      value={field.cdisc ?? ""}
                      onChange={(e) => setField({ cdisc: e.currentTarget.value || null })}
                      w={320}
                    />
                    {body.sections.length > 1 && (
                      <Select
                        label="Section"
                        data={body.sections.map((s, i) => ({ value: String(i), label: s.title || `Section ${i + 1}` }))}
                        value={String(at.s)}
                        allowDeselect={false}
                        onChange={(v) => v !== null && moveToSection(Number(v))}
                        w={320}
                      />
                    )}
                  </Stack>
                </div>
              )}
            </Grid.Col>
          </Grid>
        </Tabs.Panel>

        <Tabs.Panel value="preview" pt="lg">
          <Preview body={body} sources={catalogue.data?.sources ?? []} />
        </Tabs.Panel>

        <Tabs.Panel value="versions" pt="lg">
          <h2>Published versions</h2>
          <DataTable
            empty="No version published yet."
            rows={d.versions.map((v) => ({
              Version: `Version ${v.version}${d.in_use === v.version ? " (in use)" : ""}`,
              Published: timeWords(v.at),
              By: v.by,
              Reason: v.reason,
            }))}
          />
          <Quiet>A published version never changes. Cases already filled in with a version keep it.</Quiet>
          <h2>History</h2>
          <DataTable
            empty="Nothing yet."
            rows={d.history.map((h) => ({ When: timeWords(h.at), Who: h.who, What: h.what, Reason: h.reason }))}
          />
        </Tabs.Panel>
      </Tabs>

      <Modal opened={publishing} onClose={() => setPublishing(false)} title={`Publish version ${(latest ?? 0) + 1}`}>
        <Stack>
          <p className="measure" style={{ margin: 0 }}>
            The study's cases will use this version for their AE form from now on. Cases already filled in keep the
            version they were filled with. A published version cannot be changed.
          </p>
          <Textarea
            label="Reason for this version"
            description="Kept in the audit trail"
            autosize
            minRows={2}
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            data-autofocus
          />
          <Group justify="flex-end">
            <Button variant="subtle" color="gray.8" onClick={() => setPublishing(false)}>
              Cancel
            </Button>
            <Button onClick={publish} disabled={!reason.trim()} loading={busy}>
              Publish version {(latest ?? 0) + 1}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}

/** The form as the Data Manager will see it, with where each mapped field is filled from. */
function Preview({ body, sources }: { body: AeFormBody; sources: Catalogue["sources"] }) {
  const [values, setValues] = useState<Record<string, Value>>({});
  return (
    <div className="measure-wide">
      <h2>{body.title}</h2>
      {body.description && <p className="measure">{body.description}</p>}
      <Quiet>A preview: nothing typed here is kept. In a case, fields marked "filled from" start with the case's value.</Quiet>
      {body.sections.map((s, si) => (
        <section key={si} className="section">
          <h3>{s.title}</h3>
          <div className="field-grid">
            {s.fields.map((f, fi) => (
              <div key={`${fi}-${f.id}`} className={isWide(f) ? "wide" : undefined}>
                <AeFieldInput
                  field={f}
                  value={values[f.id] ?? null}
                  onChange={(v) => setValues({ ...values, [f.id]: v })}
                  marker={
                    f.source ? (
                      <span className="origin">filled from {sources.find((x) => x.value === f.source)?.label ?? f.source}</span>
                    ) : null
                  }
                />
              </div>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
