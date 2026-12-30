import { useRef, useState } from "react";
import { Alert, Button, Section } from "@aadi/web-ui";
import { api, ApiError, type ImportReport } from "./api";

/** Admin / HR: add many people from an Excel file. Download the template, fill it in, check it, then upload. All-or-nothing: any problem and nobody is added. */
export default function EmployeeUpload({ onDone, onCancel }: { onDone: (msg: string) => void; onCancel: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [report, setReport] = useState<ImportReport | null>(null);

  const run = async (dry: boolean) => {
    if (!file) return;
    setBusy(true); setErr("");
    try {
      const r = await api.importEmployees(file, dry);
      setReport(r);
      if (r.imported) onDone(`${r.created} ${r.created === 1 ? "person" : "people"} added.` + (r.identity_issues?.length ? ` ${r.identity_issues.length} could not be invited through Aadi Identity.` : ""));
    } catch (e) { setErr((e as ApiError).message); setReport(null); } finally { setBusy(false); }
  };
  const th = { textAlign: "left", padding: "4px 16px 4px 0", whiteSpace: "nowrap" } as const;
  const wide = { ...th, whiteSpace: "normal", minWidth: 280 } as const;
  const tbl = { marginTop: 8, borderCollapse: "collapse", fontSize: 14, width: "100%", tableLayout: "auto" } as const;
  return (
    <Section title="Upload employees from Excel">
      <ol style={{ margin: "8px 0 16px", paddingLeft: 20, lineHeight: 1.7 }}>
        <li><a href="/api/employees/import/template" download>Download the Excel template</a>. Red headings are mandatory, grey ones are optional. Role, designation and type are drop-downs.</li>
        <li>Fill in one person per row (up to 200). Existing people are never changed; a new department name is created for you.</li>
        <li>Choose the file and press <b>Check file</b>. Nothing is saved by a check.</li>
        <li>When the check is clean, press <b>Upload</b>. Each new person gets an invitation by email.</li>
      </ol>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <input ref={input} type="file" accept=".xlsx" aria-label="Excel file" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setReport(null); setErr(""); }} />
        <Button variant="secondary" loading={busy} disabled={!file} onClick={() => run(true)}>Check file</Button>
        <Button loading={busy} disabled={!file || !report?.ok || report.imported} onClick={() => run(false)}>Upload</Button>
        <Button variant="text" onClick={onCancel}>Close</Button>
      </div>
      {err && <Alert severity="error">{err}</Alert>}
      {report && !report.ok && (
        <>
          <Alert severity="error">{`${report.with_errors} of ${report.total} rows have problems. Nobody was added. Fix the file and check it again.`}</Alert>
          <table style={tbl} aria-label="Problems found">
            <thead><tr><th style={th}>Row</th><th style={th}>Email</th><th style={wide}>Problem</th></tr></thead>
            <tbody>{report.errors.map((e) => <tr key={e.row} style={{ verticalAlign: "top" }}><td style={th}>{e.row}</td><td style={th}>{e.email}</td><td style={wide}>{e.problems.join(" ")}</td></tr>)}</tbody>
          </table>
        </>
      )}
      {report?.ok && !report.imported && (
        <>
          <Alert severity="success">{`The file is clean: ${report.total} ${report.total === 1 ? "person" : "people"} ready to add.` + (report.new_departments.length ? ` New departments to be created: ${report.new_departments.join(", ")}.` : "")}</Alert>
          <table style={tbl} aria-label="Preview">
            <thead><tr><th style={th}>Row</th><th style={th}>Name</th><th style={th}>Email</th><th style={th}>Role</th><th style={th}>Department</th><th style={th}>Joining</th></tr></thead>
            <tbody>{report.preview.map((p) => <tr key={p.row}><td style={th}>{p.row}</td><td style={th}>{p.name}</td><td style={th}>{p.email}</td><td style={th}>{p.role}</td><td style={th}>{p.department}</td><td style={th}>{p.joining_date}</td></tr>)}</tbody>
          </table>
          {report.total > report.preview.length && <p>…and {report.total - report.preview.length} more.</p>}
        </>
      )}
      {report?.imported && report.identity_issues?.length ? (
        <Alert severity="warning">{"They were added here, but Aadi Identity did not accept: " + report.identity_issues.map((i) => `${i.email} (${i.message})`).join("; ")}</Alert>
      ) : null}
    </Section>
  );
}
