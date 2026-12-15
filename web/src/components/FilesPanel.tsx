import { Loader, UnstyledButton } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { plural } from "../lib/words";
import type { Docs } from "../screens/Documents";
import { StatusWord } from "./states";

/** The case's files beside every tab, for the roles that may read them: each file's type,
 * state and what removal found. Choosing one opens it on the Documents tab. */
export function FilesPanel({
  caseId,
  current,
  onOpen,
}: {
  caseId: string;
  current: string | null;
  onOpen: (name: string) => void;
}) {
  const docs = useQuery({
    queryKey: [caseId, "documents"],
    queryFn: () => api<Docs>(`/cases/${caseId}/documents`),
    refetchInterval: (q) => (q.state.data?.deidentifying ? 2_000 : false),
  });
  const d = docs.data;
  return (
    <aside className="files-panel" aria-label="Files">
      <h2>
        Files{d && d.files.length > 0 && <span className="quiet"> {d.files.length}</span>}
      </h2>
      {docs.isPending && <p className="quiet">Loading the files</p>}
      {docs.isError && <p className="quiet">The files could not be loaded: {docs.error.message}</p>}
      {d && d.files.length === 0 && (
        <p className="quiet">
          No documents yet.{d.requested.length > 0 && ` Requested: ${d.requested.join(", ")}.`}
        </p>
      )}
      {d && d.deidentifying && (
        <p className="files-busy" role="status">
          <Loader size={12} color="gray.6" /> Removing identifiers
        </p>
      )}
      {d && d.files.length > 0 && (
        <ul>
          {d.files.map((f) => {
            const chosen = f.reviewable && f.name === current;
            const body = (
              <>
                <span className="file-name">{f.name}</span>
                <span className="file-meta">{f.type_label ?? (f.rejected ? "Rejected" : "Type not recognised yet")}</span>
                <span className="file-meta">
                  <StatusWord word={f.status} ink={f.ink} />
                </span>
                {f.findings !== null && (
                  <span className="file-meta">
                    {plural(f.findings, "identifier")} removed
                    {f.residuals ? <span className="status bad">, {f.residuals} still found</span> : null}
                  </span>
                )}
              </>
            );
            return (
              <li key={f.name} className={chosen ? "chosen" : undefined}>
                {f.reviewable ? (
                  <UnstyledButton
                    className="file-row"
                    onClick={() => onOpen(f.name)}
                    aria-current={chosen ? "true" : undefined}
                  >
                    {body}
                  </UnstyledButton>
                ) : (
                  <div className="file-row">{body}</div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </aside>
  );
}
