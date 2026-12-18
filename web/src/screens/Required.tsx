import { Alert, Button, Group, Textarea } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable } from "../components/DataTable";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading } from "../components/states";
import { api } from "../lib/api";
import type { TabProps } from "./CaseScreen";

type Data = {
  checked: boolean;
  text?: string;
  required?: boolean;
  rules?: Record<string, string>[];
  can_decide?: boolean;
  decided?: { closed: boolean; by: string; when: string; reason: string } | null;
};

/** "Adjudication needed?": the study's rules are checked by code, and when they say a case
 * needs no adjudication the Safety Specialist decides (P-37, P-70). They sign that it closes,
 * reviewed but not adjudicated, or send it to adjudication anyway, with a reason. */
export function Required({ caseId, session, refresh }: TabProps) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [caseId, "required"], queryFn: () => api<Data>(`/cases/${caseId}/required`) });
  const [reason, setReason] = useState("");
  const [signing, { open, close }] = useDisclosure(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (q.isPending) return <Loading what="the decision" />;
  if (q.isError) return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  if (!d.checked) return <Empty>{d.text}</Empty>;

  function after(text: string) {
    setDone(text);
    setReason("");
    void qc.invalidateQueries({ queryKey: [caseId] });
    refresh();
  }

  async function sendOn() {
    setBusy(true);
    setError(null);
    try {
      after((await api<{ text: string }>(`/cases/${caseId}/required/send`, { body: { reason } })).text);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      {done && (
        <Alert color="green" variant="light" mb="md" withCloseButton onClose={() => setDone(null)}>
          {done}
        </Alert>
      )}
      <h2>Adjudication needed?</h2>
      <p className="measure">
        {d.required
          ? "The study's rules say this case needs adjudication. It goes on to its adjudicators."
          : "The study's rules say this case needs no adjudication. Code checked the rules; whether the case closes without adjudication is your decision."}
      </p>
      {(d.rules ?? []).length > 0 && <DataTable rows={d.rules ?? []} empty="" />}
      {d.decided && (
        <p className="measure">
          {d.decided.closed
            ? `${d.decided.by} signed on ${d.decided.when} that the case needs no adjudication. It is closed, reviewed but not adjudicated.`
            : `${d.decided.by} sent the case to adjudication on ${d.decided.when}.`}{" "}
          Reason: {d.decided.reason}
        </p>
      )}
      {d.can_decide && (
        <>
          <Textarea
            label="Reason"
            description="Recorded with your decision in the case's audit trail."
            value={reason}
            onChange={(e) => setReason(e.currentTarget.value)}
            autosize
            minRows={2}
            maw={640}
            mt="md"
          />
          {error && (
            <Alert color="red" variant="light" mt="sm">
              {error}
            </Alert>
          )}
          <Group mt="sm">
            <Button onClick={open} disabled={!reason.trim()}>
              Confirm no adjudication needed
            </Button>
            <Button variant="default" onClick={sendOn} loading={busy} disabled={!reason.trim()}>
              Send to adjudication
            </Button>
          </Group>
          <SignDialog
            opened={signing}
            onClose={close}
            title="Confirm no adjudication needed"
            signer={session.person.name}
            action="Sign and close the case"
            meaning={
              <p>
                You confirm that this case needs no adjudication. It closes, reviewed but not adjudicated, and no
                adjudicator sees it. Reason: {reason}
              </p>
            }
            onSign={async (password) => {
              after(
                (
                  await api<{ text: string }>(`/cases/${caseId}/required/confirm`, {
                    body: { password, reason },
                  })
                ).text,
              );
            }}
          />
        </>
      )}
    </section>
  );
}
