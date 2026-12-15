import { Alert, Button, Group, Stack, Textarea } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { AeFieldInput, isWide, valueWords, type AeFormBody, type Value } from "../components/AeFields";
import { DataTable } from "../components/DataTable";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api, ApiError } from "../lib/api";
import { timeWords } from "../lib/words";
import type { TabProps } from "./CaseScreen";

type Page =
  | { available: false; text: string }
  | {
      available: true;
      form: AeFormBody;
      form_id: string;
      version: number;
      bound: boolean;
      values: Record<string, Value>;
      filled: Record<string, Value>;
      origins: Record<string, "edc" | "entered" | null>;
      notes: string[];
      can_submit: boolean;
      submissions: { at: string; by: string; version: number; reason: string }[];
    };

function same(a: Value | undefined, b: Value | undefined): boolean {
  return JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
}

/** The case's AE form (P-62): the study's form, filled from the case's EDC data, that the
 * Data Manager completes and submits; others read it. */
export function AeForm({ caseId, refresh }: TabProps) {
  const qc = useQueryClient();
  const key = ["ae-form", caseId];
  const page = useQuery({ queryKey: key, queryFn: () => api<Page>(`/cases/${caseId}/ae-form`) });
  const [values, setValues] = useState<Record<string, Value>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (page.data?.available) setValues(page.data.values);
  }, [page.data]);

  if (page.isLoading) return <Loading what="the AE form" />;
  if (page.isError) return <ErrorNote error={page.error} retry={() => page.refetch()} />;
  const d = page.data!;
  if (!d.available) return <Empty>{d.text}</Empty>;

  const edit = d.can_submit;
  const changed = d.form.sections.some((s) => s.fields.some((f) => !same(values[f.id], d.values[f.id])));

  function marker(id: string) {
    if (!d.available) return null;
    const filled = id in d.filled;
    if (!filled) return null;
    return same(values[id], d.filled[id]) ? (
      <span className="origin">from the EDC</span>
    ) : (
      <span className="origin changed">changed from the EDC value {String(d.filled[id])}</span>
    );
  }

  async function submit() {
    if (!d.available) return;
    setBusy(true);
    setErrors({});
    try {
      const r = await api<{ text: string }>(`/cases/${caseId}/ae-form`, {
        body: { answers: values, form_id: d.form_id, version: d.version, reason: d.bound ? reason : null },
      });
      setMessage({ ok: true, text: r.text });
      setReason("");
      await qc.invalidateQueries({ queryKey: key });
      refresh();
    } catch (e) {
      if (e instanceof ApiError) setErrors(e.fields);
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <h2>{d.form.title}</h2>
      <Quiet>
        {d.form_id}, version {d.version}.{" "}
        {d.bound
          ? "This case keeps this version: it was first submitted with it."
          : "The study's current form. The first submission fixes this version for the case."}
      </Quiet>
      {d.notes.length > 0 && (
        <Alert color="yellow" variant="light" title="EDC values that could not be filled in" mb="md">
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {d.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </Alert>
      )}
      {message && (
        <Alert color={message.ok ? "green" : "red"} variant="light" mb="md" withCloseButton onClose={() => setMessage(null)}>
          {message.text}
        </Alert>
      )}

      {d.form.sections.map((s, si) => (
        <section key={si} className="section">
          <h3>{s.title}</h3>
          {edit ? (
            <div className="field-grid">
              {s.fields.map((f) => (
                <div key={f.id} className={isWide(f) ? "wide" : undefined}>
                  <AeFieldInput
                    field={f}
                    value={values[f.id] ?? null}
                    onChange={(v) => {
                      setValues({ ...values, [f.id]: v });
                      setErrors({ ...errors, [f.id]: "" });
                    }}
                    error={errors[f.id] || undefined}
                    marker={marker(f.id)}
                  />
                </div>
              ))}
            </div>
          ) : (
            <dl className="answers">
              {s.fields.map((f) => (
                <div key={f.id}>
                  <dt>{f.label}</dt>
                  <dd>
                    {valueWords(f, d.values[f.id] ?? null)}{" "}
                    {d.origins[f.id] === "edc" && <span className="origin">from the EDC</span>}
                    {d.origins[f.id] === "entered" && <span className="origin">entered</span>}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </section>
      ))}

      {edit && (
        <section className="section">
          <Stack gap="sm" className="measure">
            {d.bound && (
              <Textarea
                label="Reason for the change"
                description="Kept in the case record with the new values"
                autosize
                minRows={2}
                value={reason}
                onChange={(e) => setReason(e.currentTarget.value)}
              />
            )}
            <Group>
              <Button onClick={submit} loading={busy} disabled={d.bound && (!changed || !reason.trim())}>
                {d.bound ? "Submit the changes" : "Submit the AE form"}
              </Button>
            </Group>
            <Quiet>Submitting is recorded in the case record. It is not an electronic signature.</Quiet>
          </Stack>
        </section>
      )}

      <section className="section">
        <h3>Submissions</h3>
        <DataTable
          empty="Not submitted yet."
          rows={d.submissions.map((x) => ({
            When: timeWords(x.at),
            By: x.by,
            Version: `Version ${x.version}`,
            Reason: x.reason || "First submission",
          }))}
        />
      </section>
    </div>
  );
}
