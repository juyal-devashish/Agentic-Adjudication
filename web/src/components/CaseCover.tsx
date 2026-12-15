import { Button, UnstyledButton } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type CaseHead } from "../lib/api";
import { dateWords } from "../lib/words";
import { valueWords, type AeField, type AeFormBody, type Value } from "./AeFields";
import { Quiet } from "./states";

type AeData =
  | { available: false; text: string }
  | {
      available: true;
      form: AeFormBody;
      values: Record<string, Value>;
      submissions: { version: number; by: string }[];
    };

/** The case's cover sheet: the case ID with its status and study, the event and key facts,
 * the AE form data for those who may read it, the rail and the next step. */
export function CaseCover({ head, tab, onAction }: { head: CaseHead; tab: string; onAction: (tab: string) => void }) {
  const { rail } = head;
  const status = head.facts.find((f) => f.label === "Status");
  const facts = head.facts.filter((f) => f !== status);
  const readsAeForm = head.tabs.some((t) => t.key === "ae_form");
  return (
    <header className="cover">
      <div className="cover-head">
        <h1 className="case-id">{head.id}</h1>
        {status && (
          <span className="cover-mark">
            <span className={status.ink && status.ink !== "none" ? `status ${status.ink}` : "status"}>{status.value}</span>
            {status.since && <span className="quiet"> since {dateWords(status.since)}</span>}
          </span>
        )}
        <span className="cover-mark">Study {head.study}</span>
      </div>
      <p className="case-event">{head.title}</p>
      <dl className="facts">
        {facts.map((f) => (
          <div key={f.label}>
            <dt>{f.label}</dt>
            <dd className={f.ink && f.ink !== "none" ? `status ${f.ink}` : undefined}>{f.value}</dd>
          </div>
        ))}
      </dl>
      {readsAeForm && <AeSummary caseId={head.id} onOpen={() => onAction("ae_form")} />}
      <ol className={`rail${rail.withdrawn ? " off" : ""}`} aria-label="Case progress">
        {rail.steps.map((label, i) => (
          <li
            key={label}
            className={i === rail.now ? "now" : i < rail.now ? "done" : ""}
            aria-current={i === rail.now ? "step" : undefined}
          >
            {label}
          </li>
        ))}
      </ol>
      {rail.now >= 0 && (
        <p className="rail-now" aria-hidden="true">
          Step {rail.now + 1} of {rail.steps.length}: {rail.steps[rail.now]}
        </p>
      )}
      <div className="next">
        <span>{head.next}</span>
        {head.action && head.action.tab !== tab && <Button size="xs" onClick={() => onAction(head.action!.tab)}>{head.action.label}</Button>}
      </div>
    </header>
  );
}

/** The AE form's current values in a grid, section by section; long text folds. */
function AeSummary({ caseId, onOpen }: { caseId: string; onOpen: () => void }) {
  const q = useQuery({ queryKey: ["ae-form", caseId], queryFn: () => api<AeData>(`/cases/${caseId}/ae-form`) });
  if (q.isPending) return <Quiet>Loading the AE form</Quiet>;
  if (q.isError) return <Quiet>The AE form could not be loaded: {q.error.message}</Quiet>;
  const d = q.data;
  if (!d.available) return <Quiet>{d.text}</Quiet>;
  const last = d.submissions[0];
  return (
    <section className="ae-summary" aria-label="AE form data">
      <div className="ae-summary-head">
        <h2>{d.form.title}</h2>
        <span className="quiet">
          {last ? `Version ${last.version}, submitted by ${last.by}` : "Not submitted yet. Values from the EDC."}
        </span>
        <UnstyledButton className="text-link" onClick={onOpen}>
          Open the AE form
        </UnstyledButton>
      </div>
      {d.form.sections.map((s) => (
        <div key={s.title} className="ae-section">
          {d.form.sections.length > 1 && <h3>{s.title}</h3>}
          <dl className="ae-grid">
            {s.fields.map((f) => (
              <AeValue key={f.id} field={f} value={d.values[f.id] ?? null} />
            ))}
          </dl>
        </div>
      ))}
    </section>
  );
}

const FOLD_AT = 140;

function AeValue({ field, value }: { field: AeField; value: Value }) {
  const [open, setOpen] = useState(false);
  const words = field.type === "date" && typeof value === "string" && value ? dateWords(value) : valueWords(field, value);
  const long = field.type === "long_text";
  const folds = long && words.length > FOLD_AT;
  return (
    <div className={long ? "wide" : undefined}>
      <dt>{field.label}</dt>
      <dd className={words === "Not recorded" ? "quiet" : undefined}>
        <span className={folds && !open ? "folded" : undefined}>{words}</span>
        {folds && (
          <UnstyledButton className="text-link" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? "Show less" : "Show all"}
          </UnstyledButton>
        )}
      </dd>
    </div>
  );
}
