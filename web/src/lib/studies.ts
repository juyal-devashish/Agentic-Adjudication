import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, type Session } from "./api";

/** Where a person starts in a study: the set-up roles at the study's forms, everyone else
 * at their tasks. */
export function homeOf(session: Session): string {
  if (!session.study) return "/studies";
  return session.person.permissions.includes("build_forms") ? "/forms" : "/tasks";
}

/** "CARD02-0001" -> "CARD02". */
export function studyOfCase(caseId: string): string {
  return caseId.replace(/-\d+$/, "");
}

/** Work in another study: the session moves there, everything read from the old study is
 * dropped, and the person lands on their start page in it (or on `then`). */
export function useOpenStudy() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return async (studyId: string, then?: string) => {
    const session = await api<Session>(`/studies/${studyId}/open`, { method: "POST" });
    qc.clear();
    qc.setQueryData(["session"], session);
    navigate(then ?? homeOf(session));
  };
}
