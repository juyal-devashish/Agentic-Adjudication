import { Group, SegmentedControl, Select, TextInput, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Empty, ErrorNote, Loading, StatusWord } from "../components/states";
import { api, type CaseRow, type Session } from "../lib/api";
import { dateWords } from "../lib/words";

const NONE: Record<string, string> = {
  data_manager: "No cases yet. Import an AE file on AE import first.",
  adjudicator: "No cases are assigned to you yet.",
};

/** Every case this person may see, with filters. */
export function Cases({ session }: { session: Session }) {
  const navigate = useNavigate();
  const role = session.person.role;
  const q = useQuery({
    queryKey: ["cases"],
    queryFn: () => api<{ cases: CaseRow[]; steps: string[] }>("/cases"),
    refetchInterval: 15_000,
  });
  const [text, setText] = useState("");
  const [state, setState] = useState<string | null>(null);
  const [mine, setMine] = useState("all");

  const rows = q.data?.cases ?? [];
  const states = useMemo(() => [...new Set(rows.map((r) => r.state))].sort(), [rows]);
  const shown = rows.filter(
    (r) =>
      (!text || `${r.id} ${r.subject} ${r.ae_id}`.toLowerCase().includes(text.toLowerCase())) &&
      (!state || r.state === state) &&
      (mine === "all" || r.task),
  );

  return (
    <>
      <Title order={1} className="page-title">
        {role === "adjudicator" ? "My cases" : "Cases"}
      </Title>
      <p className="lede">
        {role === "site"
          ? `Cases of ${session.person.site_name}. Open one to upload, review and sign its documents.`
          : role === "adjudicator"
            ? "Cases assigned to you. Other adjudicators' cases are not shown."
            : "Every case in the study. Open one to see where it is and what happens next."}
      </p>
      {q.isPending && <Loading what="the cases" />}
      {q.isError && <ErrorNote error={q.error} retry={() => q.refetch()} />}
      {q.data && rows.length === 0 && (
        <Empty>{NONE[role] ?? "No cases yet. They appear here once the data manager imports AE records."}</Empty>
      )}
      {rows.length > 0 && (
        <>
          <Group gap="md" mb="md" align="flex-end" wrap="wrap">
            <TextInput
              label="Find"
              placeholder="Case, subject or AE"
              value={text}
              onChange={(e) => setText(e.currentTarget.value)}
              w={240}
            />
            <Select label="Status" placeholder="Any status" data={states} value={state} onChange={setState} clearable w={260} />
            <SegmentedControl
              value={mine}
              onChange={setMine}
              data={[
                { value: "all", label: "All" },
                { value: "mine", label: "Waiting for me" },
              ]}
            />
          </Group>
          {shown.length === 0 ? (
            <Empty>No case matches these filters.</Empty>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Case</th>
                    <th>Subject</th>
                    <th>AE</th>
                    {role !== "site" && <th>Site</th>}
                    <th>Status</th>
                    <th>Since</th>
                    <th>Your step</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.id} className="link-row" onClick={() => navigate(`/cases/${r.id}`)}>
                      <td>
                        <Link to={`/cases/${r.id}`} onClick={(e) => e.stopPropagation()}>
                          {r.id}
                        </Link>
                      </td>
                      <td>{r.subject}</td>
                      <td>{r.ae_id}</td>
                      {role !== "site" && <td>{r.site_name}</td>}
                      <td>
                        <StatusWord word={r.state} ink={r.ink} />
                        {r.flags && <div className="status bad">{r.flags}</div>}
                      </td>
                      <td>{dateWords(r.since)}</td>
                      <td>{r.task ? r.task.words : <span className="quiet">Nothing</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
