import { useState } from "react";
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Link, Paper, Stack, Tab, Tabs, TextField, Typography,
} from "@mui/material";
import Grid from "@mui/material/Grid2";
import { amount, hasRole, money, openDocument, problemMessage, useGetQuery, useMutateMutation } from "../../api/api";
import { useAppSelector } from "../../app/store";
import { DataTable, Loading, PageHeader, StatusChip, fmtDate } from "../../components/common";

/* ---------------------------------------------------------------- risk rules (configure risk scoring) */
const SAMPLE_CASES = [
  { product_code: "HLT-IND", line: "HEALTH", sum_insured: "500000", risk_details: { age: 30, tobacco: false, pre_existing_conditions: 0 } },
  { product_code: "HLT-IND", line: "HEALTH", sum_insured: "1000000", risk_details: { age: 52, tobacco: true, pre_existing_conditions: 2 } },
  { product_code: "MOT-PC-COMP", line: "MOTOR", sum_insured: "700000", risk_details: { vehicle_age: 12, claims_last_year: 1 } },
  { product_code: "LIF-TERM", line: "LIFE", sum_insured: "50000000", risk_details: { age: 35, annual_income: 1000000, bmi: 24 } },
];

export function RiskRulesPage() {
  const user = useAppSelector((s) => s.auth.user);
  const { data, isLoading } = useGetQuery("/v1/admin/risk-rulesets");
  const [mutate] = useMutateMutation();
  const [edit, setEdit] = useState<any>(null);
  const [test, setTest] = useState<any[] | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const run = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); setMsg({ ok: true, text: ok }); } catch (e) { setMsg({ ok: false, text: problemMessage(e) }); } };
  const items: any[] = data?.items ?? [];
  const active = items.find((r) => r.status === "PUBLISHED" && !r.effective_to) ?? items.find((r) => r.status === "PUBLISHED");
  const canDraft = hasRole(user, "UNDERWRITER", "PRICING_ANALYST");
  if (isLoading) return <Loading />;
  return (
    <>
      <PageHeader title="Risk rules" subtitle="Underwriting risk scoring is configuration: draft → test → submit → actuary approves (maker-checker)"
        action={canDraft && active && <Button variant="contained" onClick={() => { setTest(null); setEdit({ version: `${active.version}-next`, effective_from: new Date(Date.now() + 86400000).toISOString().slice(0, 10), json: JSON.stringify(active.definition, null, 2) }); }}>Draft new version</Button>} />
      {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 2 }} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      {active && (
        <Paper sx={{ p: 2, mb: 2 }}>
          <Stack direction="row" spacing={2} alignItems="center" sx={{ mb: 1 }}>
            <Typography variant="h6">In force: v{active.version}</Typography>
            <Chip label={`auto-approve < ${active.definition.bands.approve_below}`} color="success" size="small" />
            <Chip label={`refer ${active.definition.bands.approve_below}–${active.definition.bands.decline_from - 1}`} color="warning" size="small" />
            <Chip label={`decline ≥ ${active.definition.bands.decline_from}`} color="error" size="small" />
          </Stack>
          <DataTable rows={active.definition.rules} columns={[
            { label: "Code", render: (r) => <Typography fontWeight={700} variant="body2" noWrap>{r.code}</Typography> },
            { label: "Rule", render: (r) => r.description },
            { label: "Applies to", render: (r) => [...(r.lines ?? []), ...(r.products ?? [])].join(", ") || "all" },
            { label: "Condition", render: (r) => <code>{(Array.isArray(r.when) ? r.when : [r.when]).filter(Boolean).map((c: any) => `${c.field} ${c.op ?? "eq"} ${c.value !== undefined ? JSON.stringify(c.value) : ""}`).join(" AND ")}</code> },
            { label: "Weight / outcome", render: (r) => r.outcome ? <Chip size="small" color={r.outcome === "DECLINE" ? "error" : "warning"} label={r.outcome} /> : `+${r.weight}${r.per_unit_field ? ` × ${r.per_unit_field}` : ""}${r.max_weight ? ` (max ${r.max_weight})` : ""}` },
          ]} />
        </Paper>
      )}
      <Typography variant="h6" sx={{ mb: 1 }}>Versions</Typography>
      <DataTable rows={items} columns={[
        { label: "Version", render: (r) => r.version }, { label: "Effective", render: (r) => `${r.effective_from} → ${r.effective_to ?? "open"}` },
        { label: "Rules", render: (r) => r.definition.rules.length }, { label: "Status", render: (r) => <StatusChip status={r.status} /> },
        { label: "", render: (r) => (
          <Stack direction="row" spacing={1}>
            {canDraft && r.status === "DRAFT" && <Button size="small" onClick={() => run(() => mutate({ url: `/v1/admin/risk-rulesets/${r.id}/submit` }).unwrap(), "Submitted — the actuary will see it in Approvals")}>Submit</Button>}
            {hasRole(user, "ACTUARY") && r.status === "PENDING_APPROVAL" && <Button size="small" variant="contained" onClick={() => run(() => mutate({ url: `/v1/admin/risk-rulesets/${r.id}/publish`, body: { comment: "Approved" } }).unwrap(), "Published")}>Approve & publish</Button>}
          </Stack>) },
      ]} />
      {edit && (
        <Dialog open onClose={() => setEdit(null)} maxWidth="lg" fullWidth>
          <DialogTitle>Draft risk rules</DialogTitle>
          <DialogContent dividers>
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, md: 7 }}>
                <Stack direction="row" spacing={2} sx={{ mb: 2 }}>
                  <TextField size="small" label="Version" value={edit.version} onChange={(e) => setEdit({ ...edit, version: e.target.value })} />
                  <TextField size="small" type="date" label="Effective from" value={edit.effective_from} onChange={(e) => setEdit({ ...edit, effective_from: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
                </Stack>
                <TextField multiline minRows={22} fullWidth label="Definition (JSON)" value={edit.json} onChange={(e) => setEdit({ ...edit, json: e.target.value })}
                  slotProps={{ htmlInput: { style: { fontFamily: "monospace", fontSize: 12 } } }} />
              </Grid>
              <Grid size={{ xs: 12, md: 5 }}>
                <Button variant="outlined" onClick={() => run(async () => setTest((await mutate({ url: "/v1/admin/risk-rulesets/test", body: { definition: JSON.parse(edit.json), cases: SAMPLE_CASES } }).unwrap()).results), "Test run complete")}>Test against sample cases</Button>
                {test && test.map((r, i) => (
                  <Paper key={i} sx={{ p: 1.5, mt: 1 }}>
                    <Stack direction="row" justifyContent="space-between"><Typography variant="body2" fontWeight={600}>{SAMPLE_CASES[i].product_code} · {JSON.stringify(SAMPLE_CASES[i].risk_details)}</Typography></Stack>
                    <Stack direction="row" spacing={1} sx={{ mt: 0.5 }}><Chip size="small" label={`score ${r.score}`} /><StatusChip status={r.decision === "APPROVE" ? "APPROVED" : r.decision === "REFER" ? "REFERRED" : "DECLINED"} /></Stack>
                    <Typography variant="caption" color="text.secondary">{r.reasons.join(" · ") || "no rules fired"}</Typography>
                  </Paper>
                ))}
              </Grid>
            </Grid>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setEdit(null)}>Cancel</Button>
            <Button variant="contained" onClick={() => run(async () => {
              await mutate({ url: "/v1/admin/risk-rulesets", body: { name: "Underwriting risk rules", version: edit.version, effective_from: edit.effective_from, definition: JSON.parse(edit.json) } }).unwrap();
              setEdit(null);
            }, "Draft saved — submit it for approval")}>Save draft</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- review policies */
export function PoliciesAdminPage() {
  const [tab, setTab] = useState(0);
  const [q, setQ] = useState("");
  const queue = useGetQuery("/v1/admin/policies/review-queue?limit=100");
  const all = useGetQuery(`/v1/admin/policies?limit=100${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const [mutate] = useMutateMutation();
  const [sel, setSel] = useState<any>(null);
  const [form, setForm] = useState({ notes: "", loading_pct: "", exclusions: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const decide = async (decision: string) => {
    try {
      await mutate({ url: `/v1/admin/policies/${sel.proposal_id}/decision`, body: { decision, reason_code: decision === "DECLINE" ? "UW_DECLINED" : "UW_APPROVED",
        notes: form.notes, loading_pct: Number(form.loading_pct || 0), exclusions: form.exclusions ? form.exclusions.split(";").map((x) => x.trim()) : [] } }).unwrap();
      setMsg({ ok: true, text: `Proposal ${decision.toLowerCase().replace(/_/g, " ")}` });
      setSel(null);
    } catch (e) { setMsg({ ok: false, text: problemMessage(e) }); }
  };
  return (
    <>
      <PageHeader title="Policies" subtitle="Review referred proposals and search the policy book" />
      {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 2 }} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}><Tab label={`Review queue (${queue.data?.items?.length ?? 0})`} /><Tab label="All policies" /></Tabs>
      {tab === 0 ? (
        <DataTable rows={queue.data?.items ?? []} onRowClick={(r) => setSel(r)} empty="No proposals waiting for review." columns={[
          { label: "Proposal", render: (r) => r.proposal_id }, { label: "Product", render: (r) => r.product_code },
          { label: "Sum insured", render: (r) => money(r.sum_insured), align: "right" }, { label: "Premium", render: (r) => money(r.premium), align: "right" },
          { label: "Risk", render: (r) => <Chip size="small" color={r.risk_score >= 55 ? "error" : "warning"} label={r.risk_score} /> },
          { label: "Reasons", render: (r) => <Typography variant="caption">{r.risk_reasons.join(" · ")}</Typography> },
          { label: "SLA", render: (r) => fmtDate(r.sla_due_at) },
        ]} />
      ) : (
        <>
          <TextField size="small" label="Policy no. or product" value={q} onChange={(e) => setQ(e.target.value)} sx={{ mb: 2 }} />
          <DataTable rows={all.data?.items ?? []} columns={[
            { label: "Policy", render: (p) => <b>{p.policy_no}</b> }, { label: "Product", render: (p) => p.product_name },
            { label: "Period", render: (p) => `${fmtDate(p.start_date)} – ${fmtDate(p.end_date)}` },
            { label: "Sum insured", render: (p) => money(p.sum_insured), align: "right" }, { label: "Premium", render: (p) => money(p.annual_premium), align: "right" },
            { label: "Status", render: (p) => <StatusChip status={p.status} /> },
          ]} />
        </>
      )}
      {sel && (
        <Dialog open onClose={() => setSel(null)} maxWidth="sm" fullWidth>
          <DialogTitle>Underwriting decision · {sel.product_code}</DialogTitle>
          <DialogContent dividers>
            <Typography variant="body2">Risk score <b>{sel.risk_score}</b>: {sel.risk_reasons.join("; ")}</Typography>
            <Box component="pre" sx={{ fontSize: 12, bgcolor: "action.hover", p: 1, borderRadius: 1, overflow: "auto" }}>{JSON.stringify(sel.risk_details, null, 2)}</Box>
            <Stack spacing={2}>
              <TextField label="Premium loading %" type="number" value={form.loading_pct} onChange={(e) => setForm({ ...form, loading_pct: e.target.value })} />
              <TextField label="Special exclusions (separate with ;)" value={form.exclusions} onChange={(e) => setForm({ ...form, exclusions: e.target.value })} />
              <TextField label="Notes" multiline minRows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button color="error" onClick={() => decide("DECLINE")}>Decline</Button>
            <Button onClick={() => decide("REQUEST_INFO")}>Request info</Button>
            <Button variant="contained" onClick={() => decide(form.loading_pct ? "APPROVE_WITH_LOADING" : "APPROVE")}>Approve</Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

/* ---------------------------------------------------------------- AI claims analysis panel (used in Claims desk) */
export function ClaimAnalysis({ claimId }: { claimId: string }) {
  const token = useAppSelector((s) => s.auth.token);
  const [mutate, { data, isLoading, error }] = useMutateMutation();
  return (
    <Paper variant="outlined" sx={{ p: 2, mt: 2 }}>
      <Stack direction="row" justifyContent="space-between" alignItems="center">
        <Typography variant="subtitle2">AI claims analysis (advisory — you decide)</Typography>
        {!data && <Button size="small" variant="outlined" disabled={isLoading} onClick={() => mutate({ url: `/v1/assistant/claims/${claimId}/analysis` })}>{isLoading ? "Analysing…" : "Analyse"}</Button>}
      </Stack>
      {error ? <Alert severity="warning" sx={{ mt: 1 }}>{problemMessage(error)}</Alert> : null}
      {data && (
        <>
          <Stack direction="row" spacing={1} sx={{ my: 1 }} flexWrap="wrap" useFlexGap>
            {data.checks.map((c: any) => <Chip key={c.check} size="small" color={c.passed ? "success" : "warning"} label={c.check} />)}
          </Stack>
          <Typography component="div" variant="body2" sx={{ whiteSpace: "pre-wrap" }}>{data.analysis.replace(/\*\*/g, "")}</Typography>
          {data.citations.slice(0, 4).map((c: any) => (
            <Typography key={c.n} variant="caption" display="block">[{c.n}] <Link component="button" onClick={() => openDocument(token, c.doc_id, c.version)}>{c.title}</Link> — {c.section}</Typography>
          ))}
        </>
      )}
    </Paper>
  );
}

export const fmtAmount = amount;
