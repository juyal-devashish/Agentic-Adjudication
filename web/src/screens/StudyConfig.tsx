import {
  Alert,
  Anchor,
  Button,
  Checkbox,
  Group,
  MultiSelect,
  NumberInput,
  Radio,
  Select,
  Stack,
  Switch,
  Tabs,
  TagsInput,
  TextInput,
  Title,
} from "@mantine/core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api, type Session } from "../lib/api";
import { timeWords } from "../lib/words";

type Option = { value: string; label: string };
type Rule = Record<string, unknown>;
type Step = { key: string; on: boolean; form_id: string | null };
type Pool = { name: string; sites: string[]; countries: string[]; adjudicators: string[] };
type PoolRule = { field: string; equals: string; pool: string };
type Cfg = {
  qualification: { match: string; rules: Rule[]; lists: Record<string, string[]> };
  flow: { steps: Step[]; required_match: string; required_rules: Rule[] };
  assignment: {
    strategy: string;
    manual_roles: string[];
    adjudicators_per_case: number;
    site_countries: Record<string, string>;
    pools: Pool[];
    pool_rules: PoolRule[];
    default_pool: string | null;
  };
  ai: {
    enabled: boolean;
    study_calls_per_month: number | null;
    study_tokens_per_month: number | null;
    user_calls_per_month: number | null;
    user_tokens_per_month: number | null;
  };
  edc: {
    system: string;
    url_env: string | null;
    user_env: string | null;
    secret_env: string | null;
    field_map: Record<string, string>;
    frequency: string;
    every_minutes: number;
    daily_at: string;
  };
};
type Section = keyof Cfg;
type Finding = { tab: string; text: string; blocking: boolean };
type Setup = {
  study: string;
  may_edit: boolean;
  may_approve: boolean;
  blinded: boolean;
  draft: Cfg;
  draft_changed: boolean;
  in_force: { version: number; at: string; by: string; reason: string; config: Cfg } | null;
  versions: {
    version: number;
    at: string;
    by: string;
    reason: string;
    approved_by: string | null;
    effective_from: string;
    in_force: boolean;
    scheduled: boolean;
  }[];
  next_version: number;
  pending: { number: number; at: string; by: string; mine: boolean; reason: string; changes: { setting: string; old: unknown; new: unknown }[] } | null;
  approvers: number;
  check: Finding[];
  ready: boolean;
  words: {
    sections: Record<string, string>;
    steps: Record<string, string>;
    always_on: Record<string, string>;
    strategies: Record<string, string>;
    edc: Record<string, string>;
    frequencies: Record<string, string>;
    forms: Record<string, string>;
  };
  adjudicators: { id: string; name: string; chair: boolean }[];
  sites: string[];
  forms: { id: string; kind: string; title: string; version: number | null }[];
  rule_fields: Option[];
  variables: { id: string; label: string; source: string }[];
  message?: string;
};
type Change = { setting: string; old: unknown; new: unknown };
type Entry = {
  at: string;
  by: string;
  what: string;
  section: string;
  version: number | null;
  case: string | null;
  from: number | null;
  to: number | null;
  reason: string;
  changes: Change[];
};

const TABS: { key: string; label: string }[] = [
  { key: "forms", label: "Forms" },
  { key: "flow", label: "Flow steps" },
  { key: "qualification", label: "Qualification rules" },
  { key: "assignment", label: "Assignment" },
  { key: "ai", label: "AI governance" },
  { key: "edc", label: "EDC integration" },
  { key: "golive", label: "Go-live check" },
  { key: "history", label: "History" },
];
const OPS: Option[] = [
  { value: "equals", label: "is" },
  { value: "not_equals", label: "is not" },
  { value: "in_list", label: "is in the list" },
  { value: "not_in_list", label: "is not in the list" },
  { value: "exists", label: "is filled in" },
  { value: "on_or_after_field", label: "is on or after the date in" },
  { value: "before_field", label: "is before the date in" },
  { value: "within_days_of_field", label: "is within N days of the date in" },
];
const OP_KEYS = OPS.map((o) => o.value);
const ROLE_WORDS: Option[] = [
  { value: "data_manager", label: "Data Manager" },
  { value: "safety_specialist", label: "Safety Specialist" },
  { value: "cec_coordinator", label: "CEC Coordinator" },
];
const CONNECTED = ["medidata_rave", "other_api"];
const STEP_FORM: Record<string, string> = { safety_assessment: "safety_assessment", adjudication: "adjudication" };

const options = (words: Record<string, string>): Option[] =>
  Object.entries(words).map(([value, label]) => ({ value, label }));
const show = (v: unknown): string =>
  v === null || v === undefined || v === "" ? "nothing" : typeof v === "object" ? JSON.stringify(v) : String(v);

/** One condition or group of conditions of a declarative rule (adjud/rules.py): a leaf tests a
 * field with exactly one operator; a group holds conditions that must all, or any, pass. */
function RuleRow(props: {
  rule: Rule;
  set: (r: Rule) => void;
  remove: () => void;
  fields: Option[];
  lists: string[];
  readOnly: boolean;
  depth: number;
}) {
  const { rule, set, remove, fields, lists, readOnly, depth } = props;
  const group = Array.isArray(rule.all) ? "all" : Array.isArray(rule.any) ? "any" : null;
  if (group) {
    const children = rule[group] as Rule[];
    return (
      <div className="rule-group">
        <Group align="flex-end" wrap="wrap">
          <Select
            label="Passes when"
            data={[
              { value: "all", label: "all of these pass" },
              { value: "any", label: "any of these passes" },
            ]}
            value={group}
            allowDeselect={false}
            disabled={readOnly}
            onChange={(v) => {
              if (!v || v === group) return;
              const { [group]: kids, ...rest } = rule;
              set({ ...rest, [v]: kids });
            }}
          />
          <TextInput
            label="Description"
            value={String(rule.description ?? "")}
            readOnly={readOnly}
            onChange={(e) => set({ ...rule, description: e.currentTarget.value })}
          />
          {!readOnly && (
            <Button variant="subtle" color="red" onClick={remove}>
              Remove group
            </Button>
          )}
        </Group>
        <RuleList
          rules={children}
          set={(rs) => set({ ...rule, [group]: rs })}
          fields={fields}
          lists={lists}
          readOnly={readOnly}
          depth={depth + 1}
          prefix={String(rule.id ?? "R")}
        />
      </div>
    );
  }
  const op = Object.keys(rule).find((k) => OP_KEYS.includes(k)) ?? "equals";
  const value = rule[op];
  const setOp = (next: string) => {
    const rest = Object.fromEntries(Object.entries(rule).filter(([k]) => !OP_KEYS.includes(k) && k !== "days"));
    const start = next === "exists" ? true : next.endsWith("_field") ? "" : next.endsWith("list") ? (lists[0] ?? "") : "";
    set({ ...rest, [next]: start, ...(next === "within_days_of_field" ? { days: 30 } : {}) });
  };
  let input: ReactNode;
  if (op === "exists") {
    input = (
      <Select
        label="Value"
        data={[
          { value: "true", label: "yes" },
          { value: "false", label: "no" },
        ]}
        value={String(Boolean(value))}
        allowDeselect={false}
        disabled={readOnly}
        onChange={(v) => set({ ...rule, exists: v === "true" })}
      />
    );
  } else if (op.endsWith("_field")) {
    input = (
      <Group align="flex-end" gap="xs" wrap="nowrap">
        <Select label="Field" data={fields} value={String(value ?? "") || null} searchable disabled={readOnly} onChange={(v) => set({ ...rule, [op]: v ?? "" })} />
        {op === "within_days_of_field" && (
          <NumberInput label="Days" min={0} value={Number(rule.days ?? 0)} readOnly={readOnly} onChange={(v) => set({ ...rule, days: Number(v) || 0 })} w={90} />
        )}
      </Group>
    );
  } else if (op.endsWith("list")) {
    input = (
      <Select label="List" data={lists} value={String(value ?? "") || null} disabled={readOnly} onChange={(v) => set({ ...rule, [op]: v ?? "" })} />
    );
  } else {
    input = <TextInput label="Value" value={String(value ?? "")} readOnly={readOnly} onChange={(e) => set({ ...rule, [op]: e.currentTarget.value })} />;
  }
  return (
    <div className="rule-leaf">
      <TextInput label="Rule" value={String(rule.id ?? "")} readOnly={readOnly} onChange={(e) => set({ ...rule, id: e.currentTarget.value })} w={80} />
      <TextInput
        label="Description"
        value={String(rule.description ?? "")}
        readOnly={readOnly}
        onChange={(e) => set({ ...rule, description: e.currentTarget.value })}
      />
      <Select label="Field" data={fields} value={String(rule.field ?? "") || null} searchable disabled={readOnly} onChange={(v) => set({ ...rule, field: v ?? "" })} />
      <Select label="Condition" data={OPS} value={op} allowDeselect={false} disabled={readOnly} onChange={(v) => v && setOp(v)} />
      {input}
      {!readOnly && (
        <Button variant="subtle" color="red" onClick={remove} className="rule-remove">
          Remove
        </Button>
      )}
    </div>
  );
}

function RuleList(props: {
  rules: Rule[];
  set: (r: Rule[]) => void;
  fields: Option[];
  lists: string[];
  readOnly: boolean;
  depth?: number;
  prefix?: string;
}) {
  const { rules, set, fields, lists, readOnly, depth = 0, prefix = "R" } = props;
  const nextId = () => `${prefix === "R" ? "R" : prefix}${prefix === "R" ? rules.length + 1 : String.fromCharCode(97 + rules.length)}`;
  return (
    <Stack gap="sm">
      {rules.length === 0 && <Quiet>No conditions.</Quiet>}
      {rules.map((r, i) => (
        <RuleRow
          key={i}
          rule={r}
          set={(nr) => set(rules.map((x, j) => (j === i ? nr : x)))}
          remove={() => set(rules.filter((_, j) => j !== i))}
          fields={fields}
          lists={lists}
          readOnly={readOnly}
          depth={depth}
        />
      ))}
      {!readOnly && (
        <Group gap="xs">
          <Button variant="default" size="xs" onClick={() => set([...rules, { id: nextId(), description: "", field: "", equals: "" }])}>
            Add a condition
          </Button>
          {depth === 0 && (
            <Button variant="default" size="xs" onClick={() => set([...rules, { id: nextId(), description: "", any: [] }])}>
              Add a group
            </Button>
          )}
        </Group>
      )}
    </Stack>
  );
}

/** The study's configuration (P-69): what becomes a case, the flow's steps and forms, who
 * assigns the adjudicators, AI and its limits, and where AE records come from. The Database
 * Programmer edits a draft tab by tab and submits it as a new version with a reason; the
 * Admin or another Database Programmer approves it (P-74). Every other member reads the
 * version in force. */
export function StudyConfig({ session }: { session: Session }) {
  const qc = useQueryClient();
  const key = ["study-config", session.study];
  const setup = useQuery({ queryKey: key, queryFn: () => api<Setup>("/study-config") });
  const [edits, setEdits] = useState<Partial<Cfg>>({});
  const [tab, setTab] = useState<string | null>("forms");
  const [error, setError] = useState<{ where: string; text: string } | null>(null);
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [effective, setEffective] = useState("");
  const [rejectWhy, setRejectWhy] = useState("");

  if (setup.isLoading) return <Loading what="the study's configuration" />;
  if (setup.isError) return <ErrorNote error={setup.error} retry={() => setup.refetch()} />;
  const d = setup.data!;
  const ro = !d.may_edit;
  const base: Cfg = ro ? (d.in_force?.config ?? d.draft) : d.draft;
  const value = <K extends Section>(k: K): Cfg[K] => (edits[k] as Cfg[K] | undefined) ?? base[k];
  const put = <K extends Section>(k: K, v: Cfg[K]) => setEdits({ ...edits, [k]: v });
  const dirty = (k: Section) => edits[k] !== undefined;
  const blockingOn = (t: string) => d.check.filter((f) => f.tab === t && f.blocking).length;

  async function send(where: string, path: string, body: unknown, method = "POST") {
    setError(null);
    setNote("");
    try {
      const fresh = await api<Setup>(path, { method, body });
      qc.setQueryData(key, fresh);
      qc.invalidateQueries({ queryKey: ["study-config-audit"] });
      setNote(fresh.message ?? "Draft saved.");
      return true;
    } catch (e) {
      setError({ where, text: e instanceof Error ? e.message : String(e) });
      return false;
    }
  }

  function SaveBar({ section }: { section: Section }) {
    if (ro) return null;
    return (
      <>
        {error?.where === section && (
          <Alert color="red" variant="light" mt="md">
            {error.text}
          </Alert>
        )}
        <Group mt="md">
          <Button
            disabled={!dirty(section)}
            onClick={async () => {
              if (await send(section, `/study-config/${section}`, { body: edits[section] }, "PUT")) {
                const { [section]: _done, ...rest } = edits;
                setEdits(rest);
              }
            }}
          >
            Save to the draft
          </Button>
          {dirty(section) && (
            <Button
              variant="subtle"
              color="gray.8"
              onClick={() => {
                const { [section]: _drop, ...rest } = edits;
                setEdits(rest);
              }}
            >
              Discard changes
            </Button>
          )}
          {note && !dirty(section) && error === null && <span className="status good">{note}</span>}
        </Group>
      </>
    );
  }

  const q = value("qualification");
  const flow = value("flow");
  const a = value("assignment");
  const ai = value("ai");
  const edc = value("edc");
  const listNames = Object.keys(value("qualification").lists);
  const adjudicatorOptions = d.adjudicators.map((x) => ({ value: x.id, label: x.name }));
  const formOptions = (kind: string) => d.forms.filter((f) => f.kind === kind && f.version).map((f) => ({ value: f.id, label: `${f.title || f.id} (version ${f.version})` }));
  const pools = a.pools.map((p) => p.name).filter(Boolean);
  const nextVersion = d.next_version;

  return (
    <>
      <Title order={1} className="page-title">
        Study configuration
      </Title>
      <p className="lede">
        {ro
          ? `How study ${d.study} runs: the version in force${d.in_force ? ` (version ${d.in_force.version})` : " (the study's starting settings: nothing published yet)"}. Only the Database Programmer changes it${d.may_approve ? "; you approve or reject each version they submit, under Go-live check" : ""}.`
          : `Set up how study ${d.study} runs. Changes go to a draft; you submit the draft and a second person approves it as a new version for new cases. Cases already in progress keep their version unless you move them (History).`}
      </p>
      <Group gap="sm" mb="md">
        <span className={`status ${d.ready ? "good" : "bad"}`}>{d.ready ? "Ready to go live" : "Not ready to go live"}</span>
        <Quiet>
          {d.in_force ? `Version ${d.in_force.version} in force since ${timeWords(d.in_force.at)}, by ${d.in_force.by}.` : "No version published yet."}
          {d.pending ? ` Version ${nextVersion} is waiting for approval.` : !ro && d.draft_changed && d.in_force ? " The draft has changes not yet approved." : ""}
        </Quiet>
      </Group>

      <Tabs value={tab} onChange={setTab} keepMounted={false}>
        <Tabs.List className="setup-tabs">
          {TABS.map((t) => (
            <Tabs.Tab key={t.key} value={t.key} rightSection={blockingOn(t.key) ? <span className="tab-count">{blockingOn(t.key)}</span> : null}>
              {t.label}
            </Tabs.Tab>
          ))}
        </Tabs.List>

        <Tabs.Panel value="forms" pt="md">
          <Quiet>The study's forms are built and published under Study forms. Choose the form each step uses under Flow steps.</Quiet>
          {d.forms.length === 0 ? (
            <Empty>The study has no forms yet.</Empty>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Form</th>
                  <th>Kind</th>
                  <th>Published</th>
                </tr>
              </thead>
              <tbody>
                {d.forms.map((f) => (
                  <tr key={f.id}>
                    <td>
                      <strong>{f.title || f.id}</strong>
                      <div className="quiet">{f.id}</div>
                    </td>
                    <td>{d.words.forms[f.kind] ?? f.kind}</td>
                    <td>{f.version ? `Version ${f.version}` : "Draft only"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {!ro && (
            <Button component={Link} to="/forms" variant="default" mt="md">
              Open Study forms
            </Button>
          )}
        </Tabs.Panel>

        <Tabs.Panel value="flow" pt="md">
          <Quiet>The steps after intake and de-identification, in the order the engine runs them.</Quiet>
          <table className="table">
            <thead>
              <tr>
                <th>Step</th>
                <th>On</th>
                <th>Form</th>
              </tr>
            </thead>
            <tbody>
              {flow.steps.map((s, i) => {
                const always = d.words.always_on[s.key];
                const kind = STEP_FORM[s.key];
                return (
                  <tr key={s.key}>
                    <td>
                      <strong>
                        {i + 1}. {d.words.steps[s.key]}
                      </strong>
                      {always && <div className="quiet">{always}</div>}
                    </td>
                    <td>
                      <Switch
                        aria-label={`${d.words.steps[s.key]} on`}
                        checked={s.on}
                        disabled={ro || Boolean(always)}
                        onChange={(e) => {
                          const on = e.currentTarget.checked;
                          put("flow", { ...flow, steps: flow.steps.map((x) => (x.key === s.key ? { ...x, on } : x)) });
                        }}
                      />
                    </td>
                    <td>
                      {kind ? (
                        <Select
                          aria-label={`Form for ${d.words.steps[s.key]}`}
                          data={formOptions(kind)}
                          value={s.form_id}
                          placeholder={kind === "safety_assessment" ? "None: the Quality Check asks for no assessment" : `The latest published ${d.words.forms[kind].toLowerCase()}`}
                          clearable
                          disabled={ro}
                          onChange={(v) => put("flow", { ...flow, steps: flow.steps.map((x) => (x.key === s.key ? { ...x, form_id: v } : x)) })}
                        />
                      ) : (
                        <span className="quiet">No form</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {flow.steps.find((s) => s.key === "adjudication_required")?.on && (
            <section className="section">
              <h3 className="subhead">When is adjudication required?</h3>
              <Quiet>A case that passes these rules goes to adjudication; any other closes after the safety assessment, reviewed but not adjudicated.</Quiet>
              <Select
                label="The case is adjudicated when"
                data={[
                  { value: "all", label: "all of these pass" },
                  { value: "any", label: "any of these passes" },
                ]}
                value={flow.required_match}
                allowDeselect={false}
                disabled={ro}
                onChange={(v) => v && put("flow", { ...flow, required_match: v })}
                w={260}
                mb="sm"
              />
              <RuleList rules={flow.required_rules} set={(rs) => put("flow", { ...flow, required_rules: rs })} fields={d.rule_fields} lists={listNames} readOnly={ro} prefix="A" />
            </section>
          )}
          <SaveBar section="flow" />
        </Tabs.Panel>

        <Tabs.Panel value="qualification" pt="md">
          <Quiet>Which reported AEs become cases. Each AE record, merged with the subject's demographics, is tested against these rules; every record not taken is logged with the rules it failed.</Quiet>
          <Select
            label="An AE becomes a case when"
            data={[
              { value: "all", label: "all of these pass" },
              { value: "any", label: "any of these passes" },
            ]}
            value={q.match}
            allowDeselect={false}
            disabled={ro}
            onChange={(v) => v && put("qualification", { ...q, match: v })}
            w={260}
            mb="sm"
          />
          <RuleList rules={q.rules} set={(rs) => put("qualification", { ...q, rules: rs })} fields={d.rule_fields} lists={listNames} readOnly={ro} />
          <h3 className="subhead">Code lists</h3>
          <Quiet>Named lists that a rule can test against, for example the preferred-term codes that are adjudicated.</Quiet>
          <Stack gap="sm">
            {Object.entries(q.lists).map(([name, codes]) => (
              <Group key={name} align="flex-end" wrap="nowrap">
                <TextInput label="List" value={name} readOnly w={200} />
                <TagsInput
                  label="Codes"
                  value={codes}
                  readOnly={ro}
                  onChange={(v) => put("qualification", { ...q, lists: { ...q.lists, [name]: v } })}
                  style={{ flex: 1 }}
                />
                {!ro && (
                  <Button
                    variant="subtle"
                    color="red"
                    onClick={() => {
                      const { [name]: _gone, ...rest } = q.lists;
                      put("qualification", { ...q, lists: rest });
                    }}
                  >
                    Remove
                  </Button>
                )}
              </Group>
            ))}
            {!ro && <NewList add={(name) => put("qualification", { ...q, lists: { ...q.lists, [name]: [] } })} taken={listNames} />}
          </Stack>
          <SaveBar section="qualification" />
        </Tabs.Panel>

        <Tabs.Panel value="assignment" pt="md">
          <Radio.Group label="How adjudicators are assigned" value={a.strategy} onChange={(v) => put("assignment", { ...a, strategy: v })}>
            <Stack gap="xs" mt="xs">
              {options(d.words.strategies).map((o) => (
                <Radio key={o.value} value={o.value} label={o.label} disabled={ro} />
              ))}
            </Stack>
          </Radio.Group>
          <p className="quiet">
            Each case has {a.adjudicators_per_case} adjudicators: the engine compares two independent reviews. An adjudicator affiliated with the case's site is never chosen. When an automatic
            strategy finds too few, the Data Manager is asked to assign by hand.
          </p>
          {a.strategy === "manual" && (
            <Checkbox.Group label="Who assigns by hand" value={a.manual_roles} onChange={(v) => put("assignment", { ...a, manual_roles: v })}>
              <Group mt="xs">
                {ROLE_WORDS.map((r) => (
                  <Checkbox key={r.value} value={r.value} label={r.label} disabled={ro} />
                ))}
              </Group>
            </Checkbox.Group>
          )}
          {(a.strategy === "by_site" || a.strategy === "by_rule") && (
            <>
              <h3 className="subhead">Pools</h3>
              {d.blinded && <Quiet>Who is in each pool is not shown to your role: adjudication is blinded.</Quiet>}
              <Stack gap="sm">
                {a.pools.map((p, i) => {
                  const setPool = (np: Pool) => put("assignment", { ...a, pools: a.pools.map((x, j) => (j === i ? np : x)) });
                  return (
                    <div key={i} className="rule-group">
                      <div className="study-details">
                        <TextInput label="Pool name" value={p.name} readOnly={ro} onChange={(e) => setPool({ ...p, name: e.currentTarget.value })} />
                        {a.strategy === "by_site" && (
                          <>
                            <MultiSelect label="Sites" data={d.sites} value={p.sites} disabled={ro} onChange={(v) => setPool({ ...p, sites: v })} />
                            <TagsInput label="Countries" value={p.countries} readOnly={ro} onChange={(v) => setPool({ ...p, countries: v })} />
                          </>
                        )}
                        {!d.blinded && (
                          <MultiSelect label="Adjudicators" data={adjudicatorOptions} value={p.adjudicators} disabled={ro} onChange={(v) => setPool({ ...p, adjudicators: v })} />
                        )}
                        {!ro && (
                          <Button variant="subtle" color="red" onClick={() => put("assignment", { ...a, pools: a.pools.filter((_, j) => j !== i) })}>
                            Remove pool
                          </Button>
                        )}
                      </div>
                    </div>
                  );
                })}
                {!ro && (
                  <div>
                    <Button
                      variant="default"
                      size="xs"
                      onClick={() => put("assignment", { ...a, pools: [...a.pools, { name: `Pool ${a.pools.length + 1}`, sites: [], countries: [], adjudicators: [] }] })}
                    >
                      Add a pool
                    </Button>
                  </div>
                )}
              </Stack>
            </>
          )}
          {a.strategy === "by_site" && d.sites.length > 0 && (
            <>
              <h3 className="subhead">Country of each site</h3>
              <Quiet>Needed only for pools chosen by country.</Quiet>
              <div className="study-details">
                {d.sites.map((s) => (
                  <TextInput
                    key={s}
                    label={`Site ${s}`}
                    value={a.site_countries[s] ?? ""}
                    readOnly={ro}
                    onChange={(e) => {
                      const c = e.currentTarget.value;
                      const rest = Object.fromEntries(Object.entries(a.site_countries).filter(([k]) => k !== s));
                      put("assignment", { ...a, site_countries: c ? { ...rest, [s]: c } : rest });
                    }}
                  />
                ))}
              </div>
            </>
          )}
          {a.strategy === "by_rule" && (
            <>
              <h3 className="subhead">Rules</h3>
              <Quiet>The first rule the case's AE record matches chooses the pool.</Quiet>
              <Stack gap="sm">
                {a.pool_rules.map((r, i) => {
                  const setRule = (nr: PoolRule) => put("assignment", { ...a, pool_rules: a.pool_rules.map((x, j) => (j === i ? nr : x)) });
                  return (
                    <Group key={i} align="flex-end" wrap="wrap">
                      <Select label="When" data={d.rule_fields} value={r.field || null} searchable disabled={ro} onChange={(v) => setRule({ ...r, field: v ?? "" })} />
                      <TextInput label="is" value={r.equals} readOnly={ro} onChange={(e) => setRule({ ...r, equals: e.currentTarget.value })} />
                      <Select label="Pool" data={pools} value={r.pool || null} disabled={ro} onChange={(v) => setRule({ ...r, pool: v ?? "" })} />
                      {!ro && (
                        <Button variant="subtle" color="red" onClick={() => put("assignment", { ...a, pool_rules: a.pool_rules.filter((_, j) => j !== i) })}>
                          Remove
                        </Button>
                      )}
                    </Group>
                  );
                })}
                {!ro && (
                  <div>
                    <Button variant="default" size="xs" onClick={() => put("assignment", { ...a, pool_rules: [...a.pool_rules, { field: "", equals: "", pool: pools[0] ?? "" }] })}>
                      Add a rule
                    </Button>
                  </div>
                )}
                <Select
                  label="When no rule matches"
                  data={pools}
                  value={a.default_pool}
                  placeholder="The Data Manager assigns by hand"
                  clearable
                  disabled={ro}
                  onChange={(v) => put("assignment", { ...a, default_pool: v })}
                  w={320}
                />
              </Stack>
            </>
          )}
          <SaveBar section="assignment" />
        </Tabs.Panel>

        <Tabs.Panel value="ai" pt="md">
          <Switch label="Use AI in this study" checked={ai.enabled} disabled={ro} onChange={(e) => put("ai", { ...ai, enabled: e.currentTarget.checked })} />
          <p className="quiet">
            Off, or a limit of 0, and no AI call is made: each AI step is done by hand, and the block is recorded. Leave a limit empty for no limit. Limits count per calendar month
            (UTC).
          </p>
          <div className="study-details">
            {(
              [
                ["study_calls_per_month", "Calls a month, whole study"],
                ["study_tokens_per_month", "Tokens a month, whole study"],
                ["user_calls_per_month", "Calls a month, each person"],
                ["user_tokens_per_month", "Tokens a month, each person"],
              ] as const
            ).map(([k, label]) => (
              <NumberInput
                key={k}
                label={label}
                min={0}
                allowNegative={false}
                allowDecimal={false}
                placeholder="No limit"
                value={ai[k] ?? ""}
                readOnly={ro}
                disabled={!ai.enabled}
                onChange={(v) => put("ai", { ...ai, [k]: v === "" ? null : Number(v) })}
              />
            ))}
          </div>
          <SaveBar section="ai" />
        </Tabs.Panel>

        <Tabs.Panel value="edc" pt="md">
          <div className="study-details">
            <Select label="Source system" data={options(d.words.edc)} value={edc.system} allowDeselect={false} disabled={ro} onChange={(v) => v && put("edc", { ...edc, system: v, frequency: v === "file_only" ? "manual" : edc.frequency })} />
          </div>
          {CONNECTED.includes(edc.system) && (
            <>
              <h3 className="subhead">Connection</h3>
              <Quiet>The names of the environment variables that hold the address, user and secret. The values stay in the server's environment (.env) and never appear here.</Quiet>
              <div className="study-details">
                {(
                  [
                    ["url_env", "Address variable", "RAVE_URL"],
                    ["user_env", "User variable", "RAVE_USER"],
                    ["secret_env", "Secret variable", "RAVE_SECRET"],
                  ] as const
                ).map(([k, label, eg]) => (
                  <TextInput key={k} label={label} placeholder={eg} value={edc[k] ?? ""} readOnly={ro} onChange={(e) => put("edc", { ...edc, [k]: e.currentTarget.value.toUpperCase() || null })} />
                ))}
              </div>
            </>
          )}
          {edc.system !== "file_only" && (
            <>
              <h3 className="subhead">Field mapping</h3>
              <Quiet>When the EDC names a field differently, map it to the AE form's variable. Fields with the import template's names need no mapping.</Quiet>
              <Stack gap="xs">
                {Object.entries(edc.field_map).map(([from, to], i) => (
                  <Group key={i} align="flex-end" wrap="nowrap">
                    <TextInput
                      label="EDC field"
                      value={from}
                      readOnly={ro}
                      onChange={(e) => {
                        const entries = Object.entries(edc.field_map);
                        entries[i] = [e.currentTarget.value, to];
                        put("edc", { ...edc, field_map: Object.fromEntries(entries) });
                      }}
                    />
                    <Select
                      label="AE form variable"
                      data={d.variables.map((v) => ({ value: v.id, label: `${v.id}: ${v.label}` }))}
                      value={to || null}
                      searchable
                      disabled={ro}
                      onChange={(v) => put("edc", { ...edc, field_map: { ...edc.field_map, [from]: v ?? "" } })}
                    />
                    {!ro && (
                      <Button
                        variant="subtle"
                        color="red"
                        onClick={() => put("edc", { ...edc, field_map: Object.fromEntries(Object.entries(edc.field_map).filter(([k]) => k !== from)) })}
                      >
                        Remove
                      </Button>
                    )}
                  </Group>
                ))}
                {!ro && (
                  <div>
                    <Button
                      variant="default"
                      size="xs"
                      disabled={"" in edc.field_map}
                      onClick={() => put("edc", { ...edc, field_map: { ...edc.field_map, "": "" } })}
                    >
                      Map a field
                    </Button>
                  </div>
                )}
                {d.variables.length === 0 && <Quiet>Publish the AE form first: its variables are what EDC fields map to.</Quiet>}
              </Stack>
              <h3 className="subhead">When to pull</h3>
              <Radio.Group value={edc.frequency} onChange={(v) => put("edc", { ...edc, frequency: v })}>
                <Stack gap="xs">
                  {options(d.words.frequencies).map((o) => (
                    <Radio key={o.value} value={o.value} label={o.label} disabled={ro} />
                  ))}
                </Stack>
              </Radio.Group>
              {edc.frequency === "minutes" && (
                <NumberInput label="Every (minutes)" min={1} max={1440} allowDecimal={false} value={edc.every_minutes} readOnly={ro} onChange={(v) => put("edc", { ...edc, every_minutes: Number(v) || 1 })} w={200} mt="sm" />
              )}
              {edc.frequency === "daily" && (
                <TextInput label="At (HH:MM, UTC)" value={edc.daily_at} readOnly={ro} onChange={(e) => put("edc", { ...edc, daily_at: e.currentTarget.value })} w={200} mt="sm" />
              )}
              {edc.frequency === "webhook" && <Quiet>The EDC calls /api/edc/{d.study}/webhook with the token set in ADJUD_EDC_WEBHOOK_TOKEN.</Quiet>}
            </>
          )}
          <SaveBar section="edc" />
        </Tabs.Panel>

        <Tabs.Panel value="golive" pt="md">
          {d.check.length === 0 ? (
            <Empty>Nothing to fix: the study is ready to go live.</Empty>
          ) : (
            <ul className="findings">
              {d.check.map((f, i) => (
                <li key={i} className={f.blocking ? "blocking" : "warning"}>
                  <strong>{f.blocking ? "Must fix" : "Check"}</strong> · {TABS.find((t) => t.key === f.tab)?.label}: {f.text}
                </li>
              ))}
            </ul>
          )}
          {(!ro || d.may_approve) && d.pending && (
            <section className="section">
              <h3 className="subhead">Version {nextVersion} is waiting for approval</h3>
              <Quiet>
                Submitted by {d.pending.by} {timeWords(d.pending.at)}. Why: {d.pending.reason}
              </Quiet>
              <ul className="findings">
                {d.pending.changes.map((c, i) => (
                  <li key={i}>
                    {c.setting}: {JSON.stringify(c.old)} → {JSON.stringify(c.new)}
                  </li>
                ))}
              </ul>
              {d.pending.mine ? (
                <>
                  <Quiet>A second person with set-up rights approves it: not you (CFG-02).</Quiet>
                  <Group mt="sm">
                    <Button variant="default" onClick={() => send("withdraw", "/study-config/withdraw", {})}>
                      Withdraw the submission
                    </Button>
                  </Group>
                </>
              ) : (
                <>
                  <Group align="flex-end" mt="sm">
                    <TextInput
                      label="Takes effect (UTC, optional)"
                      description="Leave empty for now; else a later date and time, e.g. 2027-01-04T09:00"
                      value={effective}
                      onChange={(e) => setEffective(e.currentTarget.value)}
                      w={320}
                    />
                    <Button
                      onClick={async () => {
                        if (await send("approve", "/study-config/approve", { effective_from: effective.trim() || null })) setEffective("");
                      }}
                    >
                      Approve version {nextVersion}
                    </Button>
                  </Group>
                  <Group align="flex-end" mt="sm">
                    <TextInput label="Why it goes back" value={rejectWhy} onChange={(e) => setRejectWhy(e.currentTarget.value)} style={{ flex: 1 }} maxLength={200} />
                    <Button
                      variant="default"
                      disabled={!rejectWhy.trim()}
                      onClick={async () => {
                        if (await send("approve", "/study-config/reject", { reason: rejectWhy })) setRejectWhy("");
                      }}
                    >
                      Reject
                    </Button>
                  </Group>
                </>
              )}
              {(error?.where === "approve" || error?.where === "withdraw") && (
                <Alert color="red" variant="light" mt="sm">
                  {error.text}
                </Alert>
              )}
            </section>
          )}
          {!ro && !d.pending && (
            <section className="section">
              <h3 className="subhead">Submit version {nextVersion} for approval</h3>
              <Quiet>A second person with set-up rights approves it; then new cases run on it. Cases in progress keep theirs.</Quiet>
              {d.approvers < 2 && (
                <Alert color="yellow" variant="light" mt="sm">
                  Only one person in this study can approve set-up changes. Add the Admin or a second Database Programmer to the study under Study details first.
                </Alert>
              )}
              <Group align="flex-end">
                <TextInput label="Why this version" value={reason} onChange={(e) => setReason(e.currentTarget.value)} style={{ flex: 1 }} maxLength={200} />
                <Button
                  disabled={!d.ready || !d.draft_changed || !reason.trim() || Object.keys(edits).length > 0}
                  onClick={async () => {
                    if (await send("publish", "/study-config/submit", { reason })) setReason("");
                  }}
                >
                  Submit version {nextVersion} for approval
                </Button>
              </Group>
              {Object.keys(edits).length > 0 && <Quiet>Save or discard the changes on the other tabs first.</Quiet>}
              {!d.draft_changed && <Quiet>The draft is the newest version: change something first.</Quiet>}
              {error?.where === "publish" && (
                <Alert color="red" variant="light" mt="sm">
                  {error.text}
                </Alert>
              )}
            </section>
          )}
          {(!ro || d.may_approve) && note && error === null && Object.keys(edits).length === 0 && <span className="status good">{note}</span>}
        </Tabs.Panel>

        <Tabs.Panel value="history" pt="md">
          <History setup={d} />
        </Tabs.Panel>
      </Tabs>
      {ro && (
        <p className="quiet" style={{ marginTop: "2rem" }}>
          <Anchor component={Link} to="/tasks">
            Back to my tasks
          </Anchor>
        </p>
      )}
    </>
  );
}

function NewList({ add, taken }: { add: (name: string) => void; taken: string[] }) {
  const [name, setName] = useState("");
  const clean = name.trim().replace(/\s+/g, "_");
  return (
    <Group align="flex-end">
      <TextInput label="New list" placeholder="adjudicable_pts" value={name} onChange={(e) => setName(e.currentTarget.value)} />
      <Button
        variant="default"
        disabled={!clean || taken.includes(clean)}
        onClick={() => {
          add(clean);
          setName("");
        }}
      >
        Add the list
      </Button>
    </Group>
  );
}

/** The versions, every change with who, when and why, and (for the set-up roles) moving a case
 * in progress to another version. */
function History({ setup }: { setup: Setup }) {
  const qc = useQueryClient();
  const audit = useQuery({ queryKey: ["study-config-audit", setup.study], queryFn: () => api<{ entries: Entry[] }>("/study-config/audit") });
  const cases = useQuery({
    queryKey: ["study-config-cases", setup.study],
    queryFn: () => api<{ cases: { case_id: string; state: string; version: number | null }[] }>("/study-config/cases"),
    enabled: setup.may_edit,
  });
  const [moving, setMoving] = useState<{ case_id: string; to: string | null; reason: string } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const versions = setup.versions.map((v) => ({ value: String(v.version), label: `Version ${v.version}` }));

  return (
    <Stack gap="xl">
      <section>
        <h3 className="subhead">Versions</h3>
        {setup.versions.length === 0 ? (
          <Empty>No version published yet: the study runs on its starting settings.</Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Version</th>
                <th>Approved</th>
                <th>Submitted by</th>
                <th>Approved by</th>
                <th>In force from</th>
                <th>Why</th>
              </tr>
            </thead>
            <tbody>
              {[...setup.versions].reverse().map((v) => (
                <tr key={v.version}>
                  <td className="num">{v.version}</td>
                  <td style={{ whiteSpace: "nowrap" }}>{timeWords(v.at)}</td>
                  <td>{v.by}</td>
                  <td>{v.approved_by ?? "Not needed then"}</td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    {timeWords(v.effective_from)}
                    {v.in_force ? " (in force)" : v.scheduled ? " (scheduled)" : ""}
                  </td>
                  <td>{v.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {setup.may_edit && (
        <section>
          <h3 className="subhead">Cases in progress</h3>
          <Quiet>A case keeps the version it started on. Move it only with a reason: the move is recorded in the case and here.</Quiet>
          {cases.isLoading ? (
            <Loading what="the cases" />
          ) : !cases.data?.cases.length ? (
            <Empty>No case in progress.</Empty>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Case</th>
                  <th>Stage</th>
                  <th>Runs on</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {cases.data.cases.map((c) => (
                  <tr key={c.case_id}>
                    <td style={{ whiteSpace: "nowrap" }}>{c.case_id}</td>
                    <td>{c.state}</td>
                    <td>{c.version ? `Version ${c.version}` : "Starting settings"}</td>
                    <td>
                      {moving?.case_id === c.case_id ? (
                        <Group align="flex-end" wrap="wrap" gap="xs">
                          <Select aria-label="Move to" data={versions.filter((v) => v.value !== String(c.version))} value={moving.to} onChange={(v) => setMoving({ ...moving, to: v })} w={140} />
                          <TextInput aria-label="Why" placeholder="Why" value={moving.reason} onChange={(e) => setMoving({ ...moving, reason: e.currentTarget.value })} />
                          <Button
                            size="xs"
                            disabled={!moving.to || !moving.reason.trim()}
                            onClick={async () => {
                              try {
                                const r = await api<{ message: string }>("/study-config/migrate", {
                                  body: { case_id: c.case_id, to: Number(moving.to), reason: moving.reason },
                                });
                                setMsg({ ok: true, text: r.message });
                                setMoving(null);
                                qc.invalidateQueries({ queryKey: ["study-config-cases"] });
                                qc.invalidateQueries({ queryKey: ["study-config-audit"] });
                              } catch (e) {
                                setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
                              }
                            }}
                          >
                            Move
                          </Button>
                          <Button size="xs" variant="subtle" color="gray.8" onClick={() => setMoving(null)}>
                            Cancel
                          </Button>
                        </Group>
                      ) : (
                        <Button size="xs" variant="default" disabled={versions.length === 0} onClick={() => setMoving({ case_id: c.case_id, to: null, reason: "" })}>
                          Move to another version
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {msg && (
            <Alert color={msg.ok ? "green" : "red"} variant="light" mt="sm">
              {msg.text}
            </Alert>
          )}
        </section>
      )}

      <section>
        <h3 className="subhead">Every change</h3>
        {audit.isLoading ? (
          <Loading what="the changes" />
        ) : !audit.data?.entries.length ? (
          <Empty>No change yet.</Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>When</th>
                <th>Who</th>
                <th>What</th>
              </tr>
            </thead>
            <tbody>
              {audit.data.entries.map((e, i) => (
                <tr key={i}>
                  <td style={{ whiteSpace: "nowrap" }}>{timeWords(e.at)}</td>
                  <td>{e.by}</td>
                  <td>
                    <strong>
                      {e.what}
                      {e.section ? `: ${e.section}` : ""}
                      {e.version ? ` ${e.version}` : ""}
                      {e.case ? ` (${e.case}, ${e.from ? `version ${e.from}` : "starting settings"} → version ${e.to})` : ""}
                    </strong>
                    {e.reason && <div>Why: {e.reason}</div>}
                    {e.changes.length > 0 && (
                      <ul className="changes">
                        {e.changes.slice(0, 12).map((c, j) => (
                          <li key={j}>
                            {c.setting}: {show(c.old)} → {show(c.new)}
                          </li>
                        ))}
                        {e.changes.length > 12 && <li>and {e.changes.length - 12} more</li>}
                      </ul>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </Stack>
  );
}
