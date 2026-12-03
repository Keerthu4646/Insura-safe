import { useState } from "react";
import {
  Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControl, FormControlLabel, InputLabel,
  MenuItem, Paper, Select, Stack, Tab, Tabs, TextField, Typography,
} from "@mui/material";
import { amount, hasRole, money, problemMessage, useGetQuery, useMutateMutation } from "../../api/api";
import { useAppSelector } from "../../app/store";
import { DataTable, ErrorAlert, Loading, PageHeader, Stat, StatusChip, fmtDate } from "../../components/common";
import { BarChart, ColumnSeries, DonutChart } from "../../components/charts";
import { ClaimAnalysis } from "./AdminPlus";
import Grid from "@mui/material/Grid2";

function useAction() {
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); setMsg({ ok: true, text: ok }); } catch (e) { setMsg({ ok: false, text: problemMessage(e) }); }
  };
  const banner = msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 2 }} onClose={() => setMsg(null)}>{msg.text}</Alert>;
  return { run, banner };
}

/* ---------------------------------------------------------------- dashboard */
export function AdminDashboard() {
  const { data, isLoading, error } = useGetQuery("/v1/admin/dashboard", { pollingInterval: 30000 });
  if (isLoading) return <Loading />;
  const k = data?.kpis;
  return (
    <>
      <PageHeader title="Operations dashboard" subtitle={`Roles: ${(data?.roles ?? []).join(", ")}`} />
      <ErrorAlert error={error} />
      <Grid container spacing={2}>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Pending approvals" value={data?.pending_approvals} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Referred proposals" value={data?.referred_proposals ?? "—"} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Open claims" value={data?.open_claims ?? "—"} hint={data?.claims_breaching_sla ? `${data.claims_breaching_sla} past SLA` : undefined} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="AI guardrail hits" value={data?.ai_guardrail_hits ?? "—"} /></Grid>
        {k && <>
          <Grid size={{ xs: 6, md: 3 }}><Stat label="GWP (month to date)" value={amount(k.gwp, k.currency)} /></Grid>
          <Grid size={{ xs: 6, md: 3 }}><Stat label="Policies in force" value={k.policies_in_force} /></Grid>
          <Grid size={{ xs: 6, md: 3 }}><Stat label="Quote → policy conversion" value={k.quote_conversion_pct != null ? `${k.quote_conversion_pct}%` : "—"} /></Grid>
          <Grid size={{ xs: 6, md: 3 }}><Stat label="Loss ratio" value={k.loss_ratio_pct != null ? `${k.loss_ratio_pct}%` : "—"} /></Grid>
          <Grid size={{ xs: 12, md: 7 }}>
            <Paper sx={{ p: 2 }}><Typography variant="subtitle1" fontWeight={600} sx={{ mb: 1 }}>GWP by product (month to date)</Typography>
              <BarChart title="GWP by product" data={(k.by_product ?? []).map((b: any) => ({ label: b.product_code, value: Number(b.gwp) }))} format={(v) => amount(v, k.currency)} /></Paper>
          </Grid>
          <Grid size={{ xs: 12, md: 5 }}>
            <Paper sx={{ p: 2 }}><Typography variant="subtitle1" fontWeight={600} sx={{ mb: 1 }}>Work in progress</Typography>
              <DonutChart title="Work in progress" data={Object.entries(data?.approvals_by_type ?? {}).map(([label, value]) => ({ label: label.replace(/_/g, " ").toLowerCase(), value: Number(value) }))
                .concat(data?.open_claims ? [{ label: "open claims", value: data.open_claims }] : [])} /></Paper>
          </Grid>
        </>}
      </Grid>
    </>
  );
}

/* ---------------------------------------------------------------- approvals */
export function ApprovalsPage() {
  const [status, setStatus] = useState("OPEN");
  const { data, isLoading } = useGetQuery(`/v1/admin/approvals?status=${status}`);
  const [mutate] = useMutateMutation();
  const [task, setTask] = useState<any>(null);
  const [form, setForm] = useState({ comment: "", loading_pct: "" });
  const { run, banner } = useAction();
  const decide = (decision: "APPROVE" | "REJECT") => run(() => mutate({ url: `/v1/admin/approvals/${task.id}/decide`, body: {
    decision, comment: form.comment, loading_pct: form.loading_pct ? Number(form.loading_pct) : undefined } }).unwrap().then(() => setTask(null)), `Task ${decision.toLowerCase()}d`);
  return (
    <>
      <PageHeader title="Approvals inbox" subtitle="Maker-checker: you can't approve your own changes" />
      {banner}
      <Tabs value={status} onChange={(_, v) => setStatus(v)} sx={{ mb: 2 }}>{["OPEN", "APPROVED", "REJECTED"].map((s) => <Tab key={s} value={s} label={s.toLowerCase()} />)}</Tabs>
      {isLoading ? <Loading /> : (
        <DataTable rows={data?.items ?? []} empty="Inbox zero." columns={[
          { label: "Type", render: (t) => t.type.replace(/_/g, " ").toLowerCase() },
          { label: "Summary", render: (t) => <><Typography variant="body2">{t.summary}</Typography>{t.details?.reasons && <Typography variant="caption" color="text.secondary">{t.details.reasons.join("; ")}</Typography>}</> },
          { label: "Role", render: (t) => t.required_role },
          { label: "Due", render: (t) => fmtDate(t.due_at) },
          { label: "Status", render: (t) => <StatusChip status={t.status} /> },
          { label: "", render: (t) => t.status === "OPEN" && ["PROPOSAL_REFERRAL", "RULESET_PUBLISH"].includes(t.type) ? <Button size="small" variant="contained" onClick={() => setTask(t)}>Decide</Button> : null },
        ]} />
      )}
      {task && (
        <Dialog open onClose={() => setTask(null)} maxWidth="sm" fullWidth>
          <DialogTitle>{task.summary}</DialogTitle>
          <DialogContent dividers>
            <Stack spacing={2}>
              {task.type === "PROPOSAL_REFERRAL" && <TextField label="Premium loading % (optional)" type="number" value={form.loading_pct} onChange={(e) => setForm({ ...form, loading_pct: e.target.value })} />}
              <TextField label="Comment (required)" multiline minRows={3} value={form.comment} onChange={(e) => setForm({ ...form, comment: e.target.value })} />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button color="error" disabled={form.comment.length < 3} onClick={() => decide("REJECT")}>Decline</Button>
            <Button variant="contained" disabled={form.comment.length < 3} onClick={() => decide("APPROVE")}>Approve</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- claims desk */
export function ClaimsDeskPage() {
  const user = useAppSelector((s) => s.auth.user);
  const [route, setRoute] = useState("");
  const { data, isLoading } = useGetQuery(`/v1/admin/claims/queue?limit=100${route ? `&route=${route}` : ""}`, { pollingInterval: 15000 });
  const [mutate] = useMutateMutation();
  const [c, setC] = useState<any>(null);
  const [f, setF] = useState({ assessed_amount: "", deduction: "0", decision: "APPROVE", amount: "", reason_codes: "COVERED", notes: "" });
  const { run, banner } = useAction();
  const open = (x: any) => { setC(x); setF({ ...f, assessed_amount: x.amount_claimed.amount, amount: x.amount_assessed?.amount ?? "" }); };
  return (
    <>
      <PageHeader title="Claims desk" subtitle="Ordered by SLA due date" />
      {banner}
      <Tabs value={route} onChange={(_, v) => setRoute(v)} sx={{ mb: 2 }}>{[["", "All"], ["FAST_TRACK", "Fast track"], ["STANDARD", "Standard"], ["SIU", "SIU"]].map(([v, l]) => <Tab key={v} value={v} label={l} />)}</Tabs>
      {isLoading ? <Loading /> : (
        <DataTable rows={data?.items ?? []} onRowClick={open} empty="No open claims." columns={[
          { label: "Claim", render: (x) => <b>{x.claim_no}</b> },
          { label: "Product", render: (x) => x.product_code },
          { label: "Type", render: (x) => x.claim_type.replace(/_/g, " ").toLowerCase() },
          { label: "Claimed", render: (x) => money(x.amount_claimed), align: "right" },
          { label: "Fraud", render: (x) => `${x.fraud_score} · ${x.route}` },
          { label: "Flags", render: (x) => x.flags.join(", ") },
          { label: "SLA", render: (x) => fmtDate(x.sla_due_at) },
          { label: "Status", render: (x) => <StatusChip status={x.status} /> },
        ]} />
      )}
      {c && (
        <Dialog open onClose={() => setC(null)} maxWidth="md" fullWidth>
          <DialogTitle>{c.claim_no} · {c.policy_no}</DialogTitle>
          <DialogContent dividers>
            <Typography variant="body2" sx={{ mb: 1 }}>{c.description}</Typography>
            <Typography variant="caption" color="text.secondary">Documents: {c.required_documents.map((d: any) => `${d.category}${d.received ? " ✓" : " ✗"}`).join(" · ")}</Typography>
            {c.pending_second_approval && <Alert severity="warning" sx={{ mt: 1 }}>Awaiting second approval (above first approver's authority).</Alert>}
            <ClaimAnalysis claimId={c.id} />
            <Grid container spacing={2} sx={{ mt: 1 }}>
              <Grid size={{ xs: 12, md: 6 }}>
                <Typography variant="subtitle2">1. Assessment</Typography>
                <Stack spacing={1.5} sx={{ mt: 1 }}>
                  <TextField size="small" label="Assessed loss" value={f.assessed_amount} onChange={(e) => setF({ ...f, assessed_amount: e.target.value })} />
                  <TextField size="small" label="Deductible / depreciation" value={f.deduction} onChange={(e) => setF({ ...f, deduction: e.target.value })} />
                  <Button variant="outlined" onClick={() => run(() => mutate({ url: `/v1/admin/claims/${c.id}/assessment`, body: { assessed_amount: f.assessed_amount,
                    deductions: Number(f.deduction) > 0 ? [{ code: "DEDUCTIBLE_APPLIED", amount: f.deduction, reason: "Policy deductible" }] : [], notes: f.notes } }).unwrap(), "Assessment saved")}>Save assessment</Button>
                </Stack>
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <Typography variant="subtitle2">2. Decision</Typography>
                <Stack spacing={1.5} sx={{ mt: 1 }}>
                  <FormControl size="small"><InputLabel id="d">Decision</InputLabel>
                    <Select labelId="d" label="Decision" value={f.decision} onChange={(e) => setF({ ...f, decision: e.target.value })}>
                      <MenuItem value="APPROVE">Approve</MenuItem><MenuItem value="PARTIAL">Partial</MenuItem><MenuItem value="REJECT">Reject</MenuItem>
                    </Select></FormControl>
                  {f.decision !== "REJECT" && <TextField size="small" label="Amount (blank = net assessed)" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} />}
                  <TextField size="small" label="Reason codes (comma separated)" value={f.reason_codes} onChange={(e) => setF({ ...f, reason_codes: e.target.value })}
                    helperText="e.g. COVERED, DEDUCTIBLE_APPLIED, EXCLUDED_PERIL, WAITING_PERIOD, DOCS_INSUFFICIENT" />
                  <TextField size="small" label="Notes for the customer letter" multiline value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} />
                  <Button variant="contained" onClick={() => run(() => mutate({ url: `/v1/admin/claims/${c.id}/decision`, body: { decision: f.decision, amount: f.amount || undefined,
                    reason_codes: f.reason_codes.split(",").map((x) => x.trim()).filter(Boolean), notes: f.notes } }).unwrap().then(() => setC(null)), "Decision recorded")}>Record decision</Button>
                </Stack>
              </Grid>
            </Grid>
          </DialogContent>
          <DialogActions>
            {hasRole(user, "CLAIMS_MANAGER") && <Button onClick={() => run(() => mutate({ url: `/v1/admin/claims/${c.id}/assign`, body: { adjuster_id: user!.id } }).unwrap(), "Assigned to you")}>Assign to me</Button>}
            <Button onClick={() => setC(null)}>Close</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- rulesets */
export function RulesetsPage() {
  const user = useAppSelector((s) => s.auth.user);
  const { data, isLoading } = useGetQuery("/v1/admin/rulesets?limit=100");
  const [mutate] = useMutateMutation();
  const [edit, setEdit] = useState<any>(null);
  const { run, banner } = useAction();
  const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
  return (
    <>
      <PageHeader title="Premium rules" subtitle="Versioned, effective-dated rulesets. Pricing analysts draft; actuaries approve and publish." />
      {banner}
      {isLoading ? <Loading /> : (
        <DataTable rows={data?.items ?? []} columns={[
          { label: "Product", render: (r) => <b>{r.product_code}</b> },
          { label: "Version", render: (r) => r.version },
          { label: "Effective", render: (r) => `${r.effective_from} → ${r.effective_to ?? "open"}` },
          { label: "Status", render: (r) => <StatusChip status={r.status} /> },
          { label: "", render: (r) => (
            <Stack direction="row" spacing={1}>
              {hasRole(user, "PRICING_ANALYST") && r.status === "PUBLISHED" && !r.effective_to &&
                <Button size="small" onClick={() => setEdit({ product_code: r.product_code, version: `${r.version}-next`, effective_from: tomorrow, json: JSON.stringify(r.definition, null, 2) })}>New version</Button>}
              {hasRole(user, "PRICING_ANALYST") && r.status === "DRAFT" && <Button size="small" onClick={() => run(() => mutate({ url: `/v1/admin/rulesets/${r.id}/submit` }).unwrap(), "Submitted for approval")}>Submit</Button>}
              {hasRole(user, "ACTUARY") && r.status === "PENDING_APPROVAL" && <Button size="small" variant="contained" onClick={() => run(() => mutate({ url: `/v1/admin/rulesets/${r.id}/publish`, body: { comment: "Approved" } }).unwrap(), "Published")}>Approve & publish</Button>}
            </Stack>) },
        ]} />
      )}
      {edit && (
        <Dialog open onClose={() => setEdit(null)} maxWidth="md" fullWidth>
          <DialogTitle>Draft ruleset — {edit.product_code}</DialogTitle>
          <DialogContent dividers>
            <Stack direction="row" spacing={2} sx={{ mb: 2 }}>
              <TextField label="Version" value={edit.version} onChange={(e) => setEdit({ ...edit, version: e.target.value })} />
              <TextField label="Effective from" type="date" value={edit.effective_from} onChange={(e) => setEdit({ ...edit, effective_from: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
            </Stack>
            <TextField label="Definition (JSON)" multiline minRows={18} fullWidth value={edit.json} onChange={(e) => setEdit({ ...edit, json: e.target.value })} slotProps={{ htmlInput: { style: { fontFamily: "monospace", fontSize: 12 } } }} />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setEdit(null)}>Cancel</Button>
            <Button variant="contained" onClick={() => run(async () => {
              const definition = JSON.parse(edit.json);
              await mutate({ url: "/v1/admin/rulesets", body: { product_code: edit.product_code, version: edit.version, effective_from: edit.effective_from, definition } }).unwrap();
              setEdit(null);
            }, "Draft created")}>Save draft</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- users */
const ROLES = ["SUPPORT", "UNDERWRITER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "PRICING_ANALYST", "ACTUARY", "FINANCE", "ANALYST", "MARKETING", "COMPLIANCE", "AUDITOR", "AI_OWNER", "ADMIN"];
export function UsersPage() {
  const [q, setQ] = useState("");
  const { data, isLoading } = useGetQuery(`/v1/admin/users?limit=100${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const [mutate] = useMutateMutation();
  const [create, setCreate] = useState<{ email: string; first_name: string; last_name: string; roles: string[] } | null>(null);
  const { run, banner } = useAction();
  return (
    <>
      <PageHeader title="Users" action={<Button variant="contained" onClick={() => setCreate({ email: "", first_name: "", last_name: "", roles: [] })}>Invite staff user</Button>} />
      {banner}
      <TextField size="small" label="Search e-mail or name" value={q} onChange={(e) => setQ(e.target.value)} sx={{ mb: 2 }} />
      {isLoading ? <Loading /> : (
        <DataTable rows={data?.items ?? []} columns={[
          { label: "E-mail", render: (u) => u.email },
          { label: "Name", render: (u) => `${u.first_name} ${u.last_name}` },
          { label: "Type", render: (u) => u.user_type },
          { label: "Roles", render: (u) => u.roles.join(", ") },
          { label: "MFA", render: (u) => (u.mfa_enabled ? "on" : "off") },
          { label: "Status", render: (u) => <StatusChip status={u.status} /> },
          { label: "", render: (u) => u.status === "LOCKED"
            ? <Button size="small" onClick={() => run(() => mutate({ url: `/v1/admin/users/${u.id}/unlock` }).unwrap(), "Unlocked")}>Unlock</Button>
            : <Button size="small" color="error" onClick={() => run(() => mutate({ url: `/v1/admin/users/${u.id}/lock`, body: { reason: "Locked by administrator" } }).unwrap(), "Locked and sessions revoked")}>Lock</Button> },
        ]} />
      )}
      {create && (
        <Dialog open onClose={() => setCreate(null)} maxWidth="sm" fullWidth>
          <DialogTitle>Invite staff user</DialogTitle>
          <DialogContent dividers>
            <Stack spacing={2}>
              <TextField label="E-mail" value={create.email} onChange={(e) => setCreate({ ...create, email: e.target.value })} />
              <Stack direction="row" spacing={2}>
                <TextField label="First name" value={create.first_name} onChange={(e) => setCreate({ ...create, first_name: e.target.value })} fullWidth />
                <TextField label="Last name" value={create.last_name} onChange={(e) => setCreate({ ...create, last_name: e.target.value })} fullWidth />
              </Stack>
              <Box>{ROLES.map((r) => <FormControlLabel key={r} label={r} control={<Checkbox checked={create.roles.includes(r)} onChange={(e) => setCreate({ ...create, roles: e.target.checked ? [...create.roles, r] : create.roles.filter((x) => x !== r) })} />} />)}</Box>
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setCreate(null)}>Cancel</Button>
            <Button variant="contained" onClick={() => run(() => mutate({ url: "/v1/admin/users", body: create }).unwrap().then(() => setCreate(null)), "Invitation sent (set-password e-mail)")}>Invite</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- documents & RAG */
export function DocumentsAdminPage() {
  const stats = useGetQuery("/v1/admin/rag/stats");
  const docs = useGetQuery("/v1/admin/documents?limit=100");
  const [mutate] = useMutateMutation();
  const [evalRes, setEvalRes] = useState<any>(null);
  const { run, banner } = useAction();
  return (
    <>
      <PageHeader title="Documents & RAG" subtitle="Blob-versioned documents and the retrieval index behind the AI assistant" action={
        <Button variant="contained" onClick={() => run(async () => setEvalRes(await mutate({ url: "/v1/admin/rag/eval", body: {} }).unwrap()), "Evaluation finished")}>Run RAG evaluation</Button>} />
      {banner}
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Indexed sources" value={stats.data?.sources} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Chunks" value={stats.data?.chunks} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Embedding model" value={<Typography variant="body1">{stats.data?.embedding_model}</Typography>} hint={stats.data?.vector_store} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Recall@6 / MRR" value={evalRes ? `${evalRes.metrics.recall_at_6} / ${evalRes.metrics.mrr}` : "—"} hint={evalRes ? `${evalRes.questions} golden questions` : "run evaluation"} /></Grid>
      </Grid>
      <DataTable rows={docs.data?.items ?? []} columns={[
        { label: "Title", render: (d) => d.title },
        { label: "Type", render: (d) => d.doc_type },
        { label: "Visibility", render: (d) => d.visibility },
        { label: "Version", render: (d) => `v${d.current_version}` },
        { label: "Index", render: (d) => <StatusChip status={d.index_status} /> },
        { label: "Hold", render: (d) => (d.legal_hold ? "yes" : "") },
        { label: "", render: (d) => (
          <Stack direction="row" spacing={1}>
            <Button size="small" onClick={() => run(() => mutate({ url: `/v1/admin/documents/${d.id}/reindex` }).unwrap(), "Re-index requested")}>Re-index</Button>
            <Button size="small" onClick={() => run(() => mutate({ url: `/v1/admin/documents/${d.id}/legal-hold`, body: { enabled: !d.legal_hold, reason: "Admin action" } }).unwrap(), "Legal hold updated")}>{d.legal_hold ? "Release hold" : "Legal hold"}</Button>
          </Stack>) },
      ]} />
    </>
  );
}

/* ---------------------------------------------------------------- notifications */
export function NotificationsAdminPage() {
  const tpl = useGetQuery("/v1/admin/notification-templates");
  const del = useGetQuery("/v1/admin/notifications/deliveries?limit=50");
  const [mutate] = useMutateMutation();
  const [edit, setEdit] = useState<any>(null);
  const [tab, setTab] = useState(0);
  const { run, banner } = useAction();
  return (
    <>
      <PageHeader title="Notifications" subtitle="Templates are versioned (Jinja2, sandboxed). Transactional messages can't be switched off by customers." />
      {banner}
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}><Tab label="Templates" /><Tab label="Delivery log" /></Tabs>
      {tab === 0 ? (
        <DataTable rows={tpl.data?.items ?? []} onRowClick={(t) => setEdit({ ...t })} columns={[
          { label: "Code", render: (t) => <b>{t.code}</b> }, { label: "Category", render: (t) => t.category },
          { label: "Subject", render: (t) => t.subject }, { label: "Version", render: (t) => `v${t.version}` },
        ]} />
      ) : (
        <DataTable rows={del.data?.items ?? []} columns={[
          { label: "When", render: (d) => new Date(d.at).toLocaleString() }, { label: "Channel", render: (d) => d.channel },
          { label: "Status", render: (d) => <StatusChip status={d.status === "DELIVERED" || d.status === "SENT" ? "SUCCEEDED" : d.status} /> }, { label: "Error", render: (d) => d.error ?? "" },
        ]} />
      )}
      {edit && (
        <Dialog open onClose={() => setEdit(null)} maxWidth="md" fullWidth>
          <DialogTitle>{edit.code} (v{edit.version})</DialogTitle>
          <DialogContent dividers>
            <Stack spacing={2}>
              <TextField label="Subject" value={edit.subject} onChange={(e) => setEdit({ ...edit, subject: e.target.value })} />
              <TextField label="Body" multiline minRows={6} value={edit.body} onChange={(e) => setEdit({ ...edit, body: e.target.value })} />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setEdit(null)}>Cancel</Button>
            <Button variant="contained" onClick={() => run(() => mutate({ url: `/v1/admin/notification-templates/${edit.id}`, method: "PUT", ifMatch: `"v${edit.version}"`,
              body: { code: edit.code, category: edit.category, channel: edit.channel, locale: edit.locale, subject: edit.subject, body: edit.body } }).unwrap().then(() => setEdit(null)), "New template version saved")}>Save new version</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- analytics */
export function AnalyticsPage() {
  const token = useAppSelector((s) => s.auth.token);
  const today = new Date().toISOString().slice(0, 10);
  const first = today.slice(0, 8) + "01";
  const [range, setRange] = useState({ from: first, to: today });
  const k = useGetQuery(`/v1/admin/analytics/kpis?from=${range.from}&to=${range.to}`);
  const ts = useGetQuery(`/v1/admin/analytics/timeseries?metric=gwp&granularity=day&from=${range.from}&to=${range.to}`);
  const reports = useGetQuery("/v1/admin/reports");
  const [mutate] = useMutateMutation();
  const [rep, setRep] = useState({ type: "GWP_BY_PRODUCT", format: "XLSX" });
  const { run, banner } = useAction();
  const download = async (id: string) => {
    const r = await fetch(`/v1/admin/reports/${id}/download?mode=json`, { headers: { Authorization: `Bearer ${token}` } });
    if (r.ok) window.open((await r.json()).url, "_blank", "noopener");
  };
  return (
    <>
      <PageHeader title="Reports & analytics" subtitle="Event-sourced read models (updated in near real time)" />
      {banner}
      <Stack direction="row" spacing={2} sx={{ mb: 2 }}>
        <TextField size="small" type="date" label="From" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
        <TextField size="small" type="date" label="To" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
      </Stack>
      {k.data && (
        <Grid container spacing={2} sx={{ mb: 2 }}>
          <Grid size={{ xs: 6, md: 3 }}><Stat label="GWP" value={amount(k.data.gwp, k.data.currency)} /></Grid>
          <Grid size={{ xs: 6, md: 3 }}><Stat label="New policies" value={k.data.new_policies} hint={`${k.data.quotes} quotes`} /></Grid>
          <Grid size={{ xs: 6, md: 3 }}><Stat label="Loss ratio" value={k.data.loss_ratio_pct != null ? `${k.data.loss_ratio_pct}%` : "—"} /></Grid>
          <Grid size={{ xs: 6, md: 3 }}><Stat label="AI answers grounded" value={k.data.ai_grounded_pct != null ? `${k.data.ai_grounded_pct}%` : "—"} hint={`${k.data.ai_messages} answers`} /></Grid>
        </Grid>
      )}
      <Paper sx={{ p: 2, mb: 2 }}>
        <Typography variant="subtitle1" fontWeight={600}>Gross written premium by day</Typography>
        <Box sx={{ mt: 2 }}><ColumnSeries points={ts.data?.points ?? []} format={(v) => amount(v)} /></Box>
      </Paper>
      {k.data && (
        <Grid container spacing={2} sx={{ mb: 2 }}>
          <Grid size={{ xs: 12, md: 7 }}><Paper sx={{ p: 2 }}><Typography variant="subtitle1" fontWeight={600} sx={{ mb: 1 }}>Policies by product</Typography>
            <BarChart title="Policies by product" data={(k.data.by_product ?? []).map((b: any) => ({ label: b.product_code, value: b.policies }))} /></Paper></Grid>
          <Grid size={{ xs: 12, md: 5 }}><Paper sx={{ p: 2 }}><Typography variant="subtitle1" fontWeight={600} sx={{ mb: 1 }}>Funnel</Typography>
            <DonutChart title="Funnel" data={[{ label: "quotes", value: k.data.quotes }, { label: "new policies", value: k.data.new_policies }, { label: "claims", value: k.data.claims }]} /></Paper></Grid>
        </Grid>
      )}
      <Paper sx={{ p: 2, mb: 2 }}>
        <Stack direction={{ xs: "column", sm: "row" }} spacing={2} alignItems="center">
          <FormControl size="small" sx={{ minWidth: 220 }}><InputLabel id="rt">Report</InputLabel>
            <Select labelId="rt" label="Report" value={rep.type} onChange={(e) => setRep({ ...rep, type: e.target.value })}>
              {["GWP_BY_PRODUCT", "POLICY_REGISTER", "CLAIMS_REGISTER", "LOSS_RATIO", "RENEWALS_DUE", "AI_USAGE"].map((x) => <MenuItem key={x} value={x}>{x.replace(/_/g, " ").toLowerCase()}</MenuItem>)}
            </Select></FormControl>
          <FormControl size="small"><InputLabel id="rf">Format</InputLabel>
            <Select labelId="rf" label="Format" value={rep.format} onChange={(e) => setRep({ ...rep, format: e.target.value })}>{["CSV", "XLSX", "PDF"].map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}</Select></FormControl>
          <Button variant="contained" onClick={() => run(() => mutate({ url: "/v1/admin/reports", idempotent: true, body: { ...rep, frm: range.from, to: range.to } }).unwrap(), "Report generated")}>Run report</Button>
        </Stack>
      </Paper>
      <DataTable rows={reports.data?.items ?? []} columns={[
        { label: "Report", render: (r) => r.type }, { label: "Format", render: (r) => r.format }, { label: "Rows", render: (r) => r.rows },
        { label: "Created", render: (r) => new Date(r.created_at).toLocaleString() }, { label: "", render: (r) => <Button size="small" onClick={() => download(r.id)}>Download</Button> },
      ]} />
    </>
  );
}

/* ---------------------------------------------------------------- audit */
export function AuditPage() {
  const user = useAppSelector((s) => s.auth.user);
  const [q, setQ] = useState("");
  const { data, isLoading } = useGetQuery(`/v1/admin/audit/events?limit=100${q ? `&action=${encodeURIComponent(q)}` : ""}`);
  const [mutate] = useMutateMutation();
  const [verify, setVerify] = useState<any>(null);
  const { run, banner } = useAction();
  return (
    <>
      <PageHeader title="Audit log" subtitle="Append-only, SHA-256 hash-chained; daily WORM exports to Blob 'audit-files'" action={
        hasRole(user, "AUDITOR") && <Stack direction="row" spacing={1}>
          <Button variant="contained" onClick={() => run(() => mutate({ url: "/v1/admin/audit/exports" }).unwrap(), "Export written to Blob 'audit-files'")}>Export yesterday</Button>
        </Stack>} />
      {banner}
      <VerifyPanel onResult={setVerify} result={verify} />
      <TextField size="small" label="Filter by action prefix (e.g. claims., policy.policy)" value={q} onChange={(e) => setQ(e.target.value)} sx={{ mb: 2, minWidth: 360 }} />
      {isLoading ? <Loading /> : (
        <DataTable rows={data?.items ?? []} columns={[
          { label: "#", render: (a) => a.seq }, { label: "When", render: (a) => new Date(a.occurred_at).toLocaleString() },
          { label: "Action", render: (a) => a.action }, { label: "Actor", render: (a) => a.actor_id }, { label: "Entity", render: (a) => a.entity_id },
          { label: "Hash", render: (a) => <code>{a.hash.slice(0, 12)}…</code> },
        ]} />
      )}
    </>
  );
}

function VerifyPanel({ result, onResult }: { result: any; onResult: (r: any) => void }) {
  const { data, refetch, isFetching } = useGetQuery("/v1/admin/audit/verify");
  const r = result?.valid !== undefined ? result : data;
  return (
    <Paper sx={{ p: 2, mb: 2 }}>
      <Stack direction="row" spacing={2} alignItems="center">
        <Button onClick={() => { refetch(); onResult(null); }} disabled={isFetching}>Verify chain integrity</Button>
        {r && (r.valid ? <Alert severity="success">Chain valid · {r.checked} records checked</Alert> : <Alert severity="error">Tampering detected at record #{r.first_broken_seq}</Alert>)}
      </Stack>
    </Paper>
  );
}
