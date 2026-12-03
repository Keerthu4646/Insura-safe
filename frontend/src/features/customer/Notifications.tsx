import { useNavigate } from "react-router-dom";
import { Alert, Button, List, ListItemButton, ListItemText, Paper, Stack, Switch, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import Grid from "@mui/material/Grid2";
import { useGetQuery, useMutateMutation } from "../../api/api";
import { PageHeader } from "../../components/common";

const CHANNELS = ["EMAIL", "SMS", "IN_APP"];
const CATEGORIES = ["TRANSACTIONAL", "REMINDERS", "MARKETING"];

export default function NotificationsPage() {
  const inbox = useGetQuery("/v1/notifications?limit=50");
  const prefs = useGetQuery("/v1/notifications/preferences");
  const [mutate, { error }] = useMutateMutation();
  const nav = useNavigate();
  const items: { channel: string; category: string; enabled: boolean }[] = prefs.data?.items ?? [];
  const enabled = (ch: string, cat: string) => items.find((p) => p.channel === ch && p.category === cat)?.enabled ?? true;
  const toggle = (ch: string, cat: string) => {
    const next = CHANNELS.flatMap((c) => CATEGORIES.map((k) => ({ channel: c, category: k, enabled: c === ch && k === cat ? !enabled(c, k) : enabled(c, k) })));
    mutate({ url: "/v1/notifications/preferences", method: "PUT", body: { items: next } });
  };
  return (
    <>
      <PageHeader title="Notifications" subtitle="Your messages and how we contact you" />
      {error ? <Alert severity="error" sx={{ mb: 2 }}>Transactional messages (policy, payment and claim updates) can't be switched off.</Alert> : null}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 7 }}>
          <Paper>
            <List>
              {(inbox.data?.items ?? []).map((n: any) => (
                <ListItemButton key={n.id} onClick={() => { mutate({ url: `/v1/notifications/${n.id}/read` }); if (n.link) nav(n.link); }}>
                  <ListItemText primary={<Typography fontWeight={n.read ? 400 : 700}>{n.title}</Typography>}
                    secondary={`${n.body} · ${new Date(n.created_at).toLocaleString()}`} />
                </ListItemButton>
              ))}
              {(inbox.data?.items ?? []).length === 0 && <Typography sx={{ p: 2 }} color="text.secondary">No notifications yet.</Typography>}
            </List>
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, md: 5 }}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h6" sx={{ mb: 1 }}>Preferences</Typography>
            <Table size="small" aria-label="Notification preferences">
              <TableHead><TableRow><TableCell />{CHANNELS.map((c) => <TableCell key={c} align="center">{c.replace("_", "-").toLowerCase()}</TableCell>)}</TableRow></TableHead>
              <TableBody>
                {CATEGORIES.map((cat) => (
                  <TableRow key={cat}>
                    <TableCell>{cat.toLowerCase()}</TableCell>
                    {CHANNELS.map((ch) => (
                      <TableCell key={ch} align="center">
                        <Switch size="small" checked={enabled(ch, cat)} disabled={cat === "TRANSACTIONAL"} onChange={() => toggle(ch, cat)}
                          inputProps={{ "aria-label": `${cat} via ${ch}` }} />
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <Stack sx={{ mt: 1 }}><Typography variant="caption" color="text.secondary">Marketing messages are only sent with your consent.</Typography></Stack>
            <Button sx={{ mt: 1 }} size="small" onClick={() => nav("/app/profile")}>Manage consents</Button>
          </Paper>
        </Grid>
      </Grid>
    </>
  );
}
