import { Button, Title } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Empty, ErrorNote, Loading } from "../components/states";
import { api, type Session, type Task } from "../lib/api";

const NOTHING: Record<string, string> = {
  data_manager: "Nothing waits for you. New AE files appear here when they arrive; you can also pull from the EDC on AE import.",
  site: "Nothing waits for you. When a case needs documents from your site, it appears here.",
  safety_specialist: "Nothing waits for you. A case appears here when its quality check is ready for review.",
  cec_coordinator: "Nothing waits for you. A case appears here when the committee needs to meet.",
  adjudicator: "Nothing waits for you. A case appears here when a review is assigned to you.",
};

export function taskTarget(t: Task): string {
  if (!t.case_id) return "/import";
  return `/cases/${t.case_id}${t.tab ? `/${t.tab}` : ""}`;
}

/** What waits for this person: the same Tasks as Slack's App Home. */
export function Tasks({ session }: { session: Session }) {
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["tasks"], queryFn: () => api<{ tasks: Task[] }>("/tasks") });
  return (
    <>
      <Title order={1} className="page-title">
        My tasks
      </Title>
      <p className="lede">The steps waiting for you. Each opens the screen where it is done.</p>
      {q.isPending && <Loading what="your tasks" />}
      {q.isError && <ErrorNote error={q.error} retry={() => q.refetch()} />}
      {q.data && q.data.tasks.length === 0 && <Empty>{NOTHING[session.person.role]}</Empty>}
      {q.data && q.data.tasks.length > 0 && (
        <div role="list">
          {q.data.tasks.map((t) => (
            <div className="task" role="listitem" key={`${t.case_id}-${t.words}`}>
              <div>
                <div className="task-case">{t.case_id ? `Case ${t.case_id}` : "AE import"}</div>
                <div className="task-words">{t.words}</div>
              </div>
              <Button variant="outline" onClick={() => navigate(taskTarget(t))}>
                Open
              </Button>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
