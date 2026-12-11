import { Alert, Button, Collapse, FileInput, Grid, Group, Select, Stack, Textarea, TextInput, Title } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { DataTable } from "../components/DataTable";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api, type Session } from "../lib/api";
import { plural } from "../lib/words";

type Page = {
  waiting: string[];
  reports: string[];
  flagged: Record<string, string>[];
  not_a_case: number;
};
type Message = { ok: boolean; text: string };
type Report = {
  summary: string;
  errors: Record<string, string | number>[];
  outcomes: { index: number; Subject: string; AE: string; Result: string; Case: string; Flags: string }[];
};
type Rule = { passed: boolean; label: string; kind?: string; field?: string; value?: string; children?: Rule[] };
type Why = { title: string; eligible: boolean | null; rules: Rule[] };
type Field = {
  key: string;
  label: string;
  required: boolean;
  kind: "date" | "choice" | "text";
  choices: { value: string; label: string }[];
  default: string;
};

function Rules({ rules }: { rules: Rule[] }) {
  return (
    <ul className="measure">
      {rules.map((r, i) => (
        <li key={i}>
          <span className={`status ${r.passed ? "good" : "bad"}`}>{r.passed ? "Met" : "Not met"}</span>: {r.label}{" "}
          <span className="quiet">{r.kind ? `(${r.kind})` : `(${r.field}: ${r.value})`}</span>
          {r.children && <Rules rules={r.children} />}
        </li>
      ))}
    </ul>
  );
}

function Messages({ list }: { list: Message[] }) {
  return (
    <>
      {list.map((m, i) => (
        <Alert key={i} color={m.ok ? "stamp" : "red"} variant="light" mt="sm">
          {m.text}
        </Alert>
      ))}
    </>
  );
}

/** The data manager's AE import: pull from the EDC, import a file, see why each record did
 * or did not become a case, enter an AE by hand, and the cases to check. */
export function Import({ session }: { session: Session }) {
  const qc = useQueryClient();
  const page = useQuery({ queryKey: ["import"], queryFn: () => api<Page>("/import"), refetchInterval: 15_000 });
  const [messages, setMessages] = useState<Record<string, Message[]>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<string | null>(null);
  const [row, setRow] = useState<number | null>(null);

  if (session.person.role !== "data_manager")
    return <Empty>Importing AE records is the data manager's step.</Empty>;

  async function run(section: string, fn: () => Promise<{ messages: Message[] }>) {
    setBusy(section);
    try {
      const r = await fn();
      setMessages({ [section]: r.messages });
      setReport(null);
      setRow(null);
    } catch (e) {
      setMessages({ [section]: [{ ok: false, text: e instanceof Error ? e.message : String(e) }] });
    } finally {
      setBusy(null);
      void qc.invalidateQueries();
    }
  }

  const chosen = report ?? page.data?.reports[0] ?? null;
  return (
    <>
      <Title order={1} className="page-title">
        AE import
      </Title>
      <p className="lede">
        Adverse events from the EDC become adjudication cases only when they meet the study's rules. Every record gets
        an explanation, whether or not it becomes a case.
      </p>
      {page.isPending && <Loading what="the import queue" />}
      {page.isError && <ErrorNote error={page.error} retry={() => page.refetch()} />}

      <section>
        <h2>Pull from the EDC</h2>
        <p className="measure">
          Fetch the study's AE records and import them in one step. Records already imported and unchanged are skipped.
        </p>
        <Button
          variant={page.data?.waiting.length ? "default" : "filled"}
          loading={busy === "pull"}
          onClick={() => run("pull", () => api("/import/pull", { method: "POST" }))}>
          Pull AE records now
        </Button>
        <Quiet>Demo stand-in: this reads the mock EDC's AE table. There is no live EDC connection.</Quiet>
        <Messages list={messages.pull ?? []} />
      </section>

      <section className="section">
        <h2>Import a file</h2>
        <Group align="flex-end">
          <FileInput
            label="AE export from the EDC (CSV or XLSX)"
            placeholder="Choose a file"
            accept=".csv,.xlsx"
            value={file}
            onChange={setFile}
            w={340}
            clearable
          />
          <Button
            variant="default"
            disabled={!file}
            loading={busy === "file"}
            onClick={() => {
              const form = new FormData();
              form.append("file", file!);
              void run("file", () => api("/import/file", { form })).then(() => setFile(null));
            }}
          >
            Import file
          </Button>
        </Group>
        <Messages list={messages.file ?? []} />
        {page.data && page.data.waiting.length > 0 && (
          <Group mt="md" gap="md">
            <span className="measure">
              {plural(page.data.waiting.length, "file")} waiting in the import queue: {page.data.waiting.join(", ")}. They
              are imported automatically every few minutes.
            </span>
            <Button loading={busy === "queue"} onClick={() => run("queue", () => api("/import/queued", { method: "POST" }))}>
              Import queued files
            </Button>
          </Group>
        )}
        <Messages list={messages.queue ?? []} />
      </section>

      <section className="section">
        <h2>Import results</h2>
        {page.data && page.data.reports.length === 0 && (
          <Empty>Nothing has been imported yet. Pull from the EDC or import the EDC's AE export above.</Empty>
        )}
        {chosen && page.data && (
          <>
            <Select
              label="File"
              data={page.data.reports}
              value={chosen}
              onChange={(v) => {
                setReport(v);
                setRow(null);
              }}
              allowDeselect={false}
              w={340}
              mb="md"
            />
            <ReportView name={chosen} row={row} onRow={setRow} />
          </>
        )}
        {page.data && page.data.not_a_case > 0 && (
          <Quiet>{plural(page.data.not_a_case, "record is", "records are")} not eligible and not a case.</Quiet>
        )}
      </section>

      <ManualEntry />

      <section className="section">
        <h2>Cases to check</h2>
        {page.data && page.data.flagged.length === 0 && <Empty>No case needs checking.</Empty>}
        {page.data && page.data.flagged.length > 0 && (
          <>
            <p className="measure">
              These cases changed in the EDC after they were created, or may duplicate another case. Nothing is withdrawn
              or merged automatically.
            </p>
            <DataTable
              empty=""
              rows={page.data.flagged.map((f) => ({ ...f, Case: <Link to={`/cases/${f.Case}/record`}>{f.Case}</Link> }))}
            />
          </>
        )}
      </section>
    </>
  );
}

function ReportView({ name, row, onRow }: { name: string; row: number | null; onRow: (i: number) => void }) {
  const rep = useQuery({ queryKey: ["import", name], queryFn: () => api<Report>(`/import/reports/${encodeURIComponent(name)}`) });
  const why = useQuery({
    queryKey: ["import", name, "why", row],
    queryFn: () => api<Why>(`/import/reports/${encodeURIComponent(name)}/why/${row}`),
    enabled: row !== null,
  });
  if (rep.isPending) return <Loading what="the import report" />;
  if (rep.isError) return <ErrorNote error={rep.error} />;
  const flags = rep.data.outcomes.some((o) => o.Flags);
  return (
    <>
      <p className="measure">{rep.data.summary}</p>
      {rep.data.errors.length > 0 && <DataTable rows={rep.data.errors} empty="" />}
      {rep.data.outcomes.length > 0 && (
        <Grid gutter="xl" mt="sm">
          <Grid.Col span={{ base: 12, md: 7 }}>
            <div style={{ overflowX: "auto" }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Subject</th>
                    <th>AE</th>
                    <th>Result</th>
                    <th>Case</th>
                    {flags && <th>Flags</th>}
                  </tr>
                </thead>
                <tbody>
                  {rep.data.outcomes.map((o) => (
                    <tr
                      key={o.index}
                      className="link-row"
                      onClick={() => onRow(o.index)}
                      aria-selected={row === o.index}
                      style={row === o.index ? { background: "var(--form)" } : undefined}
                    >
                      <td>{o.Subject}</td>
                      <td>{o.AE}</td>
                      <td>{o.Result}</td>
                      <td>{o.Case ? <Link to={`/cases/${o.Case}`} onClick={(e) => e.stopPropagation()}>{o.Case}</Link> : ""}</td>
                      {flags && <td className="status bad">{o.Flags}</td>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 5 }}>
            {row === null && <Quiet>Select a row to see why that record did or did not become a case.</Quiet>}
            {why.data && (
              <>
                <h3 style={{ marginTop: 0 }}>Why: {why.data.title}</h3>
                {why.data.eligible === null ? (
                  <p>No rule explanation is stored for this record.</p>
                ) : (
                  <>
                    <p>This record {why.data.eligible ? "meets" : "does not meet"} the study's rules for adjudication.</p>
                    <Rules rules={why.data.rules} />
                  </>
                )}
              </>
            )}
          </Grid.Col>
        </Grid>
      )}
    </>
  );
}

function ManualEntry() {
  const qc = useQueryClient();
  const [opened, { toggle }] = useDisclosure(false);
  const form = useQuery({
    queryKey: ["import", "form"],
    queryFn: () => api<{ study: string; fields: Field[] }>("/import/form"),
    enabled: opened,
  });
  const [values, setValues] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const [result, setResult] = useState<Message | null>(null);
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      const all = Object.fromEntries((form.data?.fields ?? []).map((f) => [f.key, values[f.key] ?? f.default]));
      const r = await api<{ text: string }>("/import/manual", { body: { values: all, reason } });
      setResult({ ok: true, text: r.text });
      setValues({});
      setReason("");
      void qc.invalidateQueries();
    } catch (e) {
      setResult({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="section">
      <h2>Enter an AE by hand</h2>
      <p className="measure">
        Use this when the EDC entry is not available yet. The record goes through the same rules and is marked as entered
        by hand.
      </p>
      <Button variant="default" onClick={toggle}>
        {opened ? "Close the form" : "Open the form"}
      </Button>
      <Collapse in={opened}>
        {form.data && (
          <Stack mt="md" gap="md">
            <Grid>
              {form.data.fields.map((f) => {
                const label = f.label + (f.required ? " *" : "");
                const value = values[f.key] ?? f.default;
                const set = (v: string | null) => setValues({ ...values, [f.key]: v ?? "" });
                return (
                  <Grid.Col span={{ base: 12, sm: 6, md: 4 }} key={f.key}>
                    {f.kind === "choice" ? (
                      <Select label={label} data={f.choices} value={value || null} onChange={set} placeholder="Choose" clearable />
                    ) : (
                      <TextInput
                        label={label}
                        type={f.kind === "date" ? "date" : "text"}
                        value={value}
                        onChange={(e) => set(e.currentTarget.value)}
                      />
                    )}
                  </Grid.Col>
                );
              })}
            </Grid>
            <Quiet>Study {form.data.study}. Fields marked * are required.</Quiet>
            <Textarea label="Why it is entered by hand *" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
            <div>
              <Button onClick={save} loading={busy}>
                Save AE
              </Button>
            </div>
          </Stack>
        )}
      </Collapse>
      {result && <Messages list={[result]} />}
    </section>
  );
}
