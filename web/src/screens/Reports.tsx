import { Anchor, Select, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Option } from "../components/MemberFields";
import { ErrorNote, Loading, Quiet } from "../components/states";
import { api, type Session } from "../lib/api";

type Listing = {
  study: string;
  studies: Option[];
  reports: { id: string; name: string; about: string }[];
  not_built: { name: string; why: string }[];
};

/** Reports (P-75; docs/reports.md): the spreadsheets this person may download, each holding
 * only what they may see in the app. The Admin, who is in no study, picks the study. Every
 * download is recorded in the audit log. */
export function Reports({ session }: { session: Session }) {
  const [study, setStudy] = useState<string | null>(null);
  const q = study ? `?study=${encodeURIComponent(study)}` : "";
  const list = useQuery({ queryKey: ["reports", study], queryFn: () => api<Listing>(`/reports${q}`) });

  if (list.isLoading) return <Loading what="the reports" />;
  if (list.isError) return <ErrorNote error={list.error} retry={() => list.refetch()} />;
  const d = list.data!;
  const here = d.study;

  return (
    <>
      <Title order={1} className="page-title">
        Reports
      </Title>
      <p className="lede">
        Spreadsheets of study {here} as of now. Each holds only what you can see in the app
        {session.person.site_name ? `: ${session.person.site_name}'s events` : ""}. Every download is recorded in the
        audit log.
      </p>
      {d.studies.length > 0 && (
        <Select
          label="Study"
          data={d.studies}
          value={here}
          allowDeselect={false}
          maw={360}
          mb="md"
          onChange={(v) => v && setStudy(v)}
        />
      )}
      <section className="section">
        {d.reports.length === 0 ? (
          <Quiet>No report is available to your role.</Quiet>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Report</th>
                <th>What it holds</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {d.reports.map((r) => (
                <tr key={r.id}>
                  <td>
                    <strong>{r.name}</strong>
                  </td>
                  <td>{r.about}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <Anchor href={`/api/reports/${r.id}?study=${encodeURIComponent(here)}`} download>
                      Download .xlsx
                    </Anchor>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      {d.not_built.length > 0 && (
        <section className="section">
          <h2>Not available yet</h2>
          {d.not_built.map((n) => (
            <p key={n.name} className="quiet">
              {n.name}: {n.why}
            </p>
          ))}
        </section>
      )}
    </>
  );
}
