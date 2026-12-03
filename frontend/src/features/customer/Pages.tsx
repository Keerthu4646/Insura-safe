import { useEffect, useState } from "react";
import { Link as RouterLink, useNavigate, useParams } from "react-router-dom";
import {
  Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, Divider, FormControl, FormControlLabel, InputLabel,
  Link, List, ListItem, ListItemText, MenuItem, Paper, Select, Stack, Step, StepLabel, Stepper, Tab, Tabs, TextField, Typography,
} from "@mui/material";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import UploadIcon from "@mui/icons-material/UploadFile";
import { amount, money, openDocument, problemMessage, useGetQuery, useMutateMutation } from "../../api/api";
import { useAppSelector } from "../../app/store";
import { DataTable, ErrorAlert, Loading, PageHeader, Stat, StatusChip, fmtDate } from "../../components/common";
import { QuoteBreakdown } from "./Products";
import Grid from "@mui/material/Grid2";

/* ---------------------------------------------------------------- overview */
export function OverviewPage() {
  const pols = useGetQuery("/v1/policies?limit=50");
  const claims = useGetQuery("/v1/claims?limit=50");
  const pay = useGetQuery("/v1/payments/payables");
  const props = useGetQuery("/v1/proposals");
  const nav = useNavigate();
  const active = (pols.data?.items ?? []).filter((p: any) => p.status === "ACTIVE");
  const openClaims = (claims.data?.items ?? []).filter((c: any) => !["SETTLED", "REJECTED", "WITHDRAWN", "CLOSED"].includes(c.status));
  const pending = (props.data?.items ?? []).filter((p: any) => ["REFERRED", "AWAITING_PAYMENT"].includes(p.status));
  return (
    <>
      <PageHeader title="Overview" subtitle="Your cover at a glance" action={<Button variant="contained" onClick={() => nav("/app/products")}>Get a new quote</Button>} />
      <Grid container spacing={2} sx={{ mb: 3 }}>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Active policies" value={active.length} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Open claims" value={openClaims.length} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Payments due" value={(pay.data?.items ?? []).length} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Stat label="Proposals in progress" value={pending.length} /></Grid>
      </Grid>
      {(pay.data?.items ?? []).length > 0 && (
        <Alert severity="warning" sx={{ mb: 2 }} action={<Button onClick={() => nav("/app/payments")}>Pay now</Button>}>
          You have {(pay.data?.items ?? []).length} payment(s) due.
        </Alert>
      )}
      {pending.filter((p: any) => p.status === "REFERRED").map((p: any) => (
        <Alert key={p.id} severity="info" sx={{ mb: 2 }}>Proposal for {p.product_code} is with our underwriters (risk review). We'll notify you shortly.</Alert>
      ))}
      <Typography variant="h6" sx={{ mb: 1 }}>My policies</Typography>
      <PoliciesTable rows={pols.data?.items ?? []} />
    </>
  );
}

function PoliciesTable({ rows }: { rows: any[] }) {
  const nav = useNavigate();
  return (
    <DataTable rows={rows} onRowClick={(p) => nav(`/app/policies/${p.id}`)} empty="No policies yet — get a quote to start." columns={[
      { label: "Policy no.", render: (p) => <b>{p.policy_no}</b> },
      { label: "Product", render: (p) => p.product_name },
      { label: "Period", render: (p) => `${fmtDate(p.start_date)} – ${fmtDate(p.end_date)}` },
      { label: "Sum insured", render: (p) => money(p.sum_insured), align: "right" },
      { label: "Premium", render: (p) => money(p.annual_premium), align: "right" },
      { label: "Status", render: (p) => <StatusChip status={p.status} /> },
    ]} />
  );
}

/* ---------------------------------------------------------------- quotes & buying */
export function QuotesPage() {
  const { data, isLoading, error } = useGetQuery("/v1/quotes?limit=50");
  const [view, setView] = useState<any>(null);
  const [buy, setBuy] = useState<any>(null);
  return (
    <>
      <PageHeader title="My quotes" subtitle="Quotes are valid for 30 days and keep their price even if rates change" />
      <ErrorAlert error={error} />
      {isLoading ? <Loading /> : (
        <DataTable rows={data?.items ?? []} columns={[
          { label: "Product", render: (q) => q.product_name },
          { label: "Sum insured", render: (q) => amount(q.sum_insured, q.premium.currency), align: "right" },
          { label: "Total premium", render: (q) => <b>{amount(q.premium.total_premium, q.premium.currency)}</b>, align: "right" },
          { label: "Valid until", render: (q) => fmtDate(q.valid_until) },
          { label: "Status", render: (q) => <StatusChip status={q.status} /> },
          { label: "", render: (q) => (
            <Stack direction="row" spacing={1}>
              <Button size="small" onClick={() => setView(q)}>Details</Button>
              {["QUOTED", "ACCEPTED"].includes(q.status) && <Button size="small" variant="contained" onClick={() => setBuy(q)}>Buy</Button>}
            </Stack>) },
        ]} />
      )}
      {view && (
        <Dialog open onClose={() => setView(null)} maxWidth="sm" fullWidth>
          <DialogTitle>{view.product_name}</DialogTitle>
          <DialogContent dividers><QuoteBreakdown quote={view} /></DialogContent>
          <DialogActions><Button onClick={() => setView(null)}>Close</Button></DialogActions>
        </Dialog>
      )}
      {buy && <BuyDialog quote={buy} onClose={() => setBuy(null)} />}
    </>
  );
}

function BuyDialog({ quote, onClose }: { quote: any; onClose: () => void }) {
  const [truthful, setTruthful] = useState(false);
  const [health, setHealth] = useState(false);
  const [claimsDecl, setClaimsDecl] = useState(false);
  const [start, setStart] = useState(new Date().toISOString().slice(0, 10));
  const [result, setResult] = useState<any>(null);
  const [err, setErr] = useState("");
  const [mutate, { isLoading }] = useMutateMutation();
  const nav = useNavigate();
  const submit = async () => {
    setErr("");
    try {
      if (quote.status === "QUOTED") await mutate({ url: `/v1/quotes/${quote.id}/accept`, idempotent: true }).unwrap();
      setResult(await mutate({ url: "/v1/policies", idempotent: true, body: {
        quote_id: quote.id, quote_version: quote.version, payment_plan: quote.payment_plan, start_date: start,
        declarations: { truthful: true, health_disclosed: health, prior_claims_disclosed: claimsDecl } } }).unwrap());
    } catch (e) {
      setErr(problemMessage(e));
    }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Buy {quote.product_name}</DialogTitle>
      <DialogContent dividers>
        {err && <Alert severity="error" sx={{ mb: 2 }} action={err.includes("KYC") ? <Button onClick={() => nav("/app/profile")}>Complete KYC</Button> : undefined}>{err}</Alert>}
        {!result ? (
          <Stack spacing={2}>
            <Typography>Premium: <b>{amount(quote.premium.total_premium, quote.premium.currency)}</b> ({quote.payment_plan.toLowerCase().replace("_", " ")})</Typography>
            <TextField label="Cover start date" type="date" value={start} onChange={(e) => setStart(e.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
            <FormControlLabel control={<Checkbox checked={health} onChange={(e) => setHealth(e.target.checked)} />} label="I have disclosed all relevant health conditions (health/life products)" />
            <FormControlLabel control={<Checkbox checked={claimsDecl} onChange={(e) => setClaimsDecl(e.target.checked)} />} label="I have made insurance claims in the last 3 years" />
            <FormControlLabel control={<Checkbox checked={truthful} onChange={(e) => setTruthful(e.target.checked)} />} label="I declare that the information provided is true and complete" />
          </Stack>
        ) : (
          <Stack spacing={1}>
            <StatusChip status={result.status} />
            {result.status === "AWAITING_PAYMENT" && <Alert severity="success">Approved! Complete payment to issue your policy.</Alert>}
            {result.status === "REFERRED" && <Alert severity="info">Your proposal needs a quick underwriter review ({result.risk_reasons.join("; ")}). We'll notify you.</Alert>}
            {result.status === "DECLINED" && <Alert severity="error">We can't offer cover automatically. You can request a manual review via support.</Alert>}
          </Stack>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Close</Button>
        {!result && <Button variant="contained" disabled={!truthful || isLoading} onClick={submit}>Submit proposal</Button>}
        {result?.status === "AWAITING_PAYMENT" && <Button variant="contained" onClick={() => nav("/app/payments")}>Pay now</Button>}
      </DialogActions>
    </Dialog>
  );
}

/* ---------------------------------------------------------------- policies */
export function PoliciesPage() {
  const { data, isLoading, error } = useGetQuery("/v1/policies?limit=100");
  return (
    <>
      <PageHeader title="My policies" />
      <ErrorAlert error={error} />
      {isLoading ? <Loading /> : <PoliciesTable rows={data?.items ?? []} />}
    </>
  );
}

export function PolicyDetailPage() {
  const { id } = useParams();
  const token = useAppSelector((s) => s.auth.token);
  const { data: p, isLoading, error } = useGetQuery(`/v1/policies/${id}`);
  const docs = useGetQuery(`/v1/documents?entity_id=${id}`);
  const sched = useGetQuery(`/v1/policies/${id}/premium-schedule`);
  const [mutate] = useMutateMutation();
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const nav = useNavigate();
  if (isLoading) return <Loading />;
  if (error || !p) return <ErrorAlert error={error} />;
  const act = async (fn: () => Promise<any>, ok: (r: any) => string) => {
    try { setMsg({ ok: true, text: ok(await fn()) }); } catch (e) { setMsg({ ok: false, text: problemMessage(e) }); }
  };
  return (
    <>
      <PageHeader title={p.policy_no} subtitle={`${p.product_name} · ${fmtDate(p.start_date)} – ${fmtDate(p.end_date)}`} action={
        <Stack direction="row" spacing={1}>
          <Button variant="contained" onClick={() => nav(`/app/claims/new?policy=${p.id}`)} disabled={p.status !== "ACTIVE"}>Make a claim</Button>
          <Button onClick={() => act(() => mutate({ url: `/v1/policies/${p.id}/renew`, idempotent: true }).unwrap(), (r) => `Renewal quote ready: ${amount(r.premium.amount, r.premium.currency)} — see My quotes.`)}>Renew</Button>
          <Button color="error" onClick={() => { if (confirm("Cancel this policy?")) act(() => mutate({ url: `/v1/policies/${p.id}/cancel`, idempotent: true, body: { reason: "FREE_LOOK" } }).unwrap(), (r) => `Cancelled. Estimated refund ${money(r.refund_estimate)}.`); }}>Cancel</Button>
        </Stack>} />
      {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 2 }}>{msg.text}</Alert>}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 6 }}>
          <Paper sx={{ p: 2.5 }}>
            <Stack direction="row" justifyContent="space-between"><Typography variant="h6">Cover</Typography><StatusChip status={p.status} /></Stack>
            <List dense>
              <ListItem><ListItemText primary="Sum insured" secondary={money(p.sum_insured)} /></ListItem>
              <ListItem><ListItemText primary="Premium (incl. taxes)" secondary={`${money(p.annual_premium)} · ${p.payment_plan.toLowerCase()}`} /></ListItem>
              <ListItem><ListItemText primary="Covers" secondary={p.coverages.map((c: any) => c.name).join(" · ")} /></ListItem>
              <ListItem><ListItemText primary="Add-ons" secondary={p.riders.join(", ") || "None"} /></ListItem>
              {p.exclusions.length > 0 && <ListItem><ListItemText primary="Special exclusions" secondary={p.exclusions.join("; ")} /></ListItem>}
            </List>
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Paper sx={{ p: 2.5 }}>
            <Typography variant="h6">Documents</Typography>
            <List dense>
              {(docs.data?.items ?? []).map((d: any) => (
                <ListItem key={d.id} secondaryAction={<Button size="small" onClick={() => openDocument(token, d.id)}>Download v{d.current_version}</Button>}>
                  <ListItemText primary={d.title} secondary={`${d.doc_type.replace(/_/g, " ").toLowerCase()} · AI index: ${d.index_status.toLowerCase()}`} />
                </ListItem>
              ))}
            </List>
          </Paper>
          <AiSummary policyId={p.id} />
          {sched.data && (
            <Paper sx={{ p: 2.5, mt: 2 }}>
              <Typography variant="h6">Premium schedule</Typography>
              <List dense>{sched.data.instalments.map((i: any) => (
                <ListItem key={i.seq}><ListItemText primary={`#${i.seq} · ${fmtDate(i.due_date)} · ${money(i.amount)}`} /><StatusChip status={i.status} /></ListItem>))}</List>
            </Paper>
          )}
        </Grid>
      </Grid>
    </>
  );
}

/* ---------------------------------------------------------------- payments */
export function PaymentsPage() {
  const payables = useGetQuery("/v1/payments/payables");
  const history = useGetQuery("/v1/payments?limit=50");
  const [mutate] = useMutateMutation();
  const [err, setErr] = useState("");
  const nav = useNavigate();
  const pay = async (p: any) => {
    try {
      const intent = await mutate({ url: "/v1/payments/intents", idempotent: true, body: { purpose: p.purpose, reference_id: p.reference_id, method: "UPI" } }).unwrap();
      nav(`/app/checkout/${intent.id}`);
    } catch (e) { setErr(problemMessage(e)); }
  };
  return (
    <>
      <PageHeader title="Payments" subtitle="Card details are handled by the payment provider — InsuraSafe never stores them" />
      {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
      <Typography variant="h6" sx={{ mb: 1 }}>Due now</Typography>
      <DataTable rows={payables.data?.items ?? []} empty="Nothing due." columns={[
        { label: "Description", render: (p) => p.description },
        { label: "Amount", render: (p) => <b>{money(p.amount)}</b>, align: "right" },
        { label: "Status", render: (p) => <StatusChip status={p.status} /> },
        { label: "", render: (p) => <Button variant="contained" size="small" onClick={() => pay(p)}>Pay</Button> },
      ]} />
      <Typography variant="h6" sx={{ mt: 3, mb: 1 }}>History</Typography>
      <DataTable rows={history.data?.items ?? []} columns={[
        { label: "Date", render: (p) => fmtDate(p.created_at) },
        { label: "Purpose", render: (p) => p.purpose.replace("_", " ").toLowerCase() },
        { label: "Receipt", render: (p) => p.receipt_no ?? "-" },
        { label: "Amount", render: (p) => money(p.amount), align: "right" },
        { label: "Status", render: (p) => <StatusChip status={p.status} /> },
      ]} />
    </>
  );
}

export function CheckoutPage() {
  const { id } = useParams();
  const { data: p, isLoading } = useGetQuery(`/v1/payments/${id}`);
  const [mutate, { isLoading: busy }] = useMutateMutation();
  const [res, setRes] = useState<any>(null);
  const nav = useNavigate();
  if (isLoading || !p) return <Loading />;
  const complete = async (outcome: "SUCCESS" | "FAILURE") => setRes(await mutate({ url: `/v1/payments/${id}/mock/complete`, body: { outcome } }).unwrap().catch((e) => ({ error: problemMessage(e) })));
  return (
    <Box sx={{ maxWidth: 480, mx: "auto" }}>
      <Paper sx={{ p: 3 }}>
        <Typography variant="overline">Test payment gateway (local mock)</Typography>
        <Typography variant="h4" sx={{ my: 1 }}>{money(p.amount)}</Typography>
        <Typography color="text.secondary">{p.purpose.replace("_", " ").toLowerCase()} · method {p.method}</Typography>
        <Divider sx={{ my: 2 }} />
        {!res ? (
          <Stack direction="row" spacing={1}>
            <Button variant="contained" disabled={busy} onClick={() => complete("SUCCESS")}>Pay successfully</Button>
            <Button color="error" disabled={busy} onClick={() => complete("FAILURE")}>Simulate failure</Button>
          </Stack>
        ) : res.error ? <Alert severity="error">{res.error}</Alert> : (
          <Stack spacing={2}>
            <Alert severity={res.status === "SUCCEEDED" ? "success" : "error"} icon={res.status === "SUCCEEDED" ? <CheckCircleIcon /> : undefined}>
              {res.status === "SUCCEEDED" ? `Payment received. Receipt ${res.receipt_no}. Your policy and documents will appear in a few seconds.` : "Payment failed. You can try again."}
            </Alert>
            <Button onClick={() => nav(res.status === "SUCCEEDED" ? "/app/policies" : "/app/payments")}>Continue</Button>
          </Stack>
        )}
      </Paper>
    </Box>
  );
}

/* ---------------------------------------------------------------- claims */
export function ClaimsPage() {
  const { data, isLoading } = useGetQuery("/v1/claims?limit=50");
  const nav = useNavigate();
  return (
    <>
      <PageHeader title="Claims" action={<Button variant="contained" onClick={() => nav("/app/claims/new")}>Make a claim</Button>} />
      {isLoading ? <Loading /> : (
        <DataTable rows={data?.items ?? []} onRowClick={(c) => nav(`/app/claims/${c.id}`)} empty="No claims." columns={[
          { label: "Claim no.", render: (c) => <b>{c.claim_no}</b> },
          { label: "Policy", render: (c) => c.policy_no },
          { label: "Type", render: (c) => c.claim_type.replace(/_/g, " ").toLowerCase() },
          { label: "Loss date", render: (c) => fmtDate(c.loss_date) },
          { label: "Claimed", render: (c) => money(c.amount_claimed), align: "right" },
          { label: "Approved", render: (c) => money(c.amount_approved), align: "right" },
          { label: "Status", render: (c) => <StatusChip status={c.status} /> },
        ]} />
      )}
    </>
  );
}

export function NewClaimPage() {
  const pols = useGetQuery("/v1/policies?status=ACTIVE&limit=100");
  const params = new URLSearchParams(window.location.search);
  const [policyId, setPolicyId] = useState(params.get("policy") ?? "");
  const product = useGetQuery(`/v1/products/${(pols.data?.items ?? []).find((p: any) => p.id === policyId)?.product_code ?? "none"}`, { skip: !policyId || !pols.data });
  const [f, setF] = useState({ claim_type: "", loss_date: new Date().toISOString().slice(0, 10), loss_location: "", description: "", amount_claimed: "" });
  const [err, setErr] = useState("");
  const [mutate, { isLoading }] = useMutateMutation();
  const nav = useNavigate();
  useEffect(() => { if (product.data) setF((x) => ({ ...x, claim_type: product.data.claim_types[0] })); }, [product.data]);
  const submit = async () => {
    try {
      const c = await mutate({ url: "/v1/claims", idempotent: true, body: { policy_id: policyId, ...f, loss_location: f.loss_location || undefined } }).unwrap();
      nav(`/app/claims/${c.id}`);
    } catch (e) { setErr(problemMessage(e)); }
  };
  return (
    <>
      <PageHeader title="Make a claim" subtitle="Tell us what happened; you'll upload documents on the next screen" />
      <Paper sx={{ p: 3, maxWidth: 720 }}>
        {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
        <Stack spacing={2}>
          <FormControl fullWidth>
            <InputLabel id="pol">Policy</InputLabel>
            <Select labelId="pol" label="Policy" value={policyId} onChange={(e) => setPolicyId(e.target.value)}>
              {(pols.data?.items ?? []).map((p: any) => <MenuItem key={p.id} value={p.id}>{p.policy_no} — {p.product_name}</MenuItem>)}
            </Select>
          </FormControl>
          {product.data && (
            <FormControl fullWidth>
              <InputLabel id="ct">Claim type</InputLabel>
              <Select labelId="ct" label="Claim type" value={f.claim_type} onChange={(e) => setF({ ...f, claim_type: e.target.value })}>
                {product.data.claim_types.map((t: string) => <MenuItem key={t} value={t}>{t.replace(/_/g, " ").toLowerCase()}</MenuItem>)}
              </Select>
            </FormControl>
          )}
          <Stack direction="row" spacing={2}>
            <TextField label="Date of loss" type="date" value={f.loss_date} onChange={(e) => setF({ ...f, loss_date: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} fullWidth />
            <TextField label="Amount claimed" type="number" value={f.amount_claimed} onChange={(e) => setF({ ...f, amount_claimed: e.target.value })} fullWidth />
          </Stack>
          <TextField label="Where did it happen?" value={f.loss_location} onChange={(e) => setF({ ...f, loss_location: e.target.value })} />
          <TextField label="What happened? (min 20 characters)" multiline minRows={4} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
          <Button variant="contained" disabled={!policyId || isLoading} onClick={submit}>Submit claim</Button>
        </Stack>
      </Paper>
    </>
  );
}

export function ClaimDetailPage() {
  const { id } = useParams();
  const token = useAppSelector((s) => s.auth.token);
  const { data: c, isLoading, refetch } = useGetQuery(`/v1/claims/${id}`, { pollingInterval: 5000 });
  const tl = useGetQuery(`/v1/claims/${id}/timeline`);
  const docs = useGetQuery(`/v1/documents?entity_id=${id}`);
  const [err, setErr] = useState("");
  if (isLoading || !c) return <Loading />;
  const upload = async (category: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("doc_type", "CLAIM_EVIDENCE");
    fd.append("entity_type", "CLAIM");
    fd.append("entity_id", c.id);
    fd.append("category", category);
    const r = await fetch("/v1/documents", { method: "POST", body: fd, headers: { Authorization: `Bearer ${token}` }, credentials: "include" });
    if (!r.ok) setErr((await r.json()).detail ?? "Upload failed");
    else { setErr(""); setTimeout(() => { refetch(); docs.refetch(); }, 1500); }
  };
  return (
    <>
      <PageHeader title={c.claim_no} subtitle={`Policy ${c.policy_no} · ${c.claim_type.replace(/_/g, " ").toLowerCase()} · loss on ${fmtDate(c.loss_date)}`} action={<StatusChip status={c.status} />} />
      {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
      <ClaimTracker status={c.status} />
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 7 }}>
          <Paper sx={{ p: 2.5 }}>
            <Typography variant="h6">Required documents</Typography>
            <Typography variant="body2" color="text.secondary">PDF, JPG, PNG or HEIC up to 25 MB. Files are malware-scanned.</Typography>
            <List>
              {c.required_documents.map((d: any) => (
                <ListItem key={d.category} secondaryAction={
                  <Button component="label" size="small" startIcon={<UploadIcon />}>{d.received ? "Add another" : "Upload"}
                    <input hidden type="file" accept=".pdf,.jpg,.jpeg,.png,.heic" onChange={(e) => e.target.files?.[0] && upload(d.category, e.target.files[0])} />
                  </Button>}>
                  <ListItemText primary={d.category.replace(/_/g, " ").toLowerCase()} secondary={d.received ? "Received" : "Pending"} />
                </ListItem>
              ))}
            </List>
          </Paper>
          <Paper sx={{ p: 2.5, mt: 2 }}>
            <Typography variant="h6">Letters & documents</Typography>
            <List dense>{(docs.data?.items ?? []).map((d: any) => (
              <ListItem key={d.id} secondaryAction={<Button size="small" onClick={() => openDocument(token, d.id)}>Open</Button>}>
                <ListItemText primary={d.title} secondary={d.category ?? d.doc_type} />
              </ListItem>))}</List>
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, md: 5 }}>
          <Paper sx={{ p: 2.5 }}>
            <Typography variant="h6">Amounts</Typography>
            <Typography>Claimed: {money(c.amount_claimed)}</Typography>
            <Typography>Approved: {money(c.amount_approved)}</Typography>
            {c.reason_codes.length > 0 && <Typography variant="body2" color="text.secondary">Basis: {c.reason_codes.join(", ")}</Typography>}
          </Paper>
          <Paper sx={{ p: 2.5, mt: 2 }}>
            <Typography variant="h6">Timeline</Typography>
            <List dense>{(tl.data ?? []).map((t: any, i: number) => (
              <ListItem key={i}><ListItemText primary={t.to_status.replace(/_/g, " ")} secondary={`${new Date(t.at).toLocaleString()}${t.note ? ` — ${t.note}` : ""}`} /></ListItem>))}</List>
          </Paper>
        </Grid>
      </Grid>
    </>
  );
}

/* ---------------------------------------------------------------- documents */
export function DocumentsPage() {
  const token = useAppSelector((s) => s.auth.token);
  const [tab, setTab] = useState(0);
  const mine = useGetQuery("/v1/documents?limit=100");
  const pub = useGetQuery("/v1/documents?include_public=true&doc_type=POLICY_WORDING&limit=100");
  const rows = tab === 0 ? mine.data?.items ?? [] : (pub.data?.items ?? []).filter((d: any) => d.visibility === "PUBLIC_PRODUCT");
  return (
    <>
      <PageHeader title="Documents" subtitle="Every generated document is versioned; older versions stay available" />
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}><Tab label="My documents" /><Tab label="Product wordings" /></Tabs>
      <DataTable rows={rows} columns={[
        { label: "Title", render: (d) => d.title },
        { label: "Type", render: (d) => d.doc_type.replace(/_/g, " ").toLowerCase() },
        { label: "Version", render: (d) => `v${d.current_version}` },
        { label: "Updated", render: (d) => fmtDate(d.updated_at) },
        { label: "AI index", render: (d) => <StatusChip status={d.index_status} /> },
        { label: "", render: (d) => <Button size="small" onClick={() => openDocument(token, d.id)}>Download</Button> },
      ]} />
    </>
  );
}

/* ---------------------------------------------------------------- search */
export function SearchPage() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const { data, isFetching } = useGetQuery(`/v1/policies/search?q=${encodeURIComponent(query)}&mode=hybrid`, { skip: query.length < 2 });
  const nav = useNavigate();
  return (
    <>
      <PageHeader title="Search" subtitle="Search your policies and our products — keyword + semantic (RAG)" />
      <Stack direction="row" spacing={1} component="form" onSubmit={(e) => { e.preventDefault(); setQuery(q); }} sx={{ mb: 2 }}>
        <TextField fullWidth label="e.g. cover for my phone abroad, flood damage, pet surgery" value={q} onChange={(e) => setQ(e.target.value)} />
        <Button type="submit" variant="contained">Search</Button>
      </Stack>
      {isFetching && <Loading />}
      <Stack spacing={1}>
        {(data?.items ?? []).map((i: any) => (
          <Paper key={i.kind + i.id} sx={{ p: 2 }}>
            <Link component="button" onClick={() => nav(i.kind === "PRODUCT" ? "/app/products" : `/app/policies/${i.id}`)} variant="subtitle1">{i.title}</Link>
            <Typography variant="caption" sx={{ ml: 1 }} color="text.secondary">{i.kind === "PRODUCT" ? "Product" : "Your policy"} · score {i.score}</Typography>
            <Typography variant="body2" color="text.secondary">{i.snippet}</Typography>
          </Paper>
        ))}
      </Stack>
    </>
  );
}

/* ---------------------------------------------------------------- profile */
export function ProfilePage() {
  const { data: me, isLoading } = useGetQuery("/v1/customers/me");
  const [mutate] = useMutateMutation();
  const [f, setF] = useState<any>(null);
  const [kyc, setKyc] = useState({ id_type: "PAN", id_number: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { if (me) setF({ first_name: me.first_name, last_name: me.last_name, phone_e164: me.phone_e164 ?? "", dob: me.dob ?? "", gender: me.gender ?? "UNDISCLOSED" }); }, [me]);
  if (isLoading || !f) return <Loading />;
  const run = async (fn: () => Promise<any>, ok: string) => { try { await fn(); setMsg({ ok: true, text: ok }); } catch (e) { setMsg({ ok: false, text: problemMessage(e) }); } };
  return (
    <>
      <PageHeader title="Profile & KYC" />
      {msg && <Alert severity={msg.ok ? "success" : "error"} sx={{ mb: 2 }}>{msg.text}</Alert>}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 7 }}>
          <Paper sx={{ p: 3 }}>
            <Typography variant="h6" sx={{ mb: 2 }}>Personal details</Typography>
            <Grid container spacing={2}>
              <Grid size={6}><TextField fullWidth label="First name" value={f.first_name} onChange={(e) => setF({ ...f, first_name: e.target.value })} /></Grid>
              <Grid size={6}><TextField fullWidth label="Last name" value={f.last_name} onChange={(e) => setF({ ...f, last_name: e.target.value })} /></Grid>
              <Grid size={6}><TextField fullWidth label="Mobile (+91…)" value={f.phone_e164} onChange={(e) => setF({ ...f, phone_e164: e.target.value })} /></Grid>
              <Grid size={6}><TextField fullWidth type="date" label="Date of birth" slotProps={{ inputLabel: { shrink: true } }} value={f.dob} onChange={(e) => setF({ ...f, dob: e.target.value })} /></Grid>
            </Grid>
            <Button variant="contained" sx={{ mt: 2 }} onClick={() => run(() => mutate({ url: "/v1/customers/me", method: "PATCH", ifMatch: `"v${me.version ?? 1}"`,
              body: { first_name: f.first_name, last_name: f.last_name, phone_e164: f.phone_e164 || undefined, dob: f.dob || undefined } }).unwrap(), "Profile saved")}>Save</Button>
            <Typography variant="caption" display="block" sx={{ mt: 1 }} color="text.secondary">E-mail: {me.email}</Typography>
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, md: 5 }}>
          <Paper sx={{ p: 3 }}>
            <Stack direction="row" justifyContent="space-between"><Typography variant="h6">KYC</Typography><StatusChip status={me.kyc_status === "NONE" ? "PENDING" : me.kyc_status} /></Stack>
            <Typography variant="body2" color="text.secondary" sx={{ my: 1 }}>Identity verification is required before a policy can be issued.</Typography>
            {me.kyc_status !== "VERIFIED" ? (
              <Stack spacing={2}>
                <FormControl><InputLabel id="idt">ID type</InputLabel>
                  <Select labelId="idt" label="ID type" value={kyc.id_type} onChange={(e) => setKyc({ ...kyc, id_type: e.target.value })}>
                    {["PAN", "AADHAAR", "PASSPORT", "DRIVING_LICENCE"].map((x) => <MenuItem key={x} value={x}>{x}</MenuItem>)}
                  </Select></FormControl>
                <TextField label="ID number" value={kyc.id_number} onChange={(e) => setKyc({ ...kyc, id_number: e.target.value })} helperText="Stored encrypted; only the last 4 digits are shown" />
                <Button variant="contained" onClick={() => run(() => mutate({ url: "/v1/customers/me/kyc", idempotent: true, body: { method: "DOCUMENT", ...kyc } }).unwrap(), "KYC verified")}>Verify identity</Button>
              </Stack>
            ) : <Typography>Verified · ID ending {me.national_id_last4 ?? "—"}</Typography>}
          </Paper>
          <Paper sx={{ p: 3, mt: 2 }}>
            <Typography variant="h6">Security</Typography>
            <Link component={RouterLink} to="/forgot-password">Change password</Link>
          </Paper>
        </Grid>
      </Grid>
    </>
  );
}

/* ---------------------------------------------------------------- claim tracker & AI summary */
const CLAIM_STEPS = ["SUBMITTED", "DOCS_PENDING", "UNDER_REVIEW", "ASSESSED", "APPROVED", "SETTLED"];
export function ClaimTracker({ status }: { status: string }) {
  const terminalBad = ["REJECTED", "WITHDRAWN"].includes(status);
  const idx = status === "PARTIALLY_APPROVED" ? 4 : CLAIM_STEPS.indexOf(status);
  return (
    <Paper sx={{ p: 2, mb: 2 }}>
      <Stepper activeStep={terminalBad ? 3 : status === "SETTLED" ? CLAIM_STEPS.length : idx} alternativeLabel aria-label="Claim progress">
        {CLAIM_STEPS.map((s, i) => (
          <Step key={s} completed={!terminalBad && (status === "SETTLED" || i < idx)}>
            <StepLabel error={terminalBad && i === 3}>{terminalBad && i === 3 ? status.toLowerCase() : s.replace(/_/g, " ").toLowerCase()}</StepLabel>
          </Step>
        ))}
      </Stepper>
    </Paper>
  );
}

function AiSummary({ policyId }: { policyId: string }) {
  const token = useAppSelector((s) => s.auth.token);
  const [mutate, { data, isLoading, error }] = useMutateMutation();
  return (
    <Paper sx={{ p: 2.5, mt: 2 }}>
      <Stack direction="row" justifyContent="space-between" alignItems="center">
        <Typography variant="h6">Plain-language summary</Typography>
        {!data && <Button size="small" variant="outlined" disabled={isLoading} onClick={() => mutate({ url: `/v1/assistant/policies/${policyId}/summary` })}>
          {isLoading ? "Summarising…" : "Summarise with AI"}</Button>}
      </Stack>
      {error ? <Alert severity="warning" sx={{ mt: 1 }}>{problemMessage(error)}</Alert> : null}
      {data && (
        <>
          <Typography component="div" variant="body2" sx={{ whiteSpace: "pre-wrap", mt: 1 }}>{data.summary.replace(/\*\*/g, "")}</Typography>
          <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>Sources:</Typography>
          {data.citations.map((c: any) => (
            <Typography key={c.n} variant="caption" display="block">[{c.n}] <Link component="button" onClick={() => openDocument(token, c.doc_id, c.version)}>{c.title}</Link> — {c.section}</Typography>
          ))}
        </>
      )}
    </Paper>
  );
}
