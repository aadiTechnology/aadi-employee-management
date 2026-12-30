import { Alert, Button, ButtonRow, FormGrid, Section, TextField } from "@aadi/web-ui";
import { Employee, Me } from "./api";

const fmtDate = (iso: string | null) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }) : "Not set");

/** The signed-in person's own record, read-only: ID, name, designation, department and joining date. */
export default function ProfilePage({ me, employee, failed, onPayslips }: { me: Me; employee: Employee | null; failed: boolean; onPayslips?: () => void }) {
  if (failed) return <Alert severity="error">Your profile could not be loaded. Please try again.</Alert>;
  if (!employee) return <p>Loading...</p>;
  const rows: [string, string][] = [
    ["Employee ID", employee.employee_code || "Not set"],
    ["Name", employee.name || me.name],
    ["Designation", employee.designation || "Not set"],
    ["Department", employee.department || "Not set"],
    ["Joining date", fmtDate(employee.joining_date)],
  ];
  return (
    <Section title="My profile" id="profile">
      <FormGrid min={240}>
        {rows.map(([label, value]) => <TextField key={label} label={label} value={value} onChange={() => undefined} disabled />)}
      </FormGrid>
      {onPayslips && <ButtonRow><Button variant="secondary" onClick={onPayslips}>My payslips</Button></ButtonRow>}
    </Section>
  );
}
