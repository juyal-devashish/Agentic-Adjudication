// The API under /api (adjud/api). Every call carries the session cookie; a refused step
// comes back with the workflow's own words in `detail`, which the screen shows as is.

export class ApiError extends Error {
  /** Per-field problems, by variable name, when a form is refused (422). */
  fields: Record<string, string>;
  constructor(public status: number, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.fields = fields;
  }
}

export async function api<T>(path: string, init: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  let body: BodyInit | undefined;
  if (init.form) {
    body = init.form;
  } else if (init.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.body);
  }
  const res = await fetch(`/api${path}`, {
    method: init.method ?? (body ? "POST" : "GET"),
    headers,
    body,
    credentials: "same-origin",
  });
  if (!res.ok) {
    let detail = `The server answered ${res.status}.`;
    let fields: Record<string, string> = {};
    try {
      const data = await res.json();
      if (typeof data.detail === "string") detail = data.detail;
      else if (Array.isArray(data.detail)) detail = "Some fields are missing or not valid.";
      else if (data.detail && typeof data.detail.text === "string") {
        detail = data.detail.text;
        fields = data.detail.errors ?? {};
      }
    } catch {
      /* not JSON: keep the status line */
    }
    if (res.status === 401 && !path.startsWith("/session")) {
      window.dispatchEvent(new Event("adjud:signed-out"));
    }
    throw new ApiError(res.status, detail, fields);
  }
  return (await res.json()) as T;
}

export type Person = {
  id: string;
  name: string;
  role: string;
  role_words: string;
  site: string | null;
  site_name: string | null;
  chair: boolean;
  permissions: string[];
  access: "study_manager" | "editor" | "viewer"; // the tool's access level (P-75)
  access_words: string;
  tool_admin: boolean;
};

/** A study the person belongs to, in their role there (P-67). */
export type MyStudy = { id: string; name: string; role_words: string };

/** Who is signed in, the study they are working in (null: they belong to none), in their
 * role in it, and every study they belong to (P-67). */
export type Session = {
  person: Person;
  study: string | null;
  study_name: string | null;
  studies: MyStudy[];
  may_create_study: boolean;
  admin: boolean; // the tool's Admin: people and their access levels, in no study (P-75)
  organisation: string;
  pages: string[];
};

export type Task = { case_id: string | null; words: string; page: string; tab: string | null };

export type CaseRow = {
  id: string;
  subject: string;
  ae_id: string;
  site_name: string;
  state: string;
  ink: Ink;
  step: number;
  since: string;
  flags: string;
  task: Task | null;
};

export type Ink = "good" | "bad" | "wait" | "none" | null;

export type Fact = { label: string; value: string; ink?: Ink; since?: string };

export type CaseHead = {
  id: string;
  study: string;
  title: string;
  facts: Fact[];
  rail: { steps: string[]; now: number; withdrawn: boolean };
  next: string;
  action: { tab: string; label: string } | null;
  tabs: { key: string; label: string }[];
};
