import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, type Session } from "./api";

/** Where a person starts (P-75): the Admin, who is in no study, at the admin area; the
 * Database Programmer at Study configuration; the Data Manager at the dashboard; everyone
 * else at their tasks. */
export function homeOf(session: Session): string {
  if (!session.study) return session.admin ? "/people" : "/studies";
  const p = session.person;
  if (p.permissions.includes("manage_study")) return "/setup";
  return p.role === "data_manager" ? "/dashboard" : "/tasks";
}

/** The set-up roles see no case and so have no tasks (P-62). */
export function seesCases(session: Session): boolean {
  return !!session.study && session.person.permissions.length === 0;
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
