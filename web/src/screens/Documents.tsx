import {
  Alert,
  Button,
  Checkbox,
  Collapse,
  Grid,
  Group,
  Loader,
  Modal,
  Pagination,
  Select,
  Stack,
  Text,
  TextInput,
} from "@mantine/core";
import { Dropzone } from "@mantine/dropzone";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { DataTable } from "../components/DataTable";
import { PageView } from "../components/PageView";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading, Quiet, StatusWord } from "../components/states";
import { api, type Ink } from "../lib/api";
import { plural } from "../lib/words";
import type { TabProps } from "./CaseScreen";

type FileRow = {
  name: string;
  type: string | null;
  type_label: string | null;
  set_by: string;
  status: string;
  ink: Ink;
  findings: number | null;
  residuals: number | null;
  rejected: string | null;
  as_image: boolean;
  reviewable: boolean;
  sheet: boolean;
};
type Docs = {
  is_site: boolean;
  deidentifying: boolean;
  can_upload: boolean;
  can_change: boolean;
  can_remove: boolean;
  tuck_upload: boolean;
  query: { source: string; reasons: string; text: string } | null;
  refused_uploads: { zip: string; reason: string }[];
  files: FileRow[];
  duplicates: string[][];
  types: { value: string; label: string }[];
  requested: string[];
  sign: "signed" | "not_yet" | "blocked" | "ready";
  sign_reasons: string[];
  sign_files: number;
  meaning: string;
};
type Finding = { id: string; text: string; category: string; kind: string; where: string; count: number };
type Review = {
  name: string;
  sheet: boolean;
  pages: number;
  findings: Finding[];
  residuals: { kind: string; text: string; where: string }[];
  type: string | null;
  set_by: string;
};
type Sheets = { sheets: { title: string; hidden: boolean; head: string[]; rows: string[][] }[] };

const SET_BY: Record<string, string> = {
  site: "Set by the site.",
  auto: "Recognised from the document's title.",
};

/** Flow 1 for the site: upload, check the redacted pages, correct, sign and submit. Other
 * roles see the same files read-only. */
export function Documents({ caseId, session, refresh }: TabProps) {
  const qc = useQueryClient();
  const docs = useQuery({
    queryKey: [caseId, "documents"],
    queryFn: () => api<Docs>(`/cases/${caseId}/documents`),
    refetchInterval: (q) => (q.state.data?.deidentifying ? 2_000 : false),
  });
  const [picked, setPicked] = useState<string | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [showUpload, { toggle: toggleUpload }] = useDisclosure(false);
  const [signing, { open: openSign, close: closeSign }] = useDisclosure(false);
  const [busy, setBusy] = useState(false);
  const wasDeid = useRef<boolean | null>(null);

  // When identifier removal ends, the case header moves on too.
  useEffect(() => {
    const now = docs.data?.deidentifying ?? null;
    if (wasDeid.current === true && now === false) {
      setMessage({ ok: true, text: "Identifiers removed. Check the redacted pages below." });
      refresh();
    }
    wasDeid.current = now;
  }, [docs.data?.deidentifying, refresh]);

  const reload = () => {
    void qc.invalidateQueries({ queryKey: [caseId] });
    refresh();
  };

  async function act(fn: () => Promise<{ text?: string } | unknown>, done?: string) {
    setBusy(true);
    setMessage(null);
    try {
      const r = (await fn()) as { text?: string };
      setMessage({ ok: true, text: done ?? r?.text ?? "Done." });
      reload();
    } catch (e) {
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  }

  if (docs.isPending) return <Loading what="the documents" />;
  if (docs.isError) return <ErrorNote error={docs.error} retry={() => docs.refetch()} />;
  const d = docs.data;
  const reviewable = d.files.filter((f) => f.reviewable);
  const current = reviewable.find((f) => f.name === picked) ?? reviewable[0];

  async function uploadFiles(files: File[]) {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    await act(async () => {
      const r = await api<{ added: string[] }>(`/cases/${caseId}/documents`, { form });
      return { text: `Added ${r.added.join(", ")} to the case. Removing identifiers now.` };
    });
  }

  const uploader = (
    <Stack gap="xs">
      <Dropzone
        onDrop={uploadFiles}
        loading={busy}
        maxSize={50 * 1024 * 1024}
        onReject={() => setMessage({ ok: false, text: "That file is over 50 MB. Send a smaller copy." })}
      >
        <Stack gap={4} py="lg" align="center">
          <Text fw={600}>Drop the documents here, or click to choose them</Text>
          <Text size="sm" c="gray.6">
            PDF, scans (PNG, JPG, TIFF) or spreadsheets (XLSX), up to 50 MB each. Each file's type is
            recognised from the document; you can correct it.
          </Text>
        </Stack>
      </Dropzone>
      <Quiet>
        Or put one ZIP file with all the documents in this case's upload folder, {caseId}. It is picked up
        within a minute.
      </Quiet>
    </Stack>
  );

  return (
    <>
      {d.query && (
        <Alert color="yellow" variant="light" title={`Query from ${d.query.source}`} mb="lg">
          <Text size="sm">
            {d.query.reasons[0].toUpperCase() + d.query.reasons.slice(1)}. {d.query.text}
          </Text>
        </Alert>
      )}
      {d.refused_uploads.map((r) => (
        <Alert key={r.zip} color="yellow" variant="light" mb="sm">
          {r.zip} from the upload folder was not used: {r.reason}
        </Alert>
      ))}
      {message && (
        <Alert color={message.ok ? "green" : "red"} variant="light" mb="md" withCloseButton onClose={() => setMessage(null)}>
          {message.text}
        </Alert>
      )}

      {d.can_upload &&
        (d.tuck_upload ? (
          <div>
            <Button variant="default" onClick={toggleUpload} mb="sm">
              {showUpload ? "Hide the upload" : "Add more documents"}
            </Button>
            <Collapse in={showUpload}>{uploader}</Collapse>
          </div>
        ) : (
          <section>
            <h2>Upload</h2>
            {d.files.length === 0 && (
              <p className="measure">Upload the requested documents: {d.requested.join(", ")}.</p>
            )}
            {uploader}
          </section>
        ))}

      {d.deidentifying && (
        <Group gap="sm" my="md" role="status" aria-live="polite">
          <Loader size="sm" />
          <Text>Removing identifiers. Scanned pages take a few seconds each.</Text>
          {d.is_site && (
            <Button
              size="xs"
              variant="subtle"
              loading={busy}
              onClick={() => act(() => api(`/cases/${caseId}/documents/process`, { method: "POST" }), "Identifiers removed.")}
            >
              Remove identifiers now
            </Button>
          )}
        </Group>
      )}

      <section className={d.can_upload && !d.tuck_upload ? "section" : undefined}>
        <h2>Files</h2>
        {d.files.length === 0 ? (
          <Empty>{d.can_upload ? "No documents yet. Add them above." : "No documents yet."}</Empty>
        ) : (
          <DataTable
            empty=""
            rows={d.files.map((f) => ({
              File: f.name,
              Type: f.type_label ?? (f.rejected ? "" : "Not recognised yet"),
              Status: <StatusWord word={f.status} ink={f.ink} />,
              "Identifiers removed": f.findings ?? "",
              "Still found": f.residuals ?? "",
            }))}
          />
        )}
        {d.files
          .filter((f) => f.rejected)
          .map((f) => (
            <Alert key={f.name} color="red" variant="light" mt="sm">
              <Group justify="space-between">
                <span>
                  {f.name} was rejected. {f.rejected}
                </span>
                {d.can_remove && (
                  <Button
                    size="xs"
                    variant="outline"
                    color="red"
                    onClick={() =>
                      act(() =>
                        api(`/cases/${caseId}/documents/${encodeURIComponent(f.name)}/remove`, {
                          body: { reason: "rejected file removed" },
                        }),
                      )
                    }
                  >
                    Remove {f.name}
                  </Button>
                )}
              </Group>
            </Alert>
          ))}
        {d.files
          .filter((f) => f.as_image)
          .map((f) => (
            <Quiet key={f.name}>{f.name}: the file is an image, not a PDF. It was processed as an image.</Quiet>
          ))}
        {d.duplicates.map((names) => (
          <Alert key={names.join()} color="yellow" variant="light" mt="sm">
            {names.join(" and ")} are the same file. Remove the extra copy unless both should be sent.
          </Alert>
        ))}
      </section>

      {current && (
        <section className="section">
          <h2>Review</h2>
          <FileReview
            key={current.name}
            caseId={caseId}
            files={reviewable}
            current={current}
            onPick={setPicked}
            docs={d}
            busy={busy}
            act={act}
          />
        </section>
      )}

      <section className="section">
        <h2>{d.is_site ? "Sign and submit" : "The site's signature"}</h2>
        {d.sign === "signed" && <p>Signed and submitted. The package for adjudication is on the case record.</p>}
        {d.sign === "not_yet" && (
          <p>{d.is_site ? "You can sign" : "The site signs"} once the documents have been processed and reviewed.</p>
        )}
        {d.sign === "blocked" && (
          <>
            <p>{d.is_site ? "You can sign" : "The site can sign"} once every file is verified:</p>
            <ul className="measure">
              {d.sign_reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
            {d.is_site && <Button disabled>Sign and submit</Button>}
          </>
        )}
        {d.sign === "ready" && !d.is_site && <p>Every file is verified. The site can now sign.</p>}
        {d.sign === "ready" && d.is_site && (
          <>
            <p className="measure">
              By signing you confirm: {d.meaning}. {plural(d.sign_files, "file")} will be sent for adjudication.
            </p>
            <Button onClick={openSign}>Sign and submit</Button>
            <SignDialog
              opened={signing}
              onClose={closeSign}
              title="Sign and submit"
              signer={session.person.name}
              action="Sign and submit"
              meaning={
                <p>
                  You confirm that the documents are complete and de-identified. {plural(d.sign_files, "redacted file")}{" "}
                  will be sent for adjudication. Signed submissions cannot be changed.
                </p>
              }
              onSign={async (password) => {
                await api(`/cases/${caseId}/submit`, { body: { password } });
                setMessage({ ok: true, text: "Signed and submitted." });
                reload();
              }}
            />
          </>
        )}
      </section>
    </>
  );
}

function FileReview({
  caseId,
  files,
  current,
  onPick,
  docs,
  busy,
  act,
}: {
  caseId: string;
  files: FileRow[];
  current: FileRow;
  onPick: (name: string) => void;
  docs: Docs;
  busy: boolean;
  act: (fn: () => Promise<unknown>, done?: string) => Promise<void>;
}) {
  const name = current.name;
  const enc = encodeURIComponent(name);
  const review = useQuery({
    queryKey: [caseId, "review", name, current.findings, current.status],
    queryFn: () => api<Review>(`/cases/${caseId}/documents/${enc}/review`),
  });
  const sheets = useQuery({
    queryKey: [caseId, "sheets", name, current.findings],
    queryFn: () => api<Sheets>(`/cases/${caseId}/documents/${enc}/sheets`),
    enabled: current.sheet,
  });
  const [page, setPage] = useState(1);
  const [box, setBox] = useState<[number, number, number, number] | null>(null);
  const [kept, setKept] = useState<Set<string>>(new Set());
  const [reason, setReason] = useState("");
  const [term, setTerm] = useState("");
  const [confirmRemove, { open: openRemove, close: closeRemove }] = useDisclosure(false);
  const can = docs.can_change;

  return (
    <>
      <Group align="flex-end" gap="lg" mb="md" wrap="wrap">
        <Select
          label="File to review"
          data={files.map((f) => f.name)}
          value={name}
          onChange={(v) => v && onPick(v)}
          allowDeselect={false}
          w={320}
        />
        <div>
          <Select
            label="Document type"
            data={docs.types}
            value={current.type}
            placeholder="Not recognised yet"
            disabled={!can || busy}
            onChange={(v) =>
              v && act(() => api(`/cases/${caseId}/documents/${enc}/type`, { body: { type: v } }))
            }
            w={260}
          />
          <Text size="xs" c="gray.6" mt={4}>
            {SET_BY[current.set_by] ?? "No title recognised; the quality check will identify it."}
          </Text>
        </div>
      </Group>
      {review.isPending && <Loading what={name} />}
      {review.isError && <ErrorNote error={review.error} retry={() => review.refetch()} />}
      {review.data && (
        <Grid gutter="xl">
          <Grid.Col span={{ base: 12, md: 7 }}>
            {review.data.sheet ? (
              sheets.data?.sheets.map((s) => (
                <div key={s.title}>
                  <Quiet>
                    Sheet {s.title}
                    {s.hidden ? " (hidden in the original)" : ""}
                  </Quiet>
                  <DataTable
                    empty="This sheet is empty."
                    rows={s.rows.map((r) => Object.fromEntries(s.head.map((h, i) => [`${h}`, r[i]])))}
                  />
                </div>
              ))
            ) : (
              <>
                <Text size="sm" mb={6}>
                  {name}, page {page} of {review.data.pages}, as it will be sent.
                  {can && " To black out something we missed, such as a handwritten name or a stamp, drag a box over it."}
                </Text>
                <PageView
                  src={`/api/cases/${caseId}/documents/${enc}/page/${page}?v=${current.findings}-${current.residuals}`}
                  alt={`${name}, page ${page}, redacted`}
                  drawable={can}
                  onBox={setBox}
                />
                {review.data.pages > 1 && (
                  <Pagination total={review.data.pages} value={page} onChange={(p) => { setPage(p); setBox(null); }} mt="sm" size="sm" />
                )}
              </>
            )}
          </Grid.Col>
          <Grid.Col span={{ base: 12, md: 5 }}>
            <Stack gap="md">
              {review.data.residuals.length > 0 && (
                <Alert color="red" variant="light" title="Still found after removal">
                  {review.data.sheet ? "Add the missing term below" : "Drag a box over it"}, or replace the file.
                  <ul>
                    {review.data.residuals.map((r, i) => (
                      <li key={i}>
                        {r.kind}: {r.text} ({r.where})
                      </li>
                    ))}
                  </ul>
                </Alert>
              )}
              {box && can && (
                <Button
                  loading={busy}
                  onClick={() =>
                    act(
                      () => api(`/cases/${caseId}/redactions`, { body: { boxes: [{ file: name, page, rect: box }] } }),
                    ).then(() => setBox(null))
                  }
                >
                  Black out the selected area on page {page}
                </Button>
              )}
              <Text size="sm" className="measure">
                {plural(review.data.findings.length, "different identifier")} removed.
                {can && " Keep one only if it is not an identifier, for example a drug name taken for a person's name."}
              </Text>
              <div style={{ maxHeight: 360, overflowY: "auto" }}>
                <table className="table">
                  <thead>
                    <tr>
                      {can && <th>Keep</th>}
                      <th>Text</th>
                      <th>Kind</th>
                      <th>Where</th>
                    </tr>
                  </thead>
                  <tbody>
                    {review.data.findings.map((f) => (
                      <tr key={f.id}>
                        {can && (
                          <td>
                            <Checkbox
                              aria-label={`Keep ${f.text}`}
                              checked={kept.has(f.id)}
                              onChange={(e) => {
                                const next = new Set(kept);
                                if (e.currentTarget.checked) next.add(f.id);
                                else next.delete(f.id);
                                setKept(next);
                              }}
                            />
                          </td>
                        )}
                        <td>{f.text}</td>
                        <td>{f.kind}</td>
                        <td style={{ whiteSpace: "nowrap" }}>{f.where}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {can && (
                <>
                  <TextInput
                    label="Why should the ticked text stay visible?"
                    value={reason}
                    onChange={(e) => setReason(e.currentTarget.value)}
                  />
                  <div>
                    <Button
                      variant="default"
                      loading={busy}
                      disabled={kept.size === 0}
                      onClick={() =>
                        act(() =>
                          api(`/cases/${caseId}/redactions`, {
                            body: {
                              reason,
                              keep: review.data!.findings
                                .filter((f) => kept.has(f.id))
                                .map((f) => ({ file: name, id: f.id, masked: f.text, category: f.category })),
                            },
                          }),
                        ).then(() => setKept(new Set()))
                      }
                    >
                      Keep ticked text
                    </Button>
                  </div>
                </>
              )}
              {can && review.data.sheet && (
                <Group align="flex-end">
                  <TextInput
                    label="Black out more text on every page of every file"
                    placeholder="For example a nickname or a local ID"
                    value={term}
                    onChange={(e) => setTerm(e.currentTarget.value)}
                    style={{ flex: 1 }}
                  />
                  <Button
                    variant="default"
                    disabled={!term.trim()}
                    onClick={() =>
                      act(() => api(`/cases/${caseId}/redactions`, { body: { add_terms: [term] } })).then(() => setTerm(""))
                    }
                  >
                    Black out this text
                  </Button>
                </Group>
              )}
              {docs.can_remove && (
                <div>
                  <Button variant="subtle" color="red" onClick={openRemove}>
                    Remove {name}
                  </Button>
                  <Modal opened={confirmRemove} onClose={closeRemove} title={<strong>Remove {name}?</strong>}>
                    <Text mb="md">You can upload it again later.</Text>
                    <Group justify="flex-end">
                      <Button variant="subtle" color="gray.8" onClick={closeRemove}>
                        Cancel
                      </Button>
                      <Button
                        color="red"
                        onClick={() => {
                          closeRemove();
                          void act(() =>
                            api(`/cases/${caseId}/documents/${enc}/remove`, { body: { reason: "removed by site" } }),
                          );
                        }}
                      >
                        Remove {name}
                      </Button>
                    </Group>
                  </Modal>
                </div>
              )}
            </Stack>
          </Grid.Col>
        </Grid>
      )}
    </>
  );
}
