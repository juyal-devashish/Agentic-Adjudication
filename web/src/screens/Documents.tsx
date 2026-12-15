import {
  Alert,
  Button,
  Collapse,
  Group,
  Loader,
  Modal,
  Pagination,
  SegmentedControl,
  Select,
  Stack,
  Text,
  Textarea,
  TextInput,
  UnstyledButton,
} from "@mantine/core";
import { Dropzone } from "@mantine/dropzone";
import { useDisclosure } from "@mantine/hooks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DataTable } from "../components/DataTable";
import { PageView } from "../components/PageView";
import { SignDialog } from "../components/SignDialog";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api, type Ink } from "../lib/api";
import { plural } from "../lib/words";
import type { TabProps } from "./CaseScreen";

export type FileRow = {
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
export type Docs = {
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
  const [params] = useSearchParams();
  const picked = params.get("file");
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

      <section>
        {d.files.length === 0 && !d.can_upload && <Empty>No documents yet.</Empty>}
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
        <section className={d.can_upload && !d.tuck_upload ? "section" : undefined}>
          <FileReview
            key={current.name}
            caseId={caseId}
            current={current}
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

type Place = { page: number | null; line: number | null; sheet: string | null; cell: string | null; boxes: number[][] };
type Item = { id: string; category: string; kind: string; masked: string; text: string | null; where: string; places: Place[] };
type Shown = { id: string; category: string; kind: string; masked: string; text: string | null; reason: string };
type Redactions = { items: Item[]; shown: Shown[]; can_decide: boolean };
type Decision = "keep" | "remove" | "redact";

const KEEP_OR_REMOVE = [
  { value: "keep", label: "Keep redacted" },
  { value: "remove", label: "Remove redaction" },
];
const SHOWN_OR_REDACT = [
  { value: "shown", label: "Keep shown" },
  { value: "redact", label: "Redact again" },
];

function FileReview({
  caseId,
  current,
  docs,
  busy,
  act,
}: {
  caseId: string;
  current: FileRow;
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
  // The original text behind each redaction: the site only (the API refuses everyone else).
  const redactions = useQuery({
    queryKey: [caseId, "redactions", name, current.findings, current.status],
    queryFn: () => api<Redactions>(`/cases/${caseId}/documents/${enc}/redactions`),
    enabled: docs.is_site,
  });
  const sheets = useQuery({
    queryKey: [caseId, "sheets", name, current.findings],
    queryFn: () => api<Sheets>(`/cases/${caseId}/documents/${enc}/sheets`),
    enabled: current.sheet,
  });
  const [page, setPage] = useState(1);
  const [box, setBox] = useState<[number, number, number, number] | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [choice, setChoice] = useState<Record<string, Decision>>({});
  const [reason, setReason] = useState("");
  const [term, setTerm] = useState("");
  const [confirmRemove, { open: openRemove, close: closeRemove }] = useDisclosure(false);
  const can = docs.can_change;

  const items = redactions.data?.items ?? [];
  const decide = redactions.data?.can_decide ?? false;
  const marks = items.flatMap((it, i) =>
    it.places
      .filter((p) => p.page === page)
      .flatMap((p, j) =>
        p.boxes.map((rect, k) => ({
          key: `${it.id}-${j}-${k}`,
          n: i + 1,
          rect: rect as [number, number, number, number],
          active: it.id === active,
          remove: choice[it.id] === "remove",
        })),
      ),
  );
  const removing = items.filter((it) => choice[it.id] === "remove").length;
  const redacting = Object.values(choice).filter((c) => c === "redact").length;

  function locate(it: Item) {
    setActive(it.id);
    const first = it.places.find((p) => p.page !== null);
    if (first?.page && first.page !== page) {
      setPage(first.page);
      setBox(null);
    }
  }

  async function save() {
    const decisions: Record<string, Decision> = {};
    items.forEach((it) => (decisions[it.id] = choice[it.id] ?? "keep"));
    redactions.data?.shown.forEach((s) => {
      if (choice[s.id] === "redact") decisions[s.id] = "redact";
    });
    await act(() =>
      api(`/cases/${caseId}/documents/${enc}/redactions`, { body: { decisions, reason: reason.trim() || null } }),
    );
    setChoice({});
    setReason("");
  }

  const typeNote = SET_BY[current.set_by] ?? "No title recognised; the quality check will identify it.";

  return (
    <>
      <div className="review-head">
        <h2>{name}</h2>
        <Select
          aria-label="Document type"
          data={docs.types}
          value={current.type}
          placeholder="Type not recognised yet"
          disabled={!can || busy}
          onChange={(v) => v && act(() => api(`/cases/${caseId}/documents/${enc}/type`, { body: { type: v } }))}
          w={240}
          size="xs"
        />
        <span className="quiet">{typeNote}</span>
        {docs.can_remove && (
          <Button variant="subtle" color="red" size="xs" ml="auto" onClick={openRemove}>
            Remove file
          </Button>
        )}
      </div>
      {docs.can_remove && (
        <Modal opened={confirmRemove} onClose={closeRemove} title={<strong>Remove {name}?</strong>}>
          <Text mb="md">The file and its redacted copy leave the case. You can upload it again later.</Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={closeRemove}>
              Cancel
            </Button>
            <Button
              color="red"
              onClick={() => {
                closeRemove();
                void act(() => api(`/cases/${caseId}/documents/${enc}/remove`, { body: { reason: "removed by site" } }));
              }}
            >
              Remove {name}
            </Button>
          </Group>
        </Modal>
      )}
      {review.isPending && <Loading what={name} />}
      {review.isError && <ErrorNote error={review.error} retry={() => review.refetch()} />}
      {review.data && review.data.residuals.length > 0 && (
        <Alert color="red" variant="light" title="Still found after removal" mb="md">
          {review.data.sheet ? "Add the missing term below" : "Drag a box over it on the page"}, or replace the file.
          <ul className="tight">
            {review.data.residuals.map((r, i) => (
              <li key={i}>
                {r.kind}: {r.text} ({r.where})
              </li>
            ))}
          </ul>
        </Alert>
      )}
      {review.data && (
        <div className={review.data.sheet ? "review-grid single" : "review-grid"}>
          <div>
            {review.data.sheet ? (
              sheets.data?.sheets.map((s) => (
                <div key={s.title} className="sheet-preview">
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
                <Group justify="space-between" mb={6} gap="xs">
                  <Text size="sm">
                    Page {page} of {review.data.pages}, as it will be sent.{" "}
                    <a
                      className="text-link"
                      href={`/api/cases/${caseId}/documents/${enc}/page/${page}?v=${current.findings}-${current.residuals}`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open full size
                    </a>
                  </Text>
                  {review.data.pages > 1 && (
                    <Pagination
                      total={review.data.pages}
                      value={page}
                      onChange={(p) => {
                        setPage(p);
                        setBox(null);
                      }}
                      size="xs"
                    />
                  )}
                </Group>
                <PageView
                  src={`/api/cases/${caseId}/documents/${enc}/page/${page}?v=${current.findings}-${current.residuals}`}
                  alt={`${name}, page ${page}, redacted`}
                  drawable={can}
                  onBox={setBox}
                  marks={marks}
                />
                {can && (
                  <Text size="xs" c="gray.7" mt={6}>
                    To black out something that was missed, such as a handwritten name or a stamp, drag a box over it.
                  </Text>
                )}
                {box && can && (
                  <Button
                    mt="xs"
                    size="xs"
                    loading={busy}
                    onClick={() =>
                      act(() =>
                        api(`/cases/${caseId}/redactions`, { body: { boxes: [{ file: name, page, rect: box }] } }),
                      ).then(() => setBox(null))
                    }
                  >
                    Black out the selected area on page {page}
                  </Button>
                )}
              </>
            )}
          </div>
          <div>
            {docs.is_site ? (
              <>
                <h3 className="review-sub">
                  Redacted text{" "}
                  {redactions.data && <span className="quiet">{plural(items.length, "different text")}</span>}
                </h3>
                {redactions.isPending && <Loading what="the redactions" />}
                {redactions.isError && <ErrorNote error={redactions.error} retry={() => redactions.refetch()} />}
                {redactions.data && (
                  <>
                    <p className="quiet">
                      {decide
                        ? "Each item is hidden in the file as sent. Remove a redaction only when the text is not an identifier, for example a drug name read as a person's name."
                        : "The redactions can be changed only while the site reviews the redacted pages."}
                    </p>
                    {items.length === 0 && <Empty>Nothing was found to redact in this file.</Empty>}
                    <ol className="redaction-list">
                      {items.map((it, i) => (
                        <li
                          key={it.id}
                          className={`${it.id === active ? "active" : ""}${choice[it.id] === "remove" ? " remove" : ""}`}
                          onMouseEnter={() => setActive(it.id)}
                        >
                          <UnstyledButton
                            className="redaction-text"
                            onClick={() => locate(it)}
                            aria-label={`Item ${i + 1}: ${it.kind}, ${it.where}. Show it on the page`}
                          >
                            <span className="redaction-n">{i + 1}</span>
                            <span>
                              {it.text ?? <em className="quiet">Text could not be read again ({it.masked})</em>}
                              <span className="redaction-meta">
                                {it.kind}, {it.where}
                              </span>
                            </span>
                          </UnstyledButton>
                          {decide && (
                            <SegmentedControl
                              size="xs"
                              data={KEEP_OR_REMOVE}
                              value={choice[it.id] ?? "keep"}
                              onChange={(v) => setChoice({ ...choice, [it.id]: v as Decision })}
                              disabled={busy}
                              aria-label={`Item ${i + 1}`}
                              color={choice[it.id] === "remove" ? "red" : undefined}
                            />
                          )}
                        </li>
                      ))}
                    </ol>
                    {redactions.data.shown.length > 0 && (
                      <>
                        <h3 className="review-sub">Shown at the site's request</h3>
                        <ul className="redaction-list">
                          {redactions.data.shown.map((sh) => (
                            <li key={sh.id} className={choice[sh.id] === "redact" ? "remove" : undefined}>
                              <span className="redaction-text">
                                <span>
                                  {sh.text ?? <em className="quiet">{sh.masked}</em>}
                                  <span className="redaction-meta">
                                    {sh.kind}. Reason given: {sh.reason || "none"}
                                  </span>
                                </span>
                              </span>
                              {decide && (
                                <SegmentedControl
                                  size="xs"
                                  data={SHOWN_OR_REDACT}
                                  value={choice[sh.id] === "redact" ? "redact" : "shown"}
                                  onChange={(v) => {
                                    const next = { ...choice };
                                    if (v === "redact") next[sh.id] = "redact";
                                    else delete next[sh.id];
                                    setChoice(next);
                                  }}
                                  disabled={busy}
                                  aria-label={`Shown text ${sh.kind}`}
                                />
                              )}
                            </li>
                          ))}
                        </ul>
                      </>
                    )}
                    {decide && (items.length > 0 || redactions.data.shown.length > 0) && (
                      <Stack gap="xs" mt="sm">
                        {removing > 0 && (
                          <Textarea
                            label={`Why can ${removing === 1 ? "this text" : `these ${removing} texts`} be shown?`}
                            description="Recorded in the case record with your decisions."
                            autosize
                            minRows={2}
                            required
                            value={reason}
                            onChange={(e) => setReason(e.currentTarget.value)}
                          />
                        )}
                        <Group gap="sm">
                          <Button size="sm" loading={busy} disabled={removing > 0 && !reason.trim()} onClick={save}>
                            Save decisions
                          </Button>
                          {(removing > 0 || redacting > 0) && (
                            <Text size="xs" c="gray.7">
                              {[
                                removing ? `${removing} to remove` : "",
                                redacting ? `${redacting} to redact again` : "",
                              ]
                                .filter(Boolean)
                                .join(", ")}
                              . Identifiers are then removed again.
                            </Text>
                          )}
                        </Group>
                      </Stack>
                    )}
                  </>
                )}
              </>
            ) : (
              review.data && (
                <>
                  <h3 className="review-sub">
                    Redacted text <span className="quiet">{plural(review.data.findings.length, "different text")}</span>
                  </h3>
                  <p className="quiet">Only the site sees the redacted text.</p>
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Redacted</th>
                        <th>Type</th>
                        <th>Where</th>
                      </tr>
                    </thead>
                    <tbody>
                      {review.data.findings.map((f) => (
                        <tr key={f.id}>
                          <td>{f.text}</td>
                          <td>{f.kind}</td>
                          <td>{f.where}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </>
              )
            )}
            {can && review.data?.sheet && (
              <Group align="flex-end" mt="md">
                <TextInput
                  label="Black out more text in every file"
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
          </div>
        </div>
      )}
    </>
  );
}
