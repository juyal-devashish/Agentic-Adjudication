import { BarChart, LineChart } from "@mantine/charts";
import "@mantine/charts/styles.css";
import { Anchor, NumberInput, Select, Title } from "@mantine/core";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Empty, ErrorNote, Loading, Quiet } from "../components/states";
import { api, ApiError, type Session } from "../lib/api";
import { useOpenStudy } from "../lib/studies";
import { dateWords, plural, timeWords } from "../lib/words";

type Option = { value: string; label: string };
type Board = {
  studies: Option[];
  study: string;
  stuck_days: number;
  as_of: string;
  kpis: { key: string; label: string; hint: string; value: number }[];
  stages: { stage: string; cases: number }[];
  series: { date: string; created: number; closed: number; cases: number; ended: number }[];
  stuck: { case_id: string; study: string; stage: string; state: string; since: string; days: number }[];
  workload: { user: string; name: string; open_reviews: number; chosen: number }[];
};

// Validated with the dataviz palette checks (light surface): adjacent ΔE 27 under CVD.
const CREATED = "#2754c5";
const CLOSED = "#c2470a";
const ALL = "all";

function NumbersTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <details className="chart-table">
      <summary>Show the numbers as a table</summary>
      <table className="table">
        <thead>
          <tr>
            {head.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={String(r[0])}>
              {r.map((c, i) => (
                <td key={i}>{c}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** The Data Manager's dashboard: how many cases, which stage each is at, what is stuck, and
 * each adjudicator's open work, over the studies where they are the Data Manager. Case IDs and
 * counts only. Every number comes from the case records (adjud/dashboard.py). */
export function Dashboard({ session }: { session: Session }) {
  const [study, setStudy] = useState(ALL);
  const [days, setDays] = useState(7);
  const mine = session.person.role === "data_manager";
  const openStudy = useOpenStudy();
  const board = useQuery({
    queryKey: ["dashboard", study, days],
    queryFn: () => api<Board>(`/dashboard?${new URLSearchParams({ study, stuck_days: String(days) })}`),
    enabled: mine,
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
    retry: (n, e) => !(e instanceof ApiError && e.status === 403) && n < 1,
  });

  if (!mine) {
    // The API refuses it too (403); this only saves asking.
    return (
      <>
        <Title order={1} className="page-title">
          Dashboard
        </Title>
        <p className="lede">The dashboard is for the Data Manager. In this study you are the {session.person.role_words}.</p>
      </>
    );
  }
  if (board.isLoading) return <Loading what="the dashboard" />;
  if (board.isError) return <ErrorNote error={board.error} retry={() => board.refetch()} />;
  const d = board.data!;
  const total = d.kpis.find((k) => k.key === "total")?.value ?? 0;
  const many = d.studies.length > 1;

  return (
    <>
      <Title order={1} className="page-title">
        Dashboard
      </Title>
      <p className="lede">
        The cases of {study === ALL ? (many ? "your studies" : "your study") : `study ${study}`}, as of{" "}
        {timeWords(d.as_of)}. Every number is counted from the case records.
      </p>

      <div className="dash-filters">
        {many && (
          <Select
            label="Study"
            data={[{ value: ALL, label: "All your studies" }, ...d.studies]}
            value={study}
            allowDeselect={false}
            onChange={(v) => v && setStudy(v)}
          />
        )}
        <NumberInput
          label="Stuck after (days)"
          description="A case counts as stuck when it has been in one stage longer than this."
          min={0}
          max={365}
          value={days}
          onChange={(v) => typeof v === "number" && v >= 0 && v <= 365 && setDays(Math.floor(v))}
        />
      </div>

      <div className="kpis">
        {d.kpis.map((k) => (
          <div className="kpi" key={k.key}>
            <div className="kpi-value">{k.value}</div>
            <div className="kpi-label">{k.label}</div>
            <div className="kpi-hint">{k.hint}</div>
          </div>
        ))}
      </div>

      {total === 0 ? (
        <section className="section">
          <Empty>
            There are no cases yet. They appear here once AE records are imported and a record qualifies for
            adjudication.
          </Empty>
        </section>
      ) : (
        <div className="dash-charts">
          <section className="section">
            <h2>Cases by stage</h2>
            <Quiet>Each case is in exactly one stage.</Quiet>
            <BarChart
              h={d.stages.length * 32}
              data={d.stages}
              dataKey="stage"
              orientation="vertical"
              series={[{ name: "cases", label: "Cases", color: CREATED }]}
              yAxisProps={{ width: 210 }}
              xAxisProps={{ domain: [0, "dataMax + 1"] }}
              withXAxis={false}
              gridAxis="none"
              withBarValueLabel
              valueFormatter={(v) => String(v)}
              valueLabelProps={{ position: "right", fill: "var(--ink)", fontSize: 12 }}
              barProps={{ radius: 4 }}
              tooltipAnimationDuration={0}
            />
            <NumbersTable head={["Stage", "Cases"]} rows={d.stages.map((s) => [s.stage, s.cases])} />
          </section>

          <section className="section">
            <h2>Cases created and closed over time</h2>
            <Quiet>
              At the end of each day
              {d.series.length > 0 &&
                ` from ${dateWords(d.series[0].date)} to ${dateWords(d.series[d.series.length - 1].date)}`}
              : all cases created so far, and how many of them were closed or withdrawn. The gap between the lines is
              the cases open that day. A re-adjudication reopens a closed case.
            </Quiet>
            <LineChart
              h={240}
              data={d.series.map((p) => ({ day: dateWords(p.date), cases: p.cases, ended: p.ended }))}
              dataKey="day"
              series={[
                { name: "cases", label: "Created", color: CREATED },
                { name: "ended", label: "Closed or withdrawn", color: CLOSED },
              ]}
              withLegend
              legendProps={{ verticalAlign: "top" }}
              curveType="linear"
              strokeWidth={2}
              withDots={false}
              yAxisProps={{ allowDecimals: false }}
              gridAxis="y"
              tooltipAnimationDuration={0}
            />
            <NumbersTable
              head={["Day", "Created that day", "Closed that day", "All cases", "Closed or withdrawn", "Open"]}
              rows={d.series
                .filter((p) => p.created || p.closed || p === d.series[d.series.length - 1])
                .map((p) => [dateWords(p.date), p.created, p.closed, p.cases, p.ended, p.cases - p.ended])}
            />
          </section>
        </div>
      )}

      <section className="section">
        <h2>Stuck cases</h2>
        <Quiet>Open cases in the same stage for more than {plural(d.stuck_days, "day")}, longest first in each stage.</Quiet>
        {d.stuck.length === 0 ? (
          <Empty>No open case has been in its stage for more than {plural(d.stuck_days, "day")}.</Empty>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Case</th>
                  <th>Stage</th>
                  <th>Status</th>
                  <th>In this stage since</th>
                  <th>Days</th>
                </tr>
              </thead>
              <tbody>
                {d.stuck.map((c) => (
                  <tr key={c.case_id}>
                    <td style={{ whiteSpace: "nowrap" }}>
                      <Anchor
                        component={Link}
                        to={`/cases/${c.case_id}`}
                        onClick={(e) => {
                          // A case of another of the person's studies opens in that study (P-67)
                          if (c.study === session.study) return;
                          e.preventDefault();
                          void openStudy(c.study, `/cases/${c.case_id}`);
                        }}
                      >
                        {c.case_id}
                      </Anchor>
                    </td>
                    <td>{c.stage}</td>
                    <td>{c.state}</td>
                    <td>{timeWords(c.since)}</td>
                    <td className="num">{c.days}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="section">
        <h2>Adjudicator workload</h2>
        <Quiet>How many reviews each adjudicator holds. Counts only: what anyone answered stays blind.</Quiet>
        {d.workload.length === 0 ? (
          <Empty>No adjudicator is a member of {study === ALL ? "your studies" : `study ${study}`} yet.</Empty>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Adjudicator</th>
                <th className="num">Open reviews</th>
                <th className="num">Chosen, reviews not started</th>
              </tr>
            </thead>
            <tbody>
              {d.workload.map((w) => (
                <tr key={w.user}>
                  <td>{w.name}</td>
                  <td className="num">{w.open_reviews}</td>
                  <td className="num">{w.chosen}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
