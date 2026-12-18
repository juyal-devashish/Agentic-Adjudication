import {
  Alert,
  Button,
  Collapse,
  Grid,
  Group,
  MultiSelect,
  Pagination,
  Radio,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
} from "@mantine/core";
import { useDisclosure, useMediaQuery } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { AeFieldInput, type AeFormBody, type Value } from "../components/AeFields";
import { DataTable } from "../components/DataTable";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading, Quiet, StatusWord } from "../components/states";
import { api, type Ink } from "../lib/api";
import type { TabProps } from "./CaseScreen";

type Field = {
  label: string;
  edc: string;
  documents: string;
  word: string;
  ink: Ink;
  reason: string;
  evidence: { file: string; page: number; quote: string }[];
  problems: string[];
};
type Suggestion = {
  ok: boolean;
  label: string;
  note: string;
  summary: string;
  documents?: { word: string; ink: Ink; required: string[]; detail: string; would_help: { label: string; reason: string }[] };
  fields: Field[];
};
type Review = {
  round: number;
  narrative: string;
  start_note: string;
  rules: string;
  options: ("pass" | "query")[];
  blocked: boolean;
  suggested_query: boolean;
  preselect: "pass" | "query" | null;
  query_codes: string[];
  query_text: string;
  query_draft_at: string | null;
  codes: { value: string; label: string }[];
  meaning: string;
};
type Narrative =
  | { kind: "signed"; note: string; edited: boolean; text: string }
  | { kind: "review"; note: string; rules: string; text: string }
  | { kind: "kept"; text: string }
  | { kind: "none" };
type QC = {
  round: { number: number; at: string } | null;
  checks?: { label: string; result: string; details: string }[];
  suggestion?: Suggestion | null;
  proposals?: Record<string, string>[];
  proposal?: { words: string; ink: Ink } | null;
  reasons?: string[];
  passed?: { signer: string; at: string; note: string }[];
  documents: { index: number; name: string; sheet: boolean; pages: number }[];
  queries: { at: string; by: string; reasons: string; text: string; answered: string | null }[];
  dossier: { version: number; contents: string; pages: number; sha256: string } | null;
  review: Review | null;
  narrative: Narrative | null;
  // the study's safety assessment form, filled under the same signature (P-70)
  assessment: { form_id: string; version: number; form: AeFormBody } | null;
  assessed: { at: string; by: string; answers: Record<string, Value> } | null;
};
type Sheets = { sheets: { title: string; hidden: boolean; head: string[]; rows: string[][] }[] };

const RESULT_INK: Record<string, Ink> = { Passed: "good", Failed: "bad", "Not sure": "wait" };

/** Pages a narrative cites, as "[dossier p. 6]", in order of first mention. */
function citedPages(text: string): number[] {
  const seen: number[] = [];
  for (const m of text.matchAll(/dossier p\.\s*(\d+)/g)) {
    const n = Number(m[1]);
    if (!seen.includes(n)) seen.push(n);
  }
  return seen.sort((a, b) => a - b);
}

/** Flow 2: the Safety Specialist's one review stop. The checks, the AI Suggestion, the
 * dossier and the narrative draft are ready; one signature passes the QC with the narrative
 * as edited, or sends a Site Query (P-39, ADR 0001). */
export function QualityCheck({ caseId, session, refresh }: TabProps) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: [caseId, "qc"], queryFn: () => api<QC>(`/cases/${caseId}/qc`) });
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const reload = () => {
    void qc.invalidateQueries({ queryKey: [caseId] });
    refresh();
  };

  if (q.isPending) return <Loading what="the quality check" />;
  if (q.isError) return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  const signer = session.person.name;

  return (
    <>
      {message && (
        <Alert color={message.ok ? "green" : "red"} variant="light" mb="md" withCloseButton onClose={() => setMessage(null)}>
          {message.text}
        </Alert>
      )}

      <section>
        <h2>Checks</h2>
        {!d.round ? (
          <Empty>The quality check starts automatically once the site has signed and submitted.</Empty>
        ) : (
          <Checks d={d} />
        )}
        {d.queries.map((x) => (
          <Alert key={x.at} color={x.answered ? "gray" : "yellow"} variant="light" mt="sm">
            Query sent {x.at} by {x.by}: {x.reasons}. {x.text}
            {x.answered && ` Answered by the site, ${x.answered}.`}
          </Alert>
        ))}
      </section>

      {d.round && d.suggestion && (
        <section className="section">
          <h2>AI Suggestion</h2>
          <SuggestionView sg={d.suggestion} />
        </section>
      )}
      {d.round && d.proposals && d.proposals.length > 0 && (
        <section className="section">
          <h2>What the AI proposed</h2>
          <DataTable rows={d.proposals} empty="" />
        </section>
      )}

      {d.review ? (
        <ReviewStop
          key={d.review.round}
          caseId={caseId}
          d={d}
          review={d.review}
          signer={signer}
          onDone={(text) => {
            setMessage({ ok: true, text });
            reload();
          }}
        />
      ) : (
        <>
          {d.dossier && (
            <section className="section">
              <h2>Dossier</h2>
              <DossierNote d={d} />
              <div style={{ maxWidth: 720 }}>
                <DossierViewer caseId={caseId} pages={d.dossier.pages} />
              </div>
            </section>
          )}
          <NarrativeView
            caseId={caseId}
            n={d.narrative ?? { kind: "none" }}
            signer={signer}
            onDone={(text) => {
              setMessage({ ok: true, text });
              reload();
            }}
          />
        </>
      )}

      {d.documents.length > 0 && <Submitted caseId={caseId} docs={d.documents} />}
    </>
  );
}

function Checks({ d }: { d: QC }) {
  const checks = d.checks ?? [];
  const failed = checks.filter((c) => c.result === "Failed").length;
  const unsure = checks.filter((c) => c.result === "Not sure").length;
  return (
    <>
      <p className="measure">
        Round {d.round!.number}, {d.round!.at}.{" "}
        {failed || unsure ? (
          <>
            {checks.length} checks:{" "}
            {failed > 0 && <span className="status bad">{failed} failed</span>}
            {failed > 0 && unsure > 0 && ", "}
            {unsure > 0 && <span className="status wait">{unsure} not sure</span>}
          </>
        ) : (
          <span className="status good">All {checks.length} checks passed</span>
        )}
      </p>
      <DataTable
        empty=""
        rows={checks.map((c) => ({
          Check: c.label,
          Result: <StatusWord word={c.result} ink={RESULT_INK[c.result]} />,
          Details: c.details,
        }))}
      />
      {d.proposal && (
        <div className="next" style={{ marginTop: 20 }}>
          <span>
            Suggested outcome: <StatusWord word={d.proposal.words} ink={d.proposal.ink} />
            <span className="quiet" style={{ fontWeight: 400 }}>
              {" "}
              Worked out by code from the checks and the AI Suggestion. You decide.
            </span>
          </span>
        </div>
      )}
      {d.reasons && d.reasons.length > 0 && (
        <ul className="measure">
          {d.reasons.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      )}
      {d.passed?.map((p) => (
        <Alert key={p.at} color="green" variant="light" mt="sm">
          Passed and signed by {p.signer}, {p.at}.{p.note && ` Note: ${p.note}`}
        </Alert>
      ))}
    </>
  );
}

/** The AI's reason, the quotes code verified, and any it did not use. */
function Why({ f }: { f: Field }) {
  return (
    <>
      <div>{f.reason}</div>
      {f.evidence.map((c, i) => (
        <div key={i} className="quiet">
          {c.file} p. {c.page}: “{c.quote}”
        </div>
      ))}
      {f.problems.length > 0 && <div className="quiet">Not used: {f.problems.join("; ")}</div>}
    </>
  );
}

function SuggestionView({ sg }: { sg: Suggestion }) {
  const narrow = useMediaQuery("(max-width: 48em)");
  return (
    <>
      {sg.ok ? (
        <>
          <Quiet>
            Prepared by {sg.label}. Code checked every quote against its page; a finding it could not verify, or one the AI
            was unsure of, shows as Not sure.
          </Quiet>
          {sg.summary && <p className="measure">{sg.summary}</p>}
        </>
      ) : (
        <p className="measure">
          No AI Suggestion this round ({sg.note}). Review the checks and the documents yourself.
        </p>
      )}
      {sg.documents && (
        <>
          <p className="measure">
            <strong>Documents</strong>: <StatusWord word={sg.documents.word} ink={sg.documents.ink} />. Required for this
            event: {sg.documents.required.join(", ")}.{sg.documents.detail && ` ${sg.documents.detail}.`}
          </p>
          {sg.documents.would_help.length > 0 && (
            <>
              <p>Would also help (advice, not required):</p>
              <ul className="measure">
                {sg.documents.would_help.map((w) => (
                  <li key={w.label}>
                    {w.label}: {w.reason}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {sg.fields.length > 0 && (
        <>
          <h3>Match with the EDC</h3>
          {narrow ? (
            <div>
              {sg.fields.map((f) => (
                <div key={f.label} className="task" style={{ display: "block" }}>
                  <div>
                    <strong>{f.label}</strong>: <StatusWord word={f.word} ink={f.ink} />
                  </div>
                  <div className="quiet">EDC: {f.edc}</div>
                  <div className="quiet">Documents: {f.documents}</div>
                  <Why f={f} />
                </div>
              ))}
            </div>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Field</th>
                    <th>EDC</th>
                    <th>Documents</th>
                    <th>Result</th>
                    <th>Why</th>
                  </tr>
                </thead>
                <tbody>
                  {sg.fields.map((f) => (
                    <tr key={f.label}>
                      <td>
                        <strong>{f.label}</strong>
                      </td>
                      <td>{f.edc}</td>
                      <td>{f.documents}</td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        <StatusWord word={f.word} ink={f.ink} />
                      </td>
                      <td style={{ minWidth: 280 }}>
                        <Why f={f} />
                      </td>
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

function DossierNote({ d }: { d: QC }) {
  return (
    <p className="measure">
      Version {d.dossier!.version}, built for this quality check: cover, EDC summary, then {d.dossier!.contents}. Every
      page carries the subject ID and case number. A signed pass fixes this version for the adjudicators.
    </p>
  );
}

function DossierViewer({ caseId, pages, cited = [], page, onPage }: {
  caseId: string;
  pages: number;
  cited?: number[];
  page?: number;
  onPage?: (n: number) => void;
}) {
  const [own, setOwn] = useState(1);
  const n = page ?? own;
  const go = onPage ?? setOwn;
  return (
    <Stack gap="xs">
      {cited.length > 0 && (
        <Group gap={6}>
          <Text size="sm" c="gray.6">
            Pages the narrative cites:
          </Text>
          {cited.map((p) => (
            <Button key={p} size="compact-xs" variant={p === n ? "filled" : "default"} onClick={() => go(p)}>
              p. {p}
            </Button>
          ))}
        </Group>
      )}
      <div className="page-view">
        <img src={`/api/cases/${caseId}/qc/dossier/page/${n}`} alt={`Dossier page ${n}`} />
      </div>
      <Group justify="space-between">
        <Pagination total={pages} value={n} onChange={go} size="sm" />
        <Text size="sm" c="gray.6">
          Dossier page {n} of {pages}
        </Text>
      </Group>
    </Stack>
  );
}

function ReviewStop({ caseId, d, review, signer, onDone }: {
  caseId: string;
  d: QC;
  review: Review;
  signer: string;
  onDone: (text: string) => void;
}) {
  const [text, setText] = useState(review.narrative);
  const saved = useRef(review.narrative.trim());
  const [savedNote, setSavedNote] = useState<string | null>(null);
  const [decision, setDecision] = useState<string | null>(review.preselect);
  const [reason, setReason] = useState("");
  const [answers, setAnswers] = useState<Record<string, Value>>({});
  const assessmentFields = d.assessment ? d.assessment.form.sections.flatMap((s) => s.fields) : [];
  const assessmentMissing = assessmentFields.some((f) => {
    const v = answers[f.id];
    return f.required && (v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0));
  });
  const [codes, setCodes] = useState<string[]>(review.query_codes);
  const [qtext, setQtext] = useState(review.query_text);
  const [error, setError] = useState<string | null>(null);
  const [signing, { open, close }] = useDisclosure(false);
  const [page, setPage] = useState(1);
  const cited = citedPages(text);

  useEffect(() => {
    if (cited.length && page === 1 && !cited.includes(1)) setPage(cited[0]);
    // only on first render: later the reader chooses the page
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function saveNarrative() {
    if (!text.trim() || text.trim() === saved.current) return;
    try {
      await api(`/cases/${caseId}/qc/narrative-draft`, { body: { text } });
      saved.current = text.trim();
      setSavedNote("Your edit is saved, unsigned.");
    } catch (e) {
      setSavedNote(`Not saved: ${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function saveQuery() {
    setError(null);
    try {
      const r = await api<{ text: string }>(`/cases/${caseId}/qc/query-draft`, { body: { codes, text: qtext } });
      setSavedNote(r.text);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  const needReason = decision === "pass" && review.suggested_query && !reason.trim();
  const queryIncomplete = decision === "query" && (codes.length === 0 || !qtext.trim());
  const isPass = decision === "pass";

  return (
    <>
      <section className="section">
        <h2>Narrative</h2>
        <p className="measure">{review.start_note}</p>
        <Grid gutter="xl">
          <Grid.Col span={{ base: 12, md: 6 }}>
            <Textarea
              label="Narrative"
              description={review.rules}
              value={text}
              onChange={(e) => setText(e.currentTarget.value)}
              onBlur={saveNarrative}
              autosize
              minRows={14}
              styles={{ input: { fontSize: "0.9375rem", lineHeight: 1.55 } }}
            />
            <Quiet>
              {savedNote ?? "Your edits are saved, unsigned, each time you click outside the box, and kept if you send a query."}
            </Quiet>
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 6 }}>
            {d.dossier ? (
              <>
                <Text size="sm" fw={600} mb={4}>
                  Check it against the dossier
                </Text>
                <DossierViewer caseId={caseId} pages={d.dossier.pages} cited={cited} page={page} onPage={setPage} />
                <Quiet>
                  Version {d.dossier.version}: cover, EDC summary, then {d.dossier.contents}.
                </Quiet>
              </>
            ) : (
              <Empty>The dossier is not built yet.</Empty>
            )}
          </Grid.Col>
        </Grid>
      </section>

      <section className="section">
        <h2>Your decision</h2>
        {review.blocked && <p className="measure">A check failed, so this round can only end in a query to the site.</p>}
        {review.query_draft_at && (
          <Quiet>The Site Query below starts from your unsigned draft, {review.query_draft_at}.</Quiet>
        )}
        <Radio.Group value={decision} onChange={setDecision} aria-label="Your decision">
          <Stack gap="sm" mt="xs">
            {review.options.includes("pass") && (
              <Radio
                value="pass"
                label="Pass: the documents are complete and fit for adjudication; sign the narrative above with it"
              />
            )}
            <Radio value="query" label="Send a query to the site" />
          </Stack>
        </Radio.Group>
        {decision === null && <p>Choose pass or query to sign.</p>}
        {decision !== null && (
          <Stack gap="md" mt="lg" className="measure">
            {isPass ? (
              <>
                {d.assessment && (
                  <div>
                    <h3 className="subhead">{d.assessment.form.title || "Safety assessment"}</h3>
                    <Quiet>Signed with the pass and the narrative (version {d.assessment.version} of the study's form).</Quiet>
                    {d.assessment.form.sections.map((sec) => (
                      <div key={sec.title} className="qa-list">
                        {sec.fields.map((f) => (
                          <AeFieldInput key={f.id} field={f} value={answers[f.id] ?? null} onChange={(v) => setAnswers({ ...answers, [f.id]: v })} />
                        ))}
                      </div>
                    ))}
                  </div>
                )}
                <TextInput
                  label={review.suggested_query ? "Why you pass despite the suggested query (required)" : "Note for the audit trail (optional)"}
                  value={reason}
                  onChange={(e) => setReason(e.currentTarget.value)}
                />
              </>
            ) : (
              <>
                <MultiSelect label="Query reasons" data={review.codes} value={codes} onChange={setCodes} placeholder="Choose at least one" />
                <Textarea
                  label="Message to the site"
                  value={qtext}
                  onChange={(e) => setQtext(e.currentTarget.value)}
                  autosize
                  minRows={3}
                />
              </>
            )}
            {error && (
              <Alert color="red" variant="light">
                {error}
              </Alert>
            )}
            <Group>
              <Button onClick={open} disabled={needReason || queryIncomplete || (isPass && assessmentMissing)}>
                {isPass ? "Sign the pass and the narrative" : "Sign the query"}
              </Button>
              {!isPass && (
                <Button variant="default" onClick={saveQuery} disabled={codes.length === 0 && !qtext.trim()}>
                  Save the query as a draft
                </Button>
              )}
            </Group>
          </Stack>
        )}
        <SignDialog
          opened={signing}
          onClose={close}
          title={isPass ? "Sign the pass and the narrative" : "Sign the query"}
          signer={signer}
          action={isPass ? "Sign the pass and the narrative" : "Sign the query"}
          meaning={
            isPass ? (
              <p>
                One signature covers both: the documents are complete and fit for adjudication, and the narrative above, as
                you edited it, is a factual summary for the adjudicators. The dossier version {d.dossier?.version} is fixed
                for them.{d.assessment ? " It also covers your safety assessment as filled in above." : ""}
              </p>
            ) : (
              <p>
                The quality check fails and this query goes to the site: {codes.map((c) => review.codes.find((x) => x.value === c)?.label.toLowerCase()).join(", ")}.
                Nothing reaches the site without this signature.
              </p>
            )
          }
          onSign={async (password) => {
            if (isPass) {
              await api(`/cases/${caseId}/qc/pass`, { body: { password, narrative: text, reason: reason || null, assessment: d.assessment ? answers : null } });
              onDone("Quality check passed and narrative signed.");
            } else {
              await api(`/cases/${caseId}/qc/query`, { body: { password, codes, text: qtext } });
              onDone("Query sent to the site.");
            }
          }}
        />
      </section>
    </>
  );
}

function NarrativeView({ caseId, n, signer, onDone }: {
  caseId: string;
  n: Narrative;
  signer: string;
  onDone: (text: string) => void;
}) {
  const [text, setText] = useState(n.kind === "review" ? n.text : "");
  const [signing, { open, close }] = useDisclosure(false);
  return (
    <section className="section">
      <h2>Narrative</h2>
      {n.kind === "none" && <p>The narrative is drafted with the quality check, before the review.</p>}
      {n.kind === "signed" && (
        <>
          <p className="measure">
            <span className="signed">{n.note}</span> This version is frozen for the adjudicators.
          </p>
          {n.edited && <Quiet>Edited from the draft; the case record shows what changed.</Quiet>}
          <div className="doc-text" aria-label="Narrative">
            {n.text}
          </div>
        </>
      )}
      {n.kind === "kept" && (
        <>
          <p className="measure">The site is answering the query. When the case comes back, the next round starts from this narrative:</p>
          <div className="doc-text" aria-label="Narrative kept for the next round">
            {n.text}
          </div>
        </>
      )}
      {n.kind === "review" && (
        <Stack gap="md">
          <p className="measure">{n.note}</p>
          <Textarea label="Narrative" description={n.rules} value={text} onChange={(e) => setText(e.currentTarget.value)} autosize minRows={12} />
          <div>
            <Button onClick={open}>Sign the narrative</Button>
          </div>
          <SignDialog
            opened={signing}
            onClose={close}
            title="Sign the narrative"
            signer={signer}
            action="Sign the narrative"
            meaning={<p>You approve the narrative as a factual summary for the adjudicators.</p>}
            onSign={async (password) => {
              await api(`/cases/${caseId}/qc/narrative`, { body: { password, text } });
              onDone("Narrative signed.");
            }}
          />
        </Stack>
      )}
    </section>
  );
}

function Submitted({ caseId, docs }: { caseId: string; docs: QC["documents"] }) {
  const [opened, { toggle }] = useDisclosure(false);
  const [index, setIndex] = useState(0);
  const [page, setPage] = useState(1);
  const doc = docs[index];
  const sheets = useQuery({
    queryKey: [caseId, "qc-sheets", index],
    queryFn: () => api<Sheets>(`/cases/${caseId}/qc/documents/${index}/sheets`),
    enabled: opened && doc.sheet,
  });
  return (
    <section className="section">
      <h2>Documents as submitted</h2>
      <p className="measure">The redacted files the site signed. The dossier above is built from them.</p>
      <Button variant="default" onClick={toggle}>
        {opened ? "Hide the documents" : "Show the documents"}
      </Button>
      <Collapse in={opened}>
        <Stack gap="sm" mt="md">
          <Select
            label="Document"
            data={docs.map((x) => ({ value: String(x.index), label: x.name }))}
            value={String(index)}
            onChange={(v) => {
              setIndex(Number(v));
              setPage(1);
            }}
            allowDeselect={false}
            w={340}
          />
          {doc.sheet ? (
            sheets.data?.sheets.map((s) => (
              <div key={s.title}>
                <Quiet>
                  Sheet {s.title}
                  {s.hidden ? " (hidden in the original)" : ""}
                </Quiet>
                <DataTable empty="This sheet is empty." rows={s.rows.map((r) => Object.fromEntries(s.head.map((h, i) => [h, r[i]])))} />
              </div>
            ))
          ) : (
            <div style={{ maxWidth: 720 }}>
              <div className="page-view">
                <img src={`/api/cases/${caseId}/qc/documents/${index}/page/${page}`} alt={`${doc.name}, page ${page}, as submitted`} />
              </div>
              {doc.pages > 1 && <Pagination total={doc.pages} value={page} onChange={setPage} size="sm" mt="sm" />}
            </div>
          )}
        </Stack>
      </Collapse>
    </section>
  );
}
