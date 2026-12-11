import { Alert, Button, Group, Select, Stack, TextInput } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable } from "../components/DataTable";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api } from "../lib/api";
import type { TabProps } from "./CaseScreen";

type Data =
  | { started: false }
  | {
      started: true;
      round: number;
      passes: number;
      reviews: { slot: string; who: string; holder: string; signed: boolean }[];
      open_slots: string[];
      free: { value: string; label: string }[];
      token: string;
      closed: boolean;
    };

/** The Coordinator's view of a case's reviews: who holds which, whether it is signed (never
 * what anyone answered), moving an open review, and starting a re-adjudication. */
export function Assignments({ caseId, session, refresh }: TabProps) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [caseId, "assignments"], queryFn: () => api<Data>(`/cases/${caseId}/assignments`) });
  const [slot, setSlot] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [signing, { open: openSign, close: closeSign }] = useDisclosure(false);

  if (q.isPending) return <Loading what="the assignments" />;
  if (q.isError) return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  if (!d.started)
    return (
      <Empty>
        No review has been assigned on this case yet. Reviews are assigned automatically, by round-robin, never to an
        adjudicator from the case's site, as soon as the case is ready for adjudication.
      </Empty>
    );
  const reload = () => {
    void qc.invalidateQueries({ queryKey: [caseId] });
    refresh();
  };
  const chosen = slot ?? d.open_slots[0] ?? null;

  async function reassign() {
    if (!chosen || !to) return;
    setBusy(true);
    try {
      const holder = d.started ? d.reviews.find((r) => r.slot === chosen)?.holder : undefined;
      const r = await api<{ text: string }>(`/cases/${caseId}/assignments/reassign`, {
        body: { slot: chosen, to, reason, expected_from: holder, token: d.started ? d.token : "" },
      });
      setMessage({ ok: true, text: r.text });
      setTo(null);
      setReason("");
      reload();
    } catch (e) {
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
      reload();
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {message && (
        <Alert color={message.ok ? "stamp" : "red"} variant="light" mb="md" withCloseButton onClose={() => setMessage(null)}>
          {message.text}
        </Alert>
      )}
      <section>
        <h2>
          Round {d.round}
          {d.passes > 1 ? `, review ${d.passes}` : ""}
        </h2>
        <DataTable
          empty=""
          rows={d.reviews.map((r) => ({
            Review: `Adjudicator ${r.slot}`,
            Who: r.who,
            Status: r.signed ? <span className="status good">Signed</span> : "Open",
          }))}
        />
        <Quiet>Reviews are assigned by round-robin, never to an adjudicator from the case's site.</Quiet>
      </section>

      {d.open_slots.length > 0 && (
        <section className="section">
          <h2>Reassign an open review</h2>
          {d.free.length === 0 ? (
            <Empty>Every eligible adjudicator already holds a review on this case.</Empty>
          ) : (
            <Stack gap="md" className="measure">
              <Group align="flex-end" gap="md">
                <Select
                  label="Review"
                  data={d.open_slots.map((s) => ({ value: s, label: `Adjudicator ${s}` }))}
                  value={chosen}
                  onChange={setSlot}
                  allowDeselect={false}
                  w={200}
                />
                <Select label="To" data={d.free} value={to} onChange={setTo} placeholder="Choose" w={260} />
              </Group>
              <TextInput label="Reason" withAsterisk value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
              <div>
                <Button onClick={reassign} loading={busy} disabled={!to || !reason.trim()}>
                  Reassign
                </Button>
              </div>
              <Quiet>The new adjudicator starts from an empty form: an unsigned draft is never passed on.</Quiet>
            </Stack>
          )}
        </section>
      )}

      {d.closed && (
        <section className="section">
          <h2>Re-adjudicate</h2>
          <p className="measure">
            Starts round {d.round + 1} with the same adjudicators. Nothing from earlier rounds changes; the current
            outcome becomes superseded, and the new export is marked as a correction.
          </p>
          <Stack gap="md" className="measure">
            <TextInput label="Reason" withAsterisk value={why} onChange={(e) => setWhy(e.currentTarget.value)} />
            <div>
              <Button onClick={openSign} disabled={!why.trim()}>
                Sign and start re-adjudication
              </Button>
            </div>
          </Stack>
          <SignDialog
            opened={signing}
            onClose={closeSign}
            title="Start re-adjudication"
            signer={session.person.name}
            action="Sign and start re-adjudication"
            meaning={
              <p>
                Round {d.round + 1} starts for this closed case. Reason: {why}
              </p>
            }
            onSign={async (password) => {
              await api(`/cases/${caseId}/readjudicate`, { body: { password, reason: why } });
              setMessage({ ok: true, text: "Re-adjudication started." });
              setWhy("");
              reload();
            }}
          />
        </section>
      )}
    </>
  );
}
