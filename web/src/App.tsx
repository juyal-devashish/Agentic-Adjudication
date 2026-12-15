import { Button, Group, Title } from "@mantine/core";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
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
import { SignIn } from "./screens/SignIn";
import { Tasks } from "./screens/Tasks";

// Links in Slack and e-mail name a page of the earlier app, e.g. /documents?role=site&case=…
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
  const caseId = params.get("case");
  const forUser = params.get("user");
  const target = caseId ? `/cases/${caseId}/${OLD_PAGES[page] ?? ""}`.replace(/\/$/, "") : "/tasks";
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
  return (
    <Shell session={s}>
      <Routes>
        <Route path="/" element={<Navigate to="/tasks" replace />} />
        <Route
          path="/tasks"
          element={s.person.permissions.includes("build_forms") ? <Navigate to="/forms" replace /> : <Tasks session={s} />}
        />
        <Route path="/forms" element={<Forms session={s} />} />
        <Route path="/forms/:formId" element={<FormBuilder session={s} />} />
        <Route path="/cases" element={<Cases session={s} />} />
        <Route path="/cases/:caseId/:tab?" element={<CaseScreen session={s} />} />
        <Route path="/import" element={<Import session={s} />} />
        <Route path="/:page" element={<OldLink session={s} />} />
      </Routes>
    </Shell>
  );
}
