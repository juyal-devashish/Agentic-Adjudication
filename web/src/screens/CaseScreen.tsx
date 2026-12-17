import { Tabs } from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { CaseCover } from "../components/CaseCover";
import { FilesPanel } from "../components/FilesPanel";
import { ErrorNote, Loading } from "../components/states";
import { api, ApiError, type CaseHead, type Session } from "../lib/api";
import { TAB_SCREENS } from "./tabs";

export type TabProps = { caseId: string; session: Session; head: CaseHead; refresh: () => void };

/** One case: its cover sheet, then the tabs this person may open, their own step first, and
 * beside them the case's files for the roles that may read them. */
export function CaseScreen({ session }: { session: Session }) {
  const { caseId = "", tab } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const body = useRef<HTMLDivElement>(null);
  // A link on the cover (Open the AE form, the next step) opens its tab below the cover,
  // often below the fold: bring the tabs into view, or the click seems to do nothing. Scroll
  // once the tab has rendered, so a short tab being left doesn't cut the scroll short.
  const scrollToTabs = useRef(false);
  const showTabs = () => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    body.current?.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
  };
  useEffect(() => {
    if (!scrollToTabs.current) return;
    scrollToTabs.current = false;
    showTabs();
  }, [tab]);
  const q = useQuery({
    queryKey: ["case", caseId],
    queryFn: () => api<CaseHead>(`/cases/${caseId}`),
    refetchInterval: 8_000,
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["case", caseId] });
    void qc.invalidateQueries({ queryKey: ["tasks"] });
    void qc.invalidateQueries({ queryKey: ["cases"] });
    void qc.invalidateQueries({ queryKey: [caseId] });
  };

  useEffect(() => {
    document.title = `Case ${caseId}`;
  }, [caseId]);

  if (q.isPending) return <Loading what={`case ${caseId}`} />;
  if (q.isError) {
    if (q.error instanceof ApiError && q.error.status === 404)
      return <ErrorNote error={new Error(`Case ${caseId} is not among your cases. Open it from Cases.`)} />;
    return <ErrorNote error={q.error} retry={() => q.refetch()} />;
  }
  const head = q.data;
  const keys = head.tabs.map((t) => t.key);
  const current = tab && keys.includes(tab) ? tab : (head.action?.tab ?? keys[0]);
  if (tab && !keys.includes(tab)) return <Navigate to={`/cases/${caseId}/${current}`} replace />;
  const Screen = TAB_SCREENS[current];
  const withFiles = keys.includes("documents");
  const openFromCover = (t: string) => {
    if (t === tab) return showTabs(); // already open: only bring it into view
    scrollToTabs.current = true;
    navigate(`/cases/${caseId}/${t}`);
  };

  return (
    <>
      <CaseCover head={head} tab={current} onAction={openFromCover} />
      <div ref={body} className={withFiles ? "case-body with-files" : "case-body"}>
      <Tabs
        className="case-main"
        value={current}
        onChange={(t) => t && navigate(`/cases/${caseId}/${t}`)}
        mt="lg"
        keepMounted={false}
      >
        <Tabs.List>
          {head.tabs.map((t) => (
            <Tabs.Tab key={t.key} value={t.key}>
              {t.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>
        <Tabs.Panel value={current} pt="lg">
          {Screen ? <Screen caseId={caseId} session={session} head={head} refresh={refresh} /> : null}
        </Tabs.Panel>
      </Tabs>
      {withFiles && (
        <FilesPanel
          caseId={caseId}
          current={current === "documents" ? params.get("file") : null}
          onOpen={(name) => navigate(`/cases/${caseId}/documents?file=${encodeURIComponent(name)}`)}
        />
      )}
      </div>
    </>
  );
}
