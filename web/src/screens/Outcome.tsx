import { useQuery } from "@tanstack/react-query";
import { DataTable } from "../components/DataTable";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api } from "../lib/api";
import type { TabProps } from "./CaseScreen";

type Outcome = {
  round: number;
  superseded: boolean;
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
};

/** How the case was adjudicated: the reviews and each outcome, with where every final
 * answer came from. An adjudicator sees it only once the reviews are closed. */
export function Outcome({ caseId }: TabProps) {
  const q = useQuery({ queryKey: [caseId, "outcome"], queryFn: () => api<Data>(`/cases/${caseId}/outcome`) });
  if (q.isPending) return <Loading what="the outcome" />;
  if (q.isError) return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  return (
    <>
      <section>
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
          {(d.outcomes ?? []).length === 0 && <Empty>No outcome yet. It is derived once the reviews or the committee settle every question.</Empty>}
          {(d.outcomes ?? []).map((o) => (
            <div key={o.round} style={{ marginBottom: 28, opacity: o.superseded ? 0.75 : 1 }}>
              <h3>
                Outcome of round {o.round}
                {o.superseded && <span className="quiet"> (superseded by a re-adjudication)</span>}
              </h3>
              <DataTable rows={o.rows} empty="" />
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
