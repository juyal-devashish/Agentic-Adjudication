import type { ReactNode } from "react";

/** A plain reading table from rows of {column: value}. */
export function DataTable({ rows, empty }: { rows: Record<string, ReactNode>[]; empty: string }) {
  if (rows.length === 0) return <p className="measure">{empty}</p>;
  const cols = Object.keys(rows[0]);
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="table">
        <thead>
          <tr>
            {cols.map((c) => (
              <th key={c}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {cols.map((c) => (
                <td key={c}>{r[c] ?? ""}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
