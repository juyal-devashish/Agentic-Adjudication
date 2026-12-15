import { Alert, Button } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable } from "../components/DataTable";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api } from "../lib/api";
import type { TabProps } from "./CaseScreen";

type Outcome = {
  round: number;
  superseded: boolean;
  signed_off: string | null;
  rows: Record<string, string>[];
  related: boolean;
  export: string | null;
  note: string;
};
type Data = {
  package: { signed: string; files: string[] } | null;
  started: boolean;
  text?: string;
  round?: number;
  passes?: number;
  state?: string;
  hidden?: boolean;
  reviews?: { slot: string; who: string; signed: boolean }[];
  outcomes?: Outcome[];
  sign_off?: {
    rows: Record<string, string>[];
    related: boolean;
    chair: string;
    can_sign: boolean;
    signed: string | null;
    shown: { path: string; sha256: string };
  };
};

/** How the case was adjudicated: the reviews and each outcome, with where every final
 * answer came from. An adjudicator sees it only once the reviews are closed. The committee
 * Chair, and only the Chair, signs each outcome off before it is exported (P-65); everyone
 * else reads it. */
export function Outcome({ caseId, session, refresh }: TabProps) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [caseId, "outcome"], queryFn: () => api<Data>(`/cases/${caseId}/outcome`) });
  const [signing, { open, close }] = useDisclosure(false);
  const [done, setDone] = useState<string | null>(null);
  if (q.isPending) return <Loading what="the outcome" />;
  if (q.isError) return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  const so = d.sign_off;
  return (
    <>
      {done && (
        <Alert color="green" variant="light" mb="md" withCloseButton onClose={() => setDone(null)}>
          {done}
        </Alert>
      )}
      {so && (
        <section>
          <h2>Outcome for sign-off</h2>
          <p className="measure">
            {so.signed
              ? `${so.signed} It is exported to the EDC next.`
              : so.can_sign
                ? "Code derived this outcome from the signed reviews. As the committee Chair, check it and sign it off; it is exported to the EDC only after your signature."
                : `Derived from the signed reviews. It waits for the committee Chair, ${so.chair}, to sign it off; nothing is exported before that.`}
          </p>
          <DataTable rows={so.rows} empty="" />
          {so.related && (
            <p className="measure">
              <span className="status bad">Related to the study drug</span>: pharmacovigilance is e-mailed once the
              outcome is signed off.
            </p>
          )}
          {so.can_sign && (
            <>
              <Button onClick={open} mt="sm">
                Sign off the outcome
              </Button>
              <SignDialog
                opened={signing}
                onClose={close}
                title="Sign off the outcome"
                signer={session.person.name}
                action="Sign off the outcome"
                meaning={
                  <p>
                    As the committee Chair you confirm the outcome above, derived from the signed reviews, as the
                    adjudication outcome of this case. It is then exported to the EDC.
                  </p>
                }
                onSign={async (password) => {
                  const r = await api<{ text: string }>(`/cases/${caseId}/outcome/sign-off`, {
                    body: { password, shown: so.shown },
                  });
                  setDone(r.text);
                  void qc.invalidateQueries({ queryKey: [caseId] });
                  refresh();
                }}
              />
            </>
          )}
        </section>
      )}
      <section className={so ? "section" : undefined}>
        <h2>Adjudication</h2>
        {!d.started && <Empty>{d.text}</Empty>}
        {d.started && (
          <>
            <p className="measure">
              Round {d.round}
              {d.passes && d.passes > 1 ? `, review ${d.passes}` : ""}. {d.state}.
            </p>
            {d.hidden ? (
              <Quiet>The other reviews and the outcome are shown once the reviews are closed.</Quiet>
            ) : (
              <DataTable
                empty=""
                rows={(d.reviews ?? []).map((r) => ({
                  Review: `Adjudicator ${r.slot}`,
                  Who: r.who,
                  Status: r.signed ? <span className="status good">Signed</span> : "Open",
                }))}
              />
            )}
          </>
        )}
      </section>
      {d.started && !d.hidden && (
        <section className="section">
          <h2>Outcome</h2>
          {(d.outcomes ?? []).length === 0 && (
            <Empty>
              {so
                ? "The outcome above is exported once the committee Chair signs it off."
                : "No outcome yet. It is derived once the reviews or the committee settle every question, and the committee Chair signs it off."}
            </Empty>
          )}
          {(d.outcomes ?? []).map((o) => (
            <div key={o.round} style={{ marginBottom: 28, opacity: o.superseded ? 0.75 : 1 }}>
              <h3>
                Outcome of round {o.round}
                {o.superseded && <span className="quiet"> (superseded by a re-adjudication)</span>}
              </h3>
              <DataTable rows={o.rows} empty="" />
              {o.signed_off && <p className="measure">{o.signed_off}</p>}
              {o.related && (
                <p className="measure">
                  <span className="status bad">Related to the study drug</span>: pharmacovigilance was e-mailed (no
                  clinical content).
                </p>
              )}
              <p className="measure">{o.export ?? "Not exported to the EDC yet."}</p>
              <Quiet>{o.note}</Quiet>
            </div>
          ))}
        </section>
      )}
      {d.package && (
        <section className="section">
          <h2>What the site submitted</h2>
          <p className="measure">{d.package.signed}</p>
          <ul className="measure">
            {d.package.files.map((f) => (
              <li key={f}>{f}</li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
