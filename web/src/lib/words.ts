const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** 2026-03-14 -> 14 Mar 2026 (unambiguous for UK, German and US readers). */
export function dateWords(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  if (!m) return iso ?? "";
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
}

/** 2026-03-14T09:05:33Z -> 14 Mar 2026, 09:05 UTC */
export function timeWords(iso: string): string {
  const t = /T(\d{2}:\d{2})/.exec(iso);
  return t ? `${dateWords(iso)}, ${t[1]} UTC` : dateWords(iso);
}

export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n} ${n === 1 ? word : many}`;
}
