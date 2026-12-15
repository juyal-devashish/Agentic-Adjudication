import { Alert, Button, Group, MultiSelect, Select, Stack, TextInput } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable } from "../components/DataTable";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api } from "../lib/api";
import type { TabProps } from "./CaseScreen";

type Option = { value: string; label: string };
type Choice = {
  required: number;
  chosen: Option[];
  eligible: Option[];
  excluded: { label: string; why: string }[];
  package_ready: boolean;
  can_assign: boolean;
};
type Data =
  | { started: false; choice: Choice | null }
  | {
      started: true;
      assigned_by: string | null;
      is_coordinator: boolean;
      round: number;
      passes: number;
      reviews: { slot: string; who: string; holder: string; signed: boolean }[];
      open_slots: string[];
      free: { value: string; label: string }[];
      token: string;
      closed: boolean;
    };

/** A case's reviews: the Data Manager chooses a first round's adjudicators and starts the
 * reviews (P-65); then who holds which and whether it is signed (never what anyone
 * answered). The Coordinator moves an open review and starts a re-adjudication. */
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
  const reload = () => {
    void qc.invalidateQueries({ queryKey: [caseId] });
    refresh();
  };
  if (!d.started) {
    if (!d.choice)
      return (
        <Empty>
          No review has been assigned on this case yet. The Data Manager assigns the adjudicators once the case is ready
          for adjudication.
        </Empty>
      );
    return (
      <>
        {message && (
          <Alert color={message.ok ? "green" : "red"} variant="light" mb="md" withCloseButton onClose={() => setMessage(null)}>
            {message.text}
          </Alert>
        )}
        <AssignByHand caseId={caseId} choice={d.choice} reload={reload} onMessage={setMessage} />
      </>
    );
  }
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
        <Alert color={message.ok ? "green" : "red"} variant="light" mb="md" withCloseButton onClose={() => setMessage(null)}>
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
        <Quiet>
          {d.assigned_by
            ? `Assigned by the ${d.assigned_by}. An adjudicator from the case's site is never assigned.`
            : "Assigned by round-robin, never to an adjudicator from the case's site."}
        </Quiet>
      </section>

      {d.is_coordinator && d.open_slots.length > 0 && (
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

      {d.is_coordinator && d.closed && (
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

/** The Data Manager chooses the adjudicators, can take one off again, and starts the reviews.
 * Nobody is told, and no adjudicator sees the case, until the reviews start. */
function AssignByHand({
  caseId,
  choice,
  reload,
  onMessage: setMessage,
}: {
  caseId: string;
  choice: Choice;
  reload: () => void;
  onMessage: (m: { ok: boolean; text: string } | null) => void;
}) {
  const [adding, setAdding] = useState<string[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const left = choice.required - choice.chosen.length;

  async function call(what: string, path: string, body?: unknown) {
    setBusy(what);
    try {
      const r = await api<{ text: string }>(`/cases/${caseId}/assignments/${path}`, { body: body ?? {} });
      setMessage({ ok: true, text: r.text });
      setAdding([]);
    } catch (e) {
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
      reload();
    }
  }

  return (
    <>
      <section>
        <h2>Assign adjudicators</h2>
        <p className="measure">
          {choice.can_assign
            ? `Choose ${choice.required} adjudicators for this case, then start the reviews. They are told, and see the case, only when the reviews start; until then you can take a choice off again.`
            : `Waiting for the Data Manager to choose ${choice.required} adjudicators and start the reviews.`}
        </p>
        <DataTable
          empty="No adjudicator chosen yet."
          rows={choice.chosen.map((c, i) => ({
            Review: `Adjudicator ${i + 1}`,
            Who: c.label,
            "": choice.can_assign ? (
              <Button
                size="xs"
                variant="subtle"
                color="red"
                loading={busy === c.value}
                onClick={() => call(c.value, "remove", { adjudicator: c.value })}
                aria-label={`Take ${c.label} off this case`}
              >
                Take off
              </Button>
            ) : (
              ""
            ),
          }))}
        />
        <p className="measure" aria-live="polite">
          {choice.chosen.length} of {choice.required} chosen.
        </p>
      </section>

      {choice.can_assign && left > 0 && (
        <section className="section">
          <h2>Choose</h2>
          {choice.eligible.length === 0 ? (
            <Empty>No other adjudicator may review this case.</Empty>
          ) : (
            <Group align="flex-end" gap="md">
              <MultiSelect
                label={left === 1 ? "Adjudicator" : `Adjudicators (up to ${left})`}
                data={choice.eligible}
                value={adding}
                onChange={setAdding}
                maxValues={left}
                placeholder={adding.length ? undefined : "Choose"}
                w={320}
                comboboxProps={{ withinPortal: true }}
              />
              <Button onClick={() => call("add", "add", { adjudicators: adding })} loading={busy === "add"} disabled={!adding.length}>
                Add
              </Button>
            </Group>
          )}
          {choice.excluded.length > 0 && (
            <Quiet>
              Not shown:{" "}
              {choice.excluded.map((x) => `${x.label} (${x.why})`).join(", ")}. An adjudicator never reviews a case from
              their own site.
            </Quiet>
          )}
        </section>
      )}

      {choice.can_assign && (
        <section className="section">
          <Button
            onClick={() => call("start", "start")}
            loading={busy === "start"}
            disabled={left !== 0 || !choice.package_ready}
          >
            Start the reviews
          </Button>
          <Quiet>
            {left !== 0
              ? `Choose ${left} more to start the reviews.`
              : choice.package_ready
                ? "Both adjudicators are notified and their independent, blinded reviews open."
                : "The case's adjudication package is still being prepared. This takes a few seconds."}
          </Quiet>
        </section>
      )}
    </>
  );
}
