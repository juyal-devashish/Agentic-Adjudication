import { Button, Group, Title } from "@mantine/core";
import { useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useEffect, useRef } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Shell } from "./components/Shell";
import { ErrorNote, Loading } from "./components/states";
import { api, type Session } from "./lib/api";
import { useSession } from "./lib/session";
import { Cases } from "./screens/Cases";
import { CaseScreen } from "./screens/CaseScreen";
import { FormBuilder } from "./screens/FormBuilder";
import { Forms } from "./screens/Forms";
import { Import } from "./screens/Import";
import { People } from "./screens/People";
import { Reports } from "./screens/Reports";
import { SignIn } from "./screens/SignIn";
import { Studies } from "./screens/Studies";
import { StudyConfig } from "./screens/StudyConfig";
import { StudySetup } from "./screens/StudySetup";
import { Tasks } from "./screens/Tasks";
import { homeOf, seesCases, studyOfCase, useOpenStudy } from "./lib/studies";

// Only the Data Manager opens the dashboard, so its chart library loads only with it.
const Dashboard = lazy(() => import("./screens/Dashboard").then((m) => ({ default: m.Dashboard })));

// Links in Teams and e-mail name a page of the earlier app, e.g. /documents?role=site&case=…
// (adjud/notify.py, Workspace.link). Each opens the same step here.
const OLD_PAGES: Record<string, string> = {
  documents: "documents",
  qc: "qc",
  adjudicate: "review",
  committee: "committee",
  assignments: "assignments",
  outcome: "outcome",
  record: "record",
};

function OldLink({ session }: { session: Session }) {
  const { page = "" } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const openStudy = useOpenStudy();
  const caseId = params.get("case");
  const forUser = params.get("user");
  const target = caseId ? `/cases/${caseId}/${OLD_PAGES[page] ?? ""}`.replace(/\/$/, "") : "/tasks";
  // A notice about a case of another of the person's studies opens it in that study (P-67).
  const study = caseId ? studyOfCase(caseId) : null;
  const elsewhere = study && study !== session.study && session.studies.some((s) => s.id === study);
  const opening = useRef(false);
  useEffect(() => {
    if (!elsewhere || opening.current || (forUser && forUser !== session.person.id)) return;
    opening.current = true;
    void openStudy(study, target);
  }, [elsewhere, study, target, forUser, session.person.id, openStudy]);
  if (forUser && forUser !== session.person.id) {
    return (
      <>
        <Title order={1} className="page-title">
          This link is for someone else
        </Title>
        <p className="lede">
          It was sent to another person in the demo. You are signed in as {session.person.name}.
        </p>
        <Group>
          <Button
            onClick={async () => {
              await api("/session", { method: "DELETE" });
              qc.clear();
              navigate(`/signin?user=${encodeURIComponent(forUser)}&next=${encodeURIComponent(target)}`);
            }}
          >
            Sign in as that person
          </Button>
          <Button variant="default" onClick={() => navigate(target)}>
            Stay as {session.person.name}
          </Button>
        </Group>
      </>
    );
  }
  if (elsewhere) return <Loading what={`study ${study}`} />;
  return <Navigate to={target} replace />;
}

export function App() {
  const session = useSession();
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();

  useEffect(() => {
    const out = () => {
      qc.setQueryData(["session"], null);
      // several requests fail at once when a session ends: only the first sends the person
      // to sign in; the others would wrap the sign-in page's own address in ?next=
      if (window.location.pathname === "/signin") return;
      navigate(`/signin?next=${encodeURIComponent(location.pathname + location.search)}`);
    };
    window.addEventListener("adjud:signed-out", out);
    return () => window.removeEventListener("adjud:signed-out", out);
  }, [qc, navigate, location]);

  if (location.pathname === "/signin") return <SignIn />;
  if (session.isPending) return <Loading what="your session" />;
  if (session.isError) return <ErrorNote error={session.error} retry={() => session.refetch()} />;
  if (!session.data) {
    const next = location.pathname + location.search;
    const user = new URLSearchParams(location.search).get("user");
    const q = new URLSearchParams({ next, ...(user ? { user } : {}) });
    return <Navigate to={`/signin?${q}`} replace />;
  }
  const s = session.data;
  // In no study yet (or never chosen): only the list of studies (P-67); the Admin, in none,
  // has the admin area and the reports (P-75).
  const outside = s.admin ? ["/people", "/reports"] : ["/studies"];
  if (!s.study && !outside.some((p) => location.pathname.startsWith(p))) return <Navigate to={homeOf(s)} replace />;
  return (
    <Shell session={s}>
      <Routes>
        <Route path="/" element={<Navigate to={s.studies.length > 1 ? "/studies" : homeOf(s)} replace />} />
        <Route path="/studies" element={<Studies session={s} />} />
        <Route path="/studies/:studyId" element={<StudySetup session={s} />} />
        <Route path="/setup" element={<StudyConfig session={s} />} />
        <Route path="/tasks" element={seesCases(s) ? <Tasks session={s} /> : <Navigate to={homeOf(s)} replace />} />
        <Route path="/people" element={<People />} />
        <Route path="/reports" element={<Reports session={s} />} />
        <Route path="/forms" element={<Forms session={s} />} />
        <Route path="/forms/:formId" element={<FormBuilder session={s} />} />
        <Route path="/cases" element={<Cases session={s} />} />
        <Route path="/cases/:caseId/:tab?" element={<CaseScreen session={s} />} />
        <Route path="/import" element={<Import session={s} />} />
        <Route
          path="/dashboard"
          element={
            <Suspense fallback={<Loading what="the dashboard" />}>
              <Dashboard session={s} />
            </Suspense>
          }
        />
        <Route path="/:page" element={<OldLink session={s} />} />
      </Routes>
    </Shell>
  );
}
