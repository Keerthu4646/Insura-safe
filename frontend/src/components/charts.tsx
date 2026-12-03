import { Box, Stack, Typography, useTheme } from "@mui/material";

const PALETTE = ["#0B5FFF", "#0F766E", "#B45309", "#7C3AED", "#BE185D", "#0891B2", "#4D7C0F", "#9F1239", "#1D4ED8", "#A16207"];

export interface Datum { label: string; value: number }

/** Accessible horizontal bar chart (SVG, no dependencies). */
export function BarChart({ data, format = (v) => v.toLocaleString("en-IN"), title }: { data: Datum[]; format?: (v: number) => string; title: string }) {
  const theme = useTheme();
  const max = Math.max(1, ...data.map((d) => d.value));
  if (!data.length) return <Typography color="text.secondary">No data yet.</Typography>;
  return (
    <Box role="img" aria-label={`${title}: ${data.map((d) => `${d.label} ${format(d.value)}`).join(", ")}`}>
      {data.map((d, i) => (
        <Stack key={d.label} direction="row" alignItems="center" spacing={1} sx={{ mb: 0.75 }}>
          <Typography variant="caption" sx={{ width: 110, flexShrink: 0 }} noWrap title={d.label}>{d.label}</Typography>
          <Box sx={{ flexGrow: 1, height: 18, bgcolor: theme.palette.action.hover, borderRadius: 1 }}>
            <Box sx={{ width: `${(d.value / max) * 100}%`, height: "100%", bgcolor: PALETTE[i % PALETTE.length], borderRadius: 1, transition: "width .4s" }} />
          </Box>
          <Typography variant="caption" sx={{ width: 90, textAlign: "right" }}>{format(d.value)}</Typography>
        </Stack>
      ))}
    </Box>
  );
}

/** Donut chart with legend. */
export function DonutChart({ data, title, size = 150 }: { data: Datum[]; title: string; size?: number }) {
  const theme = useTheme();
  const total = data.reduce((s, d) => s + d.value, 0);
  const r = size / 2 - 12;
  const c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <Stack direction="row" spacing={2} alignItems="center" role="img" aria-label={`${title}: ${data.map((d) => `${d.label} ${d.value}`).join(", ")}`}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={theme.palette.action.hover} strokeWidth={18} />
        {total > 0 && data.map((d, i) => {
          const len = (d.value / total) * c;
          const el = <circle key={d.label} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={PALETTE[i % PALETTE.length]} strokeWidth={18}
            strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-offset} transform={`rotate(-90 ${size / 2} ${size / 2})`} />;
          offset += len;
          return el;
        })}
        <text x="50%" y="50%" textAnchor="middle" dominantBaseline="central" fill={theme.palette.text.primary} fontSize="20" fontWeight="700">{total}</text>
      </svg>
      <Stack spacing={0.5}>
        {data.map((d, i) => (
          <Stack key={d.label} direction="row" spacing={1} alignItems="center">
            <Box sx={{ width: 10, height: 10, borderRadius: "2px", bgcolor: PALETTE[i % PALETTE.length] }} />
            <Typography variant="caption">{d.label} · {d.value}</Typography>
          </Stack>
        ))}
      </Stack>
    </Stack>
  );
}

/** Column time series (sparkline style). */
export function ColumnSeries({ points, format = (v) => v.toLocaleString("en-IN"), height = 160 }: { points: { t: string; v: number }[]; format?: (v: number) => string; height?: number }) {
  const max = Math.max(1, ...points.map((p) => p.v));
  if (!points.length) return <Typography color="text.secondary">No data in this range.</Typography>;
  return (
    <Stack direction="row" alignItems="flex-end" spacing={0.5} sx={{ height }} role="img" aria-label={points.map((p) => `${p.t}: ${format(p.v)}`).join(", ")}>
      {points.map((p) => (
        <Box key={p.t} title={`${p.t}: ${format(p.v)}`} sx={{ flex: 1, maxWidth: 32, height: `${Math.max(2, (p.v / max) * 100)}%`, bgcolor: "primary.main", borderRadius: "4px 4px 0 0" }} />
      ))}
    </Stack>
  );
}
