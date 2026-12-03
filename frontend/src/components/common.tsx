import { Alert, Box, Chip, CircularProgress, Paper, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from "@mui/material";
import type { ReactNode } from "react";
import { problemMessage } from "../api/api";

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={2} sx={{ mb: 3 }}>
      <Box>
        <Typography variant="h4" component="h1">{title}</Typography>
        {subtitle && <Typography color="text.secondary" sx={{ mt: 0.5 }}>{subtitle}</Typography>}
      </Box>
      {action}
    </Stack>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <Stack alignItems="center" sx={{ py: 6 }} aria-live="polite">
      <CircularProgress aria-label={label} />
    </Stack>
  );
}

export function ErrorAlert({ error }: { error: unknown }) {
  if (!error) return null;
  return <Alert severity="error" sx={{ mb: 2 }}>{problemMessage(error)}</Alert>;
}

const COLORS: Record<string, "success" | "warning" | "error" | "info" | "default" | "primary"> = {
  ACTIVE: "success", ISSUED: "success", PAID: "success", SUCCEEDED: "success", SETTLED: "success", APPROVED: "success", INDEXED: "success",
  PUBLISHED: "success", READY: "success", PARTIALLY_APPROVED: "success", ACCEPTED: "primary", QUOTED: "info", OPEN: "warning", DUE: "warning",
  REFERRED: "warning", DOCS_PENDING: "warning", UNDER_REVIEW: "info", ASSESSED: "info", AWAITING_PAYMENT: "warning", PENDING: "warning",
  PENDING_APPROVAL: "warning", GRACE: "warning", OVERDUE: "error", DECLINED: "error", REJECTED: "error", FAILED: "error", LAPSED: "error",
  CANCELLED: "default", EXPIRED: "default", WITHDRAWN: "default", DRAFT: "default", HELD: "error",
};
export function StatusChip({ status }: { status: string }) {
  return <Chip size="small" label={status.replace(/_/g, " ")} color={COLORS[status] ?? "default"} variant={COLORS[status] ? "filled" : "outlined"} />;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export interface Column<T = any> {
  label: string;
  render: (row: T) => ReactNode;
  align?: "left" | "right";
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Row = any;
export function DataTable({ rows, columns, empty = "Nothing here yet", onRowClick }: { rows: Row[]; columns: Column<Row>[]; empty?: string; onRowClick?: (r: Row) => void }) {
  return (
    <TableContainer component={Paper}>
      <Table size="small">
        <TableHead>
          <TableRow>{columns.map((c) => <TableCell key={c.label} align={c.align}>{c.label}</TableCell>)}</TableRow>
        </TableHead>
        <TableBody>
          {rows.length === 0 && (
            <TableRow><TableCell colSpan={columns.length}><Typography color="text.secondary" sx={{ py: 2 }}>{empty}</Typography></TableCell></TableRow>
          )}
          {rows.map((r, i) => (
            <TableRow key={i} hover={!!onRowClick} onClick={() => onRowClick?.(r)} sx={{ cursor: onRowClick ? "pointer" : "default" }}>
              {columns.map((c) => <TableCell key={c.label} align={c.align}>{c.render(r)}</TableCell>)}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <Paper sx={{ p: 2.5, height: "100%" }}>
      <Typography variant="body2" color="text.secondary">{label}</Typography>
      <Typography variant="h5" sx={{ mt: 0.5 }}>{value ?? "-"}</Typography>
      {hint && <Typography variant="caption" color="text.secondary">{hint}</Typography>}
    </Paper>
  );
}

export const fmtDate = (s?: string | null) => (s ? new Date(s).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "-");
