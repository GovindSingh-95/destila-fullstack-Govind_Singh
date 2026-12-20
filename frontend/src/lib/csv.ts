// Download rows as a CSV file (opens cleanly in Excel: UTF-8 with a byte-order mark).

export type Column = [key: string, label: string];

const cell = (v: unknown) => {
  const s = v == null ? "" : String(v);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

export function downloadCsv(filename: string, rows: Record<string, unknown>[], columns: Column[]) {
  const head = columns.map(([, label]) => cell(label)).join(",");
  const body = rows.map((r) => columns.map(([k]) => cell(r[k])).join(","));
  const blob = new Blob(["\ufeff" + [head, ...body].join("\r\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
