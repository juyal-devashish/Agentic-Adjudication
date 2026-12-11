import { Button } from "@mantine/core";
import type { CaseHead } from "../lib/api";
import { dateWords } from "../lib/words";
import { StatusWord } from "./states";

/** The case's cover sheet: number, event, key facts, the rail and the next step. */
export function CaseCover({ head, tab, onAction }: { head: CaseHead; tab: string; onAction: (tab: string) => void }) {
  const { rail } = head;
  return (
    <header className="cover">
      <p className="case-id">Case {head.id}</p>
      <h1 className="case-title">{head.title}</h1>
      <dl className="facts">
        {head.facts.map((f) => (
          <div key={f.label}>
            <dt>{f.label}</dt>
            <dd>
              <StatusWord word={f.value} ink={f.ink} />
              {f.since && <span className="quiet"> since {dateWords(f.since)}</span>}
            </dd>
          </div>
        ))}
      </dl>
      <ol className={`rail${rail.withdrawn ? " off" : ""}`} aria-label="Case progress">
        {rail.steps.map((label, i) => (
          <li
            key={label}
            className={i === rail.now ? "now" : i < rail.now ? "done" : ""}
            aria-current={i === rail.now ? "step" : undefined}
          >
            {label}
          </li>
        ))}
      </ol>
      {rail.now >= 0 && (
        <p className="rail-now" aria-hidden="true">
          Step {rail.now + 1} of {rail.steps.length}: {rail.steps[rail.now]}
        </p>
      )}
      <div className="next">
        <span>{head.next}</span>
        {head.action && head.action.tab !== tab && <Button onClick={() => onAction(head.action!.tab)}>{head.action.label}</Button>}
      </div>
    </header>
  );
}
