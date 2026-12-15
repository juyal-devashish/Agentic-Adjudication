import { Switch, Tabs } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable } from "../components/DataTable";
import { ErrorNote, Loading } from "../components/states";
import { api } from "../lib/api";
import { dateWords, plural, timeWords } from "../lib/words";
import type { TabProps } from "./CaseScreen";

type Timeline = {
  intact: boolean;
  records: number;
  problems: string[];
  entries: { at: string; who: string; by_person: boolean; what: string; reason: string }[];
};
type Rule = { passed: boolean; label: string; kind?: string; field?: string; value?: string; children?: Rule[] };
type Source = {
  ae: { label: string; value: string }[];
  eligible: boolean;
  rules: Rule[];
  demographics: string;
  related: { title: string; rows: Record<string, string>[] }[];
  prior: Record<string, string | number>[];
};
type Notes = { notes: { at: string; to: string; subject: string; email: string; slack: string; teams: string }[] };

function Rules({ rules }: { rules: Rule[] }) {
  return (
    <ul className="measure">
      {rules.map((r, i) => (
        <li key={i}>
          <span className={`status ${r.passed ? "good" : "bad"}`}>{r.passed ? "Met" : "Not met"}</span>: {r.label}{" "}
          {r.kind ? (
            <span className="quiet">({r.kind})</span>
          ) : (
            <span className="quiet">
              ({r.field}: {r.value})
            </span>
          )}
          {r.children && <Rules rules={r.children} />}
        </li>
      ))}
    </ul>
  );
}

/** The case record: audit trail with its seal check, source data and notifications. */
export function Record({ caseId }: TabProps) {
  const [peopleOnly, setPeopleOnly] = useState(false);
  const tl = useQuery({ queryKey: [caseId, "timeline"], queryFn: () => api<Timeline>(`/cases/${caseId}/timeline`) });
  const src = useQuery({ queryKey: [caseId, "source"], queryFn: () => api<Source>(`/cases/${caseId}/source`) });
  const notes = useQuery({ queryKey: [caseId, "notes"], queryFn: () => api<Notes>(`/cases/${caseId}/notifications`) });

  const entries = tl.data ? tl.data.entries.filter((e) => !peopleOnly || e.by_person) : [];
  return (
    <>
      <section>
        <h2>Audit trail</h2>
        {tl.isPending && <Loading what="the audit trail" />}
        {tl.isError && <ErrorNote error={tl.error} retry={() => tl.refetch()} />}
        {tl.data && (
          <>
            {tl.data.intact ? (
              <p className="measure">
                <span className="status good">Intact</span>: nothing in this record has changed since it was
                written ({plural(tl.data.records, "entry", "entries")}, every file checked).
              </p>
            ) : (
              <div className="measure">
                <span className="status bad">Changed after the fact</span>. The record no longer matches what
                was written:
                <ul>
                  {tl.data.problems.map((p) => (
                    <li key={p}>{p}</li>
                  ))}
                </ul>
              </div>
            )}
            <Switch
              label="Only actions by people"
              checked={peopleOnly}
              onChange={(e) => setPeopleOnly(e.currentTarget.checked)}
              my="sm"
            />
            {peopleOnly && <p className="quiet">Showing {entries.length} of {tl.data.entries.length} entries.</p>}
            <DataTable
              empty="No entries."
              rows={entries.map((e) => ({ When: timeWords(e.at), Who: e.who, What: e.what, Reason: e.reason }))}
            />
          </>
        )}
      </section>

      <section className="section">
        <h2>Source data from the EDC</h2>
        {src.isPending && <Loading what="the source data" />}
        {src.isError && <ErrorNote error={src.error} retry={() => src.refetch()} />}
        {src.data && (
          <Tabs defaultValue="ae" variant="pills" radius={2}>
            <Tabs.List mb="md">
              <Tabs.Tab value="ae">Adverse event</Tabs.Tab>
              <Tabs.Tab value="rules">Eligibility</Tabs.Tab>
              <Tabs.Tab value="related">Related data</Tabs.Tab>
              <Tabs.Tab value="prior">Earlier similar events</Tabs.Tab>
            </Tabs.List>
            <Tabs.Panel value="ae">
              <DataTable empty="" rows={src.data.ae.map((r) => ({ Field: r.label, Value: r.value }))} />
            </Tabs.Panel>
            <Tabs.Panel value="rules">
              <p className="measure">
                When the case was created, this adverse event {src.data.eligible ? "met" : "did not meet"} the
                study's rules for adjudication.
              </p>
              <Rules rules={src.data.rules} />
            </Tabs.Panel>
            <Tabs.Panel value="related">
              <p className="measure">
                {src.data.demographics} No name, date of birth or address is pulled from the EDC.
              </p>
              {src.data.related.map((t) => (
                <div key={t.title}>
                  <h3>{t.title}</h3>
                  <DataTable rows={t.rows} empty="None recorded." />
                </div>
              ))}
            </Tabs.Panel>
            <Tabs.Panel value="prior">
              <DataTable
                rows={src.data.prior}
                empty="No earlier similar events for this subject in the 365 days before onset."
              />
            </Tabs.Panel>
          </Tabs>
        )}
      </section>

      <section className="section">
        <h2>Notifications</h2>
        {notes.data && notes.data.notes.length > 0 && (
          <p className="measure">Messages carry no clinical content in e-mail: only the case number, the task and a link.</p>
        )}
        {notes.data && (
          <DataTable
            empty="No notifications for this case yet."
            rows={notes.data.notes.map((n) => ({
              When: `${dateWords(n.at)} ${n.at.slice(11, 16)}`,
              To: n.to,
              Message: n.subject,
              "E-mail": n.email,
              Slack: n.slack,
              ...(notes.data.notes.some((x) => x.teams !== "Not posted") ? { Teams: n.teams } : {}),
            }))}
          />
        )}
      </section>
    </>
  );
}
