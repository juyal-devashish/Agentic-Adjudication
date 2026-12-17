import { Alert, Button, Collapse, MultiSelect, Stack, Text, Textarea, TextInput } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable } from "../components/DataTable";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api } from "../lib/api";
import type { TabProps } from "./CaseScreen";
import { rowClasses } from "../components/AeFields";
import { FieldInput, type FormField } from "./Review";

type Meeting = {
  held_on: string;
  attendees: string;
  quorum_met: boolean;
  summary: string;
  decisions: { Question: string; Decision: string }[];
  stale: boolean;
  can_sign: boolean;
  ref: Record<string, unknown>;
};
type Data =
  | { waiting: false; text: string }
  | {
      waiting: true;
      open_fields: Record<string, string>[];
      rationales: { slot: string; question: string; text: string }[];
      resumed: boolean;
      chair: string;
      quorum: number;
      is_coordinator: boolean;
      meeting: Meeting | null;
      members?: { value: string; label: string }[];
      decisions?: FormField[];
      today?: string;
    };

/** The committee: every review's answer on the questions still open; the Coordinator
 * records the meeting, the Chair signs its consensus. */
export function Committee({ caseId, session, refresh }: TabProps) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [caseId, "committee"], queryFn: () => api<Data>(`/cases/${caseId}/committee`) });
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [showRationales, { toggle: toggleRationales }] = useDisclosure(false);
  const [signing, { open: openSign, close: closeSign }] = useDisclosure(false);

  if (q.isPending) return <Loading what="the committee" />;
  if (q.isError) return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  if (!d.waiting) return <Empty>{d.text}</Empty>;
  const reload = () => {
    void qc.invalidateQueries({ queryKey: [caseId] });
    refresh();
  };
  const m = d.meeting;

  return (
    <>
      {message && (
        <Alert color={message.ok ? "green" : "red"} variant="light" mb="md" withCloseButton onClose={() => setMessage(null)}>
          {message.text}
        </Alert>
      )}
      <section>
        <h2>Open questions</h2>
        <Quiet>The committee sees every review's answer on the questions still open.</Quiet>
        <DataTable rows={d.open_fields} empty="No question is open." />
        {d.rationales.length > 0 && (
          <>
            <Button variant="subtle" color="gray.8" px={0} mt="xs" onClick={toggleRationales}>
              {showRationales ? "Hide the rationales" : "Show the rationales"}
            </Button>
            <Collapse in={showRationales}>
              <Stack gap="xs" className="measure" mt="xs">
                {d.rationales.map((r) => (
                  <Text key={`${r.slot}-${r.question}`} size="sm">
                    <strong>
                      Adjudicator {r.slot}, {r.question}:
                    </strong>{" "}
                    {r.text}
                  </Text>
                ))}
              </Stack>
            </Collapse>
          </>
        )}
        {d.resumed && <Quiet>More data arrived after the committee asked for it: the dossier is updated.</Quiet>}
      </section>

      {d.is_coordinator && d.members && d.decisions && (
        <RecordMeeting
          caseId={caseId}
          data={{ members: d.members, decisions: d.decisions, today: d.today ?? "", quorum: d.quorum, chair: d.chair }}
          signer={session.person.name}
          onDone={(text, ok) => {
            setMessage({ ok, text });
            reload();
          }}
        />
      )}

      {m && (
        <section className="section">
          <h2>Recorded meeting</h2>
          <p className="measure">
            {m.held_on}. Attendees: {m.attendees}. Quorum{" "}
            <span className={`status ${m.quorum_met ? "good" : "bad"}`}>{m.quorum_met ? "met" : "not met"}</span>.
          </p>
          <div className="doc-text">{m.summary}</div>
          <div style={{ marginTop: 16 }}>
            <DataTable rows={m.decisions} empty="" />
          </div>
          {m.stale && (
            <Alert color="yellow" variant="light" mt="md">
              This meeting was before the new data arrived. Record the next meeting.
            </Alert>
          )}
          {m.can_sign && (
            <>
              <Button mt="md" onClick={openSign}>
                Sign the consensus
              </Button>
              <SignDialog
                opened={signing}
                onClose={closeSign}
                title="Sign the committee's consensus"
                signer={session.person.name}
                action="Sign the consensus"
                meaning={
                  <p>
                    As the committee's Chair you sign the decisions recorded above, from the meeting on {m.held_on}. The
                    outcome is then derived and exported to the EDC.
                  </p>
                }
                onSign={async (password) => {
                  await api(`/cases/${caseId}/committee/consensus`, { body: { password, shown: m.ref } });
                  setMessage({ ok: true, text: "Consensus signed." });
                  reload();
                }}
              />
            </>
          )}
          {!m.can_sign && !d.is_coordinator && !m.stale && !m.quorum_met && (
            <Quiet>The recorded meeting had no quorum: the Coordinator records the next one.</Quiet>
          )}
        </section>
      )}
      {!m && !d.is_coordinator && <Empty>The Coordinator has not recorded the meeting yet. You sign once it is.</Empty>}
    </>
  );
}

function RecordMeeting({
  caseId,
  data,
  signer,
  onDone,
}: {
  caseId: string;
  data: { members: { value: string; label: string }[]; decisions: FormField[]; today: string; quorum: number; chair: string };
  signer: string;
  onDone: (text: string, ok: boolean) => void;
}) {
  const [held, setHeld] = useState(data.today);
  const [attendees, setAttendees] = useState<string[]>(data.members.map((m) => m.value));
  const [summary, setSummary] = useState("");
  const [decisions, setDecisions] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [more, { toggle: toggleMore }] = useDisclosure(false);
  const [asking, { open: openAsk, close: closeAsk }] = useDisclosure(false);
  const [need, setNeed] = useState("");

  async function record() {
    setBusy(true);
    try {
      const r = await api<{ text: string }>(`/cases/${caseId}/committee/meeting`, {
        body: { held_on: held, attendees, summary, decisions },
      });
      setSummary("");
      setDecisions({});
      onDone(r.text, true);
    } catch (e) {
      onDone(e instanceof Error ? e.message : String(e), false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="section">
      <h2>Record the meeting</h2>
      <Stack gap="md">
        <div className="qa-list">
          <TextInput
            type="date"
            label="Meeting date"
            value={held}
            max={data.today}
            onChange={(e) => setHeld(e.currentTarget.value)}
            classNames={rowClasses({ short: true })}
          />
          <MultiSelect
            label="Attendees"
            data={data.members}
            value={attendees}
            onChange={setAttendees}
            classNames={rowClasses()}
          />
          <Textarea
            label="Summary of the discussion"
            withAsterisk
            value={summary}
            onChange={(e) => setSummary(e.currentTarget.value)}
            autosize
            minRows={3}
            classNames={rowClasses({ wide: true })}
          />
          {data.decisions.map((f) => (
            <FieldInput
              key={f.id}
              field={f}
              label={`Decision: ${f.label}`}
              value={decisions[f.id]}
              onChange={(v) => setDecisions({ ...decisions, [f.id]: v })}
            />
          ))}
        </div>
        <div>
          <Button onClick={record} loading={busy} disabled={!summary.trim()}>
            Record the meeting
          </Button>
        </div>
        <Quiet>
          Quorum: at least {data.quorum} attendees, including the Chair ({data.chair}).
        </Quiet>
        <div>
          <Button variant="subtle" color="gray.8" px={0} onClick={toggleMore}>
            {more ? "Hide: ask the site for more data" : "Ask the site for more data"}
          </Button>
          <Collapse in={more}>
            <Stack gap="sm" mt="sm">
              <Textarea label="What the committee needs" value={need} onChange={(e) => setNeed(e.currentTarget.value)} autosize minRows={2} />
              <div>
                <Button variant="default" disabled={!need.trim()} onClick={openAsk}>
                  Sign and send the request
                </Button>
              </div>
            </Stack>
          </Collapse>
          <SignDialog
            opened={asking}
            onClose={closeAsk}
            title="Ask the site for more data"
            signer={signer}
            action="Sign and send the request"
            meaning={<p>The site gets a query: {need}</p>}
            onSign={async (password) => {
              const r = await api<{ text: string }>(`/cases/${caseId}/committee/more-data`, { body: { password, text: need } });
              setNeed("");
              onDone(r.text, true);
            }}
          />
        </div>
      </Stack>
    </section>
  );
}
