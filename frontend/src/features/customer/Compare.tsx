import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert, Box, Button, Checkbox, Chip, FormControl, InputLabel, ListItemText, MenuItem, OutlinedInput, Paper, Select, Stack, Switch, Tab, Table,
  TableBody, TableCell, TableContainer, TableHead, TableRow, Tabs, Typography, FormControlLabel,
} from "@mui/material";
import CheckIcon from "@mui/icons-material/Check";
import RemoveIcon from "@mui/icons-material/Remove";
import { amount, problemMessage, useGetQuery, useMutateMutation } from "../../api/api";
import { PageHeader } from "../../components/common";

/** Compare plans (catalog) and compare my quotes (POST /v1/quotes/compare). */
export default function ComparePage() {
  const [tab, setTab] = useState(0);
  return (
    <>
      <PageHeader title="Compare plans" subtitle="Side-by-side cover, add-ons, exclusions and prices" />
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}>
        <Tab label="Compare products" />
        <Tab label="Compare my quotes" />
      </Tabs>
      {tab === 0 ? <ProductComparison /> : <QuoteComparison />}
    </>
  );
}

function ProductComparison() {
  const { data } = useGetQuery("/v1/products");
  const products: any[] = data ?? [];
  const [codes, setCodes] = useState<string[]>(["HLT-IND", "HLT-FLT", "HLT-SUPTOP"]);
  const [diffOnly, setDiffOnly] = useState(false);
  const nav = useNavigate();
  const chosen = products.filter((p) => codes.includes(p.code));
  const coverNames = useMemo(() => Array.from(new Set(chosen.flatMap((p) => p.coverages.map((c: any) => c.name)))), [chosen]);
  const riders = useMemo(() => Array.from(new Set(chosen.flatMap((p) => p.riders))), [chosen]);
  const row = (label: string, values: (string | boolean)[]) => {
    if (diffOnly && new Set(values.map(String)).size === 1) return null;
    return (
      <TableRow key={label}>
        <TableCell component="th" scope="row" sx={{ fontWeight: 600, width: 220 }}>{label}</TableCell>
        {values.map((v, i) => <TableCell key={i}>{typeof v === "boolean" ? (v ? <CheckIcon color="success" fontSize="small" aria-label="included" /> : <RemoveIcon color="disabled" fontSize="small" aria-label="not included" />) : v}</TableCell>)}
      </TableRow>
    );
  };
  return (
    <>
      <Stack direction={{ xs: "column", md: "row" }} spacing={2} alignItems={{ md: "center" }} sx={{ mb: 2 }}>
        <FormControl sx={{ minWidth: 360 }}>
          <InputLabel id="cmp">Products (2–4)</InputLabel>
          <Select labelId="cmp" multiple value={codes} input={<OutlinedInput label="Products (2–4)" />}
            onChange={(e) => setCodes((typeof e.target.value === "string" ? e.target.value.split(",") : e.target.value).slice(0, 4))}
            renderValue={(sel) => <Stack direction="row" spacing={0.5} flexWrap="wrap">{(sel as string[]).map((c) => <Chip key={c} size="small" label={c} />)}</Stack>}>
            {products.map((p) => (
              <MenuItem key={p.code} value={p.code}><Checkbox checked={codes.includes(p.code)} /><ListItemText primary={p.name} secondary={p.line} /></MenuItem>
            ))}
          </Select>
        </FormControl>
        <FormControlLabel control={<Switch checked={diffOnly} onChange={(e) => setDiffOnly(e.target.checked)} />} label="Show differences only" />
      </Stack>
      {chosen.length < 2 ? <Alert severity="info">Choose at least two products.</Alert> : (
        <TableContainer component={Paper}>
          <Table size="small" aria-label="Product comparison">
            <TableHead>
              <TableRow>
                <TableCell />
                {chosen.map((p) => <TableCell key={p.code}><Typography fontWeight={700}>{p.name}</Typography><Typography variant="caption">{p.code}</Typography></TableCell>)}
              </TableRow>
            </TableHead>
            <TableBody>
              {row("Line", chosen.map((p) => p.line.replace("_", " ")))}
              {row(chosen[0].sum_insured_range.label, chosen.map((p) => `${amount(p.sum_insured_range.min)} – ${amount(p.sum_insured_range.max)}`))}
              {coverNames.map((n) => row(n, chosen.map((p) => p.coverages.some((c: any) => c.name === n))))}
              {riders.map((r) => row(`Add-on: ${r.replace(/_/g, " ").toLowerCase()}`, chosen.map((p) => p.riders.includes(r))))}
              {row("Waiting periods", chosen.map((p) => p.waiting_periods ? `${p.waiting_periods.initial_days} d initial · PED ${p.waiting_periods.ped_months >= 999 ? "excluded" : `${p.waiting_periods.ped_months} m`}` : "None"))}
              {row("Key exclusions", chosen.map((p) => p.exclusions.slice(0, 3).join("; ")))}
              {row("Claim types", chosen.map((p) => p.claim_types.map((c: string) => c.replace(/_/g, " ").toLowerCase()).join(", ")))}
              <TableRow>
                <TableCell />
                {chosen.map((p) => <TableCell key={p.code}><Button size="small" variant="contained" onClick={() => nav(`/app/products?quote=${p.code}`)}>Get a quote</Button></TableCell>)}
              </TableRow>
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </>
  );
}

function QuoteComparison() {
  const { data } = useGetQuery("/v1/quotes?limit=50");
  const quotes: any[] = (data?.items ?? []).filter((q: any) => q.status !== "EXPIRED");
  const [ids, setIds] = useState<string[]>([]);
  const [mutate, { data: result, error, isLoading }] = useMutateMutation();
  return (
    <>
      <Paper sx={{ p: 2, mb: 2 }}>
        <Typography variant="subtitle2" sx={{ mb: 1 }}>Pick 2–4 of your quotes</Typography>
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          {quotes.map((q) => (
            <Chip key={q.id} label={`${q.product_name} · ${amount(q.premium.total_premium, q.premium.currency)}`} color={ids.includes(q.id) ? "primary" : "default"}
              onClick={() => setIds(ids.includes(q.id) ? ids.filter((x) => x !== q.id) : [...ids, q.id].slice(-4))} />
          ))}
          {quotes.length === 0 && <Typography color="text.secondary">No active quotes yet.</Typography>}
        </Stack>
        <Button sx={{ mt: 2 }} variant="contained" disabled={ids.length < 2 || isLoading} onClick={() => mutate({ url: "/v1/quotes/compare", body: { quote_ids: ids } })}>Compare</Button>
      </Paper>
      {error && <Alert severity="error">{problemMessage(error)}</Alert>}
      {result && (
        <TableContainer component={Paper}>
          <Table size="small" aria-label="Quote comparison">
            <TableHead><TableRow><TableCell />{result.quotes.map((q: any) => <TableCell key={q.id}><b>{q.product_name}</b></TableCell>)}</TableRow></TableHead>
            <TableBody>
              {result.matrix.map((m: any) => (
                <TableRow key={m.feature}><TableCell sx={{ fontWeight: 600 }}>{m.feature.replace(/_/g, " ")}</TableCell>{m.values.map((v: string, i: number) => <TableCell key={i}>{v || "—"}</TableCell>)}</TableRow>
              ))}
              <TableRow>
                <TableCell sx={{ fontWeight: 600 }}>Best price</TableCell>
                {result.quotes.map((q: any) => {
                  const min = Math.min(...result.quotes.map((x: any) => Number(x.premium.total_premium)));
                  return <TableCell key={q.id}>{Number(q.premium.total_premium) === min ? <Chip size="small" color="success" label="Lowest" /> : null}</TableCell>;
                })}
              </TableRow>
            </TableBody>
          </Table>
        </TableContainer>
      )}
      <Box sx={{ height: 8 }} />
    </>
  );
}
