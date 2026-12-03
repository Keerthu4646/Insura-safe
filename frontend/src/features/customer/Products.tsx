import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert, Box, Button, Card, CardActions, CardContent, Checkbox, Chip, Dialog, DialogActions, DialogContent, DialogTitle, FormControl,
  FormControlLabel, FormGroup, InputLabel, MenuItem, Select, Stack, Switch, Tab, Tabs, TextField, Typography,
} from "@mui/material";
import { amount, problemMessage, useGetQuery, useMutateMutation } from "../../api/api";
import { ErrorAlert, Loading, PageHeader } from "../../components/common";
import Grid from "@mui/material/Grid2";

const LINES = ["ALL", "MOTOR", "HEALTH", "LIFE", "PERSONAL_ACCIDENT", "HOME", "TRAVEL", "CYBER", "PET", "GADGET", "COMMERCIAL"];

export function ProductsPage() {
  const { data, isLoading, error } = useGetQuery("/v1/products");
  const [line, setLine] = useState("ALL");
  const [selected, setSelected] = useState<any>(null);
  const [params, setParams] = useSearchParams();
  useEffect(() => {  // deep link from "Compare plans": /app/products?quote=HLT-IND
    const code = params.get("quote");
    if (code && data) { setSelected(data.find((p: any) => p.code === code) ?? null); setParams({}, { replace: true }); }
  }, [params, data, setParams]);
  const products = (data ?? []).filter((p: any) => line === "ALL" || p.line === line);
  return (
    <>
      <PageHeader title="Products" subtitle="Choose a plan and get an instant, itemised quote" />
      <Tabs value={line} onChange={(_, v) => setLine(v)} variant="scrollable" sx={{ mb: 2 }}>
        {LINES.map((l) => <Tab key={l} value={l} label={l.replace("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase())} />)}
      </Tabs>
      <ErrorAlert error={error} />
      {isLoading ? <Loading /> : (
        <Grid container spacing={2}>
          {products.map((p: any) => (
            <Grid key={p.code} size={{ xs: 12, sm: 6, lg: 4 }}>
              <Card variant="outlined" sx={{ height: "100%", display: "flex", flexDirection: "column" }}>
                <CardContent sx={{ flexGrow: 1 }}>
                  <Chip size="small" label={p.line.replace("_", " ")} sx={{ mb: 1 }} />
                  <Typography variant="h6">{p.name}</Typography>
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{p.summary}</Typography>
                  <Typography variant="caption" display="block" sx={{ mt: 1.5 }}>
                    {p.sum_insured_range.label}: {amount(p.sum_insured_range.min)} – {amount(p.sum_insured_range.max)}
                  </Typography>
                </CardContent>
                <CardActions>
                  <Button variant="contained" onClick={() => setSelected(p)}>Get a quote</Button>
                </CardActions>
              </Card>
            </Grid>
          ))}
        </Grid>
      )}
      {selected && <QuoteDialog product={selected} onClose={() => setSelected(null)} />}
    </>
  );
}

function defaultFor(schema: any): unknown {
  if (schema.enum) return schema.enum[0];
  if (schema.type === "boolean") return false;
  if (schema.type === "integer" || schema.type === "number") return schema.minimum ?? 0;
  return "";
}

export function QuoteDialog({ product, onClose }: { product: any; onClose: () => void }) {
  const props = product.risk_schema.properties as Record<string, any>;
  const [risk, setRisk] = useState<Record<string, unknown>>(() => Object.fromEntries(Object.entries(props).map(([k, v]) => [k, defaultFor(v)])));
  const [si, setSi] = useState(String(Math.max(Number(product.sum_insured_range.min), Math.min(Number(product.sum_insured_range.max), Number(product.sum_insured_range.min) * 2))));
  const [term, setTerm] = useState(product.line === "LIFE" ? 20 : 1);
  const [plan, setPlan] = useState("ANNUAL");
  const [riders, setRiders] = useState<string[]>([]);
  const [quote, setQuote] = useState<any>(null);
  const [err, setErr] = useState("");
  const [mutate, { isLoading }] = useMutateMutation();
  const nav = useNavigate();
  const fields = useMemo(() => Object.entries(props), [props]);

  const submit = async () => {
    setErr("");
    try {
      setQuote(await mutate({ url: "/v1/quotes", body: { product_code: product.code, sum_insured: si, term_years: term, payment_plan: plan, riders, risk_details: risk, channel: "WEB" } }).unwrap());
    } catch (e) {
      setErr(problemMessage(e));
    }
  };

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Quote: {product.name}</DialogTitle>
      <DialogContent dividers>
        {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
        {!quote ? (
          <Grid container spacing={2}>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField label={product.sum_insured_range.label} type="number" value={si} onChange={(e) => setSi(e.target.value)} fullWidth
                helperText={`${amount(product.sum_insured_range.min)} – ${amount(product.sum_insured_range.max)}`} />
            </Grid>
            <Grid size={{ xs: 6, sm: 4 }}>
              <TextField label="Term (years)" type="number" value={term} onChange={(e) => setTerm(Number(e.target.value))} fullWidth slotProps={{ htmlInput: { min: 1, max: 40 } }} />
            </Grid>
            <Grid size={{ xs: 6, sm: 4 }}>
              <FormControl fullWidth>
                <InputLabel id="plan">Payment plan</InputLabel>
                <Select labelId="plan" label="Payment plan" value={plan} onChange={(e) => setPlan(e.target.value)}>
                  {["ANNUAL", "HALF_YEARLY", "QUARTERLY", "MONTHLY"].map((p) => <MenuItem key={p} value={p}>{p.replace("_", " ").toLowerCase()}</MenuItem>)}
                </Select>
              </FormControl>
            </Grid>
            {fields.map(([k, s]) => (
              <Grid key={k} size={{ xs: 12, sm: 6, md: 4 }}>
                {s.enum ? (
                  <FormControl fullWidth>
                    <InputLabel id={k}>{s.title ?? k}</InputLabel>
                    <Select labelId={k} label={s.title ?? k} value={String(risk[k])} onChange={(e) => setRisk({ ...risk, [k]: e.target.value })}>
                      {s.enum.map((v: string) => <MenuItem key={v} value={v}>{v.replace(/_/g, " ")}</MenuItem>)}
                    </Select>
                  </FormControl>
                ) : s.type === "boolean" ? (
                  <FormControlLabel control={<Switch checked={!!risk[k]} onChange={(e) => setRisk({ ...risk, [k]: e.target.checked })} />} label={s.title ?? k} />
                ) : (
                  <TextField label={s.title ?? k} fullWidth type={s.type === "string" ? "text" : "number"} value={risk[k] as string | number}
                    helperText={s.minimum !== undefined ? `${s.minimum} – ${s.maximum}` : undefined}
                    onChange={(e) => setRisk({ ...risk, [k]: s.type === "string" ? e.target.value : s.type === "integer" ? parseInt(e.target.value || "0", 10) : Number(e.target.value) })} />
                )}
              </Grid>
            ))}
            {product.riders.length > 0 && (
              <Grid size={12}>
                <Typography variant="subtitle2">Optional add-ons</Typography>
                <FormGroup row>
                  {product.riders.map((r: string) => (
                    <FormControlLabel key={r} label={r.replace(/_/g, " ").toLowerCase()} control={
                      <Checkbox checked={riders.includes(r)} onChange={(e) => setRiders(e.target.checked ? [...riders, r] : riders.filter((x) => x !== r))} />} />
                  ))}
                </FormGroup>
              </Grid>
            )}
          </Grid>
        ) : (
          <>
            <QuoteBreakdown quote={quote} />
            <PremiumExplainer quoteId={quote.id} />
          </>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Close</Button>
        {!quote ? <Button variant="contained" onClick={submit} disabled={isLoading}>Calculate premium</Button>
          : <Button variant="contained" onClick={() => nav("/app/quotes")}>Go to my quotes to buy</Button>}
      </DialogActions>
    </Dialog>
  );
}

export function QuoteBreakdown({ quote }: { quote: any }) {
  const p = quote.premium;
  const cur = p.currency;
  const row = (label: string, v: string, neg = false, bold = false) => (
    <Stack direction="row" justifyContent="space-between" key={label} sx={{ py: 0.5 }}>
      <Typography fontWeight={bold ? 700 : 400}>{label}</Typography>
      <Typography fontWeight={bold ? 700 : 400}>{neg ? "−" : ""}{amount(v, cur)}</Typography>
    </Stack>
  );
  return (
    <Box>
      <Typography variant="h4" color="primary">{amount(p.total_premium, cur)}</Typography>
      <Typography color="text.secondary" sx={{ mb: 2 }}>Total premium incl. taxes · valid until {quote.valid_until} · rules {p.ruleset_version}</Typography>
      {row("Base premium", p.base_premium)}
      {p.loadings.map((l: any) => row(`Loading · ${l.code.replace(/_/g, " ")}`, l.amount))}
      {p.riders.map((l: any) => row(`Add-on · ${l.code.replace(/_/g, " ")}`, l.amount))}
      {p.discounts.map((l: any) => row(`Discount · ${l.code.replace(/_/g, " ")}`, l.amount, true))}
      {row("Net premium", p.net_premium, false, true)}
      {p.taxes.map((t: any) => row(`${t.code} ${t.rate_pct}%`, t.amount))}
      {row("Total payable", p.total_premium, false, true)}
      <Typography variant="subtitle2" sx={{ mt: 2 }}>How we calculated this</Typography>
      <ul style={{ marginTop: 4 }}>{p.explanations.map((e: string) => <li key={e}><Typography variant="body2">{e}</Typography></li>)}</ul>
    </Box>
  );
}

export function PremiumExplainer({ quoteId }: { quoteId: string }) {
  const [mutate, { data, isLoading, error }] = useMutateMutation();
  return (
    <Box sx={{ mt: 2 }}>
      {!data && <Button variant="outlined" disabled={isLoading} onClick={() => mutate({ url: `/v1/assistant/quotes/${quoteId}/explain` })}>
        {isLoading ? "Explaining…" : "Explain this premium (AI)"}</Button>}
      {error ? <Alert severity="warning">{problemMessage(error)}</Alert> : null}
      {data && (
        <Alert severity="info" icon={false} sx={{ whiteSpace: "pre-wrap" }}>
          <Typography variant="subtitle2" sx={{ mb: 0.5 }}>Premium explained ({data.mode})</Typography>
          {data.explanation.replace(/\*\*/g, "")}
        </Alert>
      )}
    </Box>
  );
}
