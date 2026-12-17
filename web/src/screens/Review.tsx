import { Alert, Button, Collapse, Grid, Group, Pagination, Radio, Stack, Text, Textarea, TextInput } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { rowClasses } from "../components/AeFields";
import { DataTable } from "../components/DataTable";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api } from "../lib/api";
import { plural, timeWords } from "../lib/words";
import type { TabProps } from "./CaseScreen";

export type FormField = {
  id: string;
  label: string;
  help?: string;
  type: "enum" | "date" | "text";
  required: boolean;
  options: { value: string; label: string }[];
  show_if: Record<string, string> | null;
};
export type Package = {
  round: number;
  passes: number;
  dossier_version: number;
  dossier_pages: number;
  narrative: string;
};
/** The case's AE form as it stood when the reviews opened: labels and values only (P-66). */
export type AeFormView =
  | { available: false; text: string }
  | {
      available: true;
      title: string;
      version: number;
      submitted_at: string;
      sections: { title: string; rows: { label: string; value: string }[] }[];
    };
type Shared = { title: string; form: { id: string; version: number }; package: Package; ae_form: AeFormView };
type ReviewData =
  | ({ mode: "none"; text: string } & Partial<Shared>)
  | ({ mode: "signed"; text: string; answers: { Question: string; Answer: string }[] } & Shared)
  | ({
      mode: "open";
      text: string;
      slot: string;
      fields: FormField[];
      draft: Record<string, string>;
      can_ask_more: boolean;
    } & Shared);

export function shownFields(fields: FormField[], answers: Record<string, string>): FormField[] {
  return fields.filter((f) => Object.entries(f.show_if ?? {}).every(([k, v]) => answers[k] === v));
}

/** One answer of the form: a choice, a date or text, as one row of the form (question left,
 * answer right); free text takes the whole width. */
export function FieldInput({
  field,
  value,
  onChange,
  label,
}: {
  field: FormField;
  value: string | undefined;
  onChange: (v: string) => void;
  label?: string;
}) {
  const common = {
    label: label ?? field.label,
    description: field.help || undefined,
    withAsterisk: field.required,
    classNames: rowClasses({ wide: field.type === "text", short: field.type === "date" }),
  };
  if (field.type === "enum")
    return (
      <Radio.Group {...common} value={value ?? null} onChange={onChange}>
        <Group gap="lg" mt={6}>
          {field.options.map((o) => (
            <Radio key={o.value} value={o.value} label={o.label} />
          ))}
        </Group>
      </Radio.Group>
    );
  if (field.type === "date")
    return <TextInput {...common} type="date" value={value ?? ""} onChange={(e) => onChange(e.currentTarget.value)} />;
  return (
    <Textarea {...common} value={value ?? ""} onChange={(e) => onChange(e.currentTarget.value)} autosize minRows={3} />
  );
}

/** The Flow 3 package: the dossier locked at the Quality Check, a page at a time, and the
 * narrative the Safety Specialist signed. */
export function PackageView({ caseId, pkg }: { caseId: string; pkg: Package }) {
  const [page, setPage] = useState(1);
  return (
    <section>
      <h2>Dossier and narrative</h2>
      <Quiet>
        Round {pkg.round}
        {pkg.passes > 1 ? `, review ${pkg.passes} (after more data)` : ""}. Dossier version {pkg.dossier_version},
        locked at the Quality Check, {plural(pkg.dossier_pages, "page")}.
      </Quiet>
      <Grid gutter="xl">
        <Grid.Col span={{ base: 12, md: 7 }}>
          <div className="page-view">
            <img src={`/api/cases/${caseId}/package/dossier/${page}`} alt={`Dossier, page ${page}`} />
          </div>
          {pkg.dossier_pages > 1 && (
            <Pagination total={pkg.dossier_pages} value={page} onChange={setPage} mt="sm" size="sm" />
          )}
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 5 }}>
          <h3 style={{ marginTop: 0 }}>Narrative, signed at the Quality Check</h3>
          <div
            className="doc-text"
            aria-label="Narrative, signed at the Quality Check"
            style={{ maxHeight: 760, overflowY: "auto" }}
          >
            {pkg.narrative}
          </div>
        </Grid.Col>
      </Grid>
    </section>
  );
}

/** The case's AE form, read-only, as the Data Manager submitted it before the reviews opened. */
export function AeFormRead({ view }: { view: AeFormView }) {
  return (
    <section>
      <h2>AE form</h2>
      {!view.available ? (
        <Quiet>{view.text}</Quiet>
      ) : (
        <>
          <Quiet>
            {view.title}, version {view.version}, as the Data Manager submitted it on {timeWords(view.submitted_at)}.
            Read-only.
          </Quiet>
          {view.sections.map((s) => (
            <div key={s.title} className="ae-read">
              <h3>{s.title}</h3>
              <dl className="answers">
                {s.rows.map((r) => (
                  <div key={r.label}>
                    <dt>{r.label}</dt>
                    <dd>{r.value}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </>
      )}
    </section>
  );
}

/** The adjudicator's blind review: the case's AE form (read-only), the package, then the
 * study's adjudication form, Save draft and Sign my review. Other reviews are never shown
 * here. */
export function Review({ caseId, session, refresh }: TabProps) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [caseId, "review"], queryFn: () => api<ReviewData>(`/cases/${caseId}/review`) });
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [signing, { open: openSign, close: closeSign }] = useDisclosure(false);
  const [more, { toggle: toggleMore }] = useDisclosure(false);
  const [asking, { open: openAsk, close: closeAsk }] = useDisclosure(false);
  const [need, setNeed] = useState("");

  const draftKey = q.data?.mode === "open" ? JSON.stringify(q.data.draft) : "";
  useEffect(() => {
    if (q.data?.mode === "open") setAnswers(q.data.draft);
    // only when a new draft arrives, not on every refetch of the same one
  }, [draftKey]);

  if (q.isPending) return <Loading what="your review" />;
  if (q.isError) return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  const reload = () => {
    void qc.invalidateQueries({ queryKey: [caseId] });
    refresh();
  };

  const shown = d.mode === "open" ? shownFields(d.fields, answers) : [];
  const given = Object.fromEntries(shown.filter((f) => answers[f.id]).map((f) => [f.id, answers[f.id]]));
  const missing = shown.filter((f) => f.required && !answers[f.id]);

  async function saveDraft() {
    setBusy(true);
    try {
      const r = await api<{ text: string }>(`/cases/${caseId}/review/draft`, { body: { answers: given } });
      setMessage({ ok: true, text: r.text });
    } catch (e) {
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {d.ae_form && <AeFormRead view={d.ae_form} />}
      {d.package && (
        <div className="section">
          <PackageView caseId={caseId} pkg={d.package} />
        </div>
      )}
      <section className={d.package ? "section" : undefined}>
        <h2>{d.title ?? "Review"}</h2>
        {d.form && (
          <Quiet>
            The study's adjudication form {d.form.id}, version {d.form.version}, fixed for this round.
          </Quiet>
        )}
        {message && (
          <Alert color={message.ok ? "green" : "red"} variant="light" mb="md" withCloseButton onClose={() => setMessage(null)}>
            {message.text}
          </Alert>
        )}
        {d.mode === "none" && <Empty>{d.text}</Empty>}
        {d.mode === "signed" && (
          <>
            <p className="measure">{d.text}</p>
            <DataTable rows={d.answers.map((a) => ({ Question: a.Question, "Your answer": a.Answer }))} empty="" />
          </>
        )}
        {d.mode === "open" && (
          <Stack gap="lg">
            <p className="measure" style={{ margin: 0 }}>
              {d.text}
            </p>
            <div className="qa-list">
              {shown.map((f) => (
                <FieldInput
                  key={f.id}
                  field={f}
                  value={answers[f.id]}
                  onChange={(v) => setAnswers({ ...answers, [f.id]: v })}
                />
              ))}
            </div>
            <Group>
              <Button onClick={openSign} disabled={missing.length > 0}>
                Sign my review
              </Button>
              <Button variant="default" loading={busy} onClick={saveDraft}>
                Save draft
              </Button>
            </Group>
            {missing.length > 0 && (
              <Quiet>
                Answer {missing.length === 1 ? "the question" : `the ${missing.length} questions`} marked * to sign.
              </Quiet>
            )}
            <SignDialog
              opened={signing}
              onClose={closeSign}
              title="Sign my review"
              signer={session.person.name}
              action="Sign my review"
              meaning={
                <p>
                  You sign your answers as Adjudicator {d.slot}. Signed answers cannot be changed. The reviews are
                  compared by code once every review is signed.
                </p>
              }
              onSign={async (password) => {
                await api(`/cases/${caseId}/review/sign`, { body: { password, answers: given } });
                setMessage({ ok: true, text: "Review signed." });
                reload();
              }}
            />
            {d.can_ask_more && (
              <div>
                <Button variant="subtle" color="gray.8" px={0} onClick={toggleMore}>
                  {more ? "Hide: ask for more data" : "Ask for more data"}
                </Button>
                <Collapse in={more}>
                  <Stack gap="sm" mt="sm" className="measure">
                    <Text size="sm">
                      The reviews pause and the site gets a query. The new documents go through de-identification and
                      the Quality Check, then both reviews start again.
                    </Text>
                    <Textarea label="What is needed" value={need} onChange={(e) => setNeed(e.currentTarget.value)} autosize minRows={2} />
                    <div>
                      <Button variant="default" disabled={!need.trim()} onClick={openAsk}>
                        Sign and ask the site for more data
                      </Button>
                    </div>
                  </Stack>
                </Collapse>
                <SignDialog
                  opened={asking}
                  onClose={closeAsk}
                  title="Ask the site for more data"
                  signer={session.person.name}
                  action="Sign and ask the site for more data"
                  meaning={<p>The site gets a query: {need}</p>}
                  onSign={async (password) => {
                    await api(`/cases/${caseId}/review/more-data`, { body: { password, text: need } });
                    setMessage({ ok: true, text: "Asked the site for more data. The reviews pause until it arrives." });
                    setNeed("");
                    reload();
                  }}
                />
              </div>
            )}
          </Stack>
        )}
      </section>
    </>
  );
}
