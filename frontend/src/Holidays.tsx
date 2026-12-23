import { useCallback, useEffect, useState } from "react";
import { Alert, Button, ButtonRow, ConfirmDialog, DataTable, FormGrid, PromptDialog, Section, TextField } from "@aadi/web-ui";
import { api, ApiError, Holiday, Me } from "./api";

export default function HolidaysPage({ me }: { me: Me }) {
  const [year, setYear] = useState(new Date().getFullYear());
  const [rows, setRows] = useState<Holiday[]>([]);
  const [date, setDate] = useState("");
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [removing, setRemoving] = useState<Holiday | null>(null);
  const [err, setErr] = useState("");
  const [bulk, setBulk] = useState(false);
  const canManage = me.caps.includes("holidays.manage");
  const load = useCallback(() => api.holidays(year).then(setRows).catch((e) => setErr((e as ApiError).message)), [year]);
  useEffect(() => { load(); }, [load]);
  const run = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); } catch (e) { setErr((e as ApiError).message); } };
  // Several holidays at once, one per line: "2027-01-26, Republic Day". Lines that fail are listed; the others are added.
  const addMany = async (text: string) => {
    const failed: string[] = [];
    for (const line of text.split("\n").map((l) => l.trim()).filter(Boolean)) {
      const m = /^(\d{4}-\d{2}-\d{2})\s*[,;\t]\s*(.+)$/.exec(line);
      if (!m) { failed.push(`${line}: write it as 2027-01-26, Name`); continue; }
      try { await api.addHoliday(m[1], m[2].trim()); } catch (e) { failed.push(`${line}: ${(e as ApiError).message}`); }
    }
    await load();
    setErr(failed.join(" | "));
  };
  const startEdit = (h: Holiday) => { setEditing(h.id); setDate(h.date); setName(h.name); };
  const reset = () => { setEditing(null); setDate(""); setName(""); };
  return (
    <Section title="Holidays">
      <FormGrid min={160}><TextField label="Year" type="number" min={2000} max={2100} value={String(year)} onChange={(v) => setYear(Number(v) || year)} /></FormGrid>
      {canManage && (
        <>
          <FormGrid>
            <TextField label="Date" type="date" value={date} onChange={setDate} />
            <TextField label="Name" value={name} placeholder="Independence Day" onChange={setName} />
          </FormGrid>
          <ButtonRow>
            <Button disabled={!date || !name.trim()} onClick={() => run(async () => { if (editing) await api.updateHoliday(editing, { date, name }); else await api.addHoliday(date, name); reset(); })}>
              {editing ? "Save holiday" : "Add holiday"}
            </Button>
            {editing && <Button variant="text" onClick={reset}>Cancel</Button>}
            <Button variant="secondary" onClick={() => setBulk(true)}>Add several</Button>
          </ButtonRow>
        </>
      )}
      {err && <Alert severity="error">{err}</Alert>}
      <PromptDialog open={bulk} title="Add several holidays" label="One per line: 2027-01-26, Republic Day" submitLabel="Add" multiline
        onCancel={() => setBulk(false)} onSubmit={(t) => { setBulk(false); addMany(t); }} />
      <DataTable label="Holidays" rows={rows} getRowId={(h) => h.id} emptyMessage={`No holidays for ${year}.`} pageSize={50}
        columns={[
          { key: "date", header: "Date" }, { key: "weekday", header: "Day" }, { key: "name", header: "Holiday" },
          ...(canManage ? [{ key: "actions", header: "", render: (h: Holiday) => <><Button variant="text" onClick={() => startEdit(h)}>Edit</Button><Button variant="text" onClick={() => setRemoving(h)}>Remove</Button></> }] : []),
        ]} />
      <ConfirmDialog open={!!removing} danger title="Remove holiday" message={`Remove ${removing?.name ?? ""}?`} confirmLabel="Remove"
        onCancel={() => setRemoving(null)} onConfirm={() => { const h = removing; setRemoving(null); if (h) run(() => api.deleteHoliday(h.id)); }} />
    </Section>
  );
}
