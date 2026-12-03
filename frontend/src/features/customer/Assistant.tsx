import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Alert, Box, Button, Chip, IconButton, Link, List, ListItemButton, ListItemText, Paper, Stack, TextField, Tooltip, Typography } from "@mui/material";
import SendIcon from "@mui/icons-material/Send";
import ThumbUpIcon from "@mui/icons-material/ThumbUpOffAlt";
import ThumbDownIcon from "@mui/icons-material/ThumbDownOffAlt";
import SmartToyIcon from "@mui/icons-material/SmartToy";
import { openDocument, useGetQuery, useMutateMutation } from "../../api/api";
import { useAppSelector } from "../../app/store";
import { PageHeader } from "../../components/common";

interface Citation { n: number; doc_id: string; version: number; title: string; section: string; page: number }
interface Msg { id: string; role: string; content: string; citations?: Citation[]; guardrail_flags?: string[]; suggested_actions?: { type: string; ref: string; label?: string }[]; grounded?: boolean }

/** Renders plain text safely (no HTML injection) and turns [n] markers into citation chips. */
function Answer({ text, citations, onCite }: { text: string; citations: Citation[]; onCite: (c: Citation) => void }) {
  const parts = text.split(/(\[\d+\])/g);
  return (
    <Typography component="div" sx={{ whiteSpace: "pre-wrap" }}>
      {parts.map((p, i) => {
        const m = p.match(/^\[(\d+)\]$/);
        const c = m && citations.find((x) => x.n === Number(m[1]));
        return c ? <Chip key={i} size="small" label={m![1]} onClick={() => onCite(c)} sx={{ mx: 0.25, height: 20 }} color="primary" variant="outlined" /> : <span key={i}>{p}</span>;
      })}
    </Typography>
  );
}

export default function AssistantPage() {
  const token = useAppSelector((s) => s.auth.token);
  const convs = useGetQuery("/v1/assistant/conversations?limit=30");
  const [mutate] = useMutateMutation();
  const [cid, setCid] = useState<string | null>(null);
  const conv = useGetQuery(`/v1/assistant/conversations/${cid}`, { skip: !cid });
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const nav = useNavigate();

  useEffect(() => { if (conv.data) setMsgs(conv.data.messages); }, [conv.data]);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  const start = async () => {
    const c = await mutate({ url: "/v1/assistant/conversations", body: {} }).unwrap();
    setCid(c.id);
    setMsgs(c.messages);
  };

  const send = async () => {
    if (!input.trim() || !cid) return;
    const text = input;
    setInput("");
    setErr("");
    setBusy(true);
    setMsgs((m) => [...m, { id: `u${Date.now()}`, role: "user", content: text }, { id: "pending", role: "assistant", content: "" }]);
    try {
      const r = await fetch(`/v1/assistant/conversations/${cid}/messages`, {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ content: text }),
      });
      if (!r.ok || !r.body) {
        const p = await r.json().catch(() => ({}));
        throw new Error(p.detail || p.title || `Request failed (${r.status})`);
      }
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const events = buf.split("\n\n");
        buf = events.pop() ?? "";
        for (const ev of events) {
          const type = ev.match(/^event: (.+)$/m)?.[1];
          const data = JSON.parse(ev.match(/^data: (.+)$/m)?.[1] ?? "{}");
          if (type === "token") setMsgs((m) => m.map((x) => (x.id === "pending" ? { ...x, content: x.content + data.text } : x)));
          if (type === "done") setMsgs((m) => m.map((x) => (x.id === "pending" ? data : x)));
        }
      }
    } catch (e) {
      setErr((e as Error).message);
      setMsgs((m) => m.filter((x) => x.id !== "pending"));
    } finally {
      setBusy(false);
      convs.refetch();
    }
  };

  return (
    <>
      <PageHeader title="AI assistant" subtitle="Answers come from your documents and our product wordings, with sources. Decisions are always made by our team." />
      <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
        <Paper sx={{ width: { md: 260 }, p: 1, flexShrink: 0 }}>
          <Button fullWidth variant="contained" onClick={start} sx={{ mb: 1 }}>New conversation</Button>
          <List dense>
            {(convs.data?.items ?? []).map((c: any) => (
              <ListItemButton key={c.id} selected={c.id === cid} onClick={() => setCid(c.id)}><ListItemText primary={c.title} secondary={c.status} /></ListItemButton>
            ))}
          </List>
        </Paper>
        <Paper sx={{ flexGrow: 1, p: 2, display: "flex", flexDirection: "column", minHeight: 520 }}>
          {!cid ? (
            <Stack alignItems="center" justifyContent="center" sx={{ flexGrow: 1 }} spacing={2}>
              <SmartToyIcon color="primary" sx={{ fontSize: 56 }} />
              <Typography>Ask about your cover, exclusions, claims or premiums.</Typography>
              <Button variant="contained" onClick={start}>Start</Button>
            </Stack>
          ) : (
            <>
              <Box sx={{ flexGrow: 1, overflowY: "auto", maxHeight: 560 }} aria-live="polite">
                {msgs.map((m) => (
                  <Box key={m.id} sx={{ display: "flex", justifyContent: m.role === "user" ? "flex-end" : "flex-start", mb: 1.5 }}>
                    <Paper sx={{ p: 1.5, maxWidth: "80%", bgcolor: m.role === "user" ? "primary.main" : "#F3F6FB", color: m.role === "user" ? "white" : "inherit" }}>
                      {m.role === "user" ? <Typography sx={{ whiteSpace: "pre-wrap" }}>{m.content}</Typography> :
                        <Answer text={m.content || "…"} citations={m.citations ?? []} onCite={(c) => openDocument(token, c.doc_id, c.version)} />}
                      {m.role === "assistant" && (m.citations?.length ?? 0) > 0 && (
                        <Box sx={{ mt: 1 }}>
                          <Typography variant="caption" color="text.secondary">Sources</Typography>
                          {m.citations!.map((c) => (
                            <Typography key={c.n} variant="caption" display="block">
                              [{c.n}] <Link component="button" onClick={() => openDocument(token, c.doc_id, c.version)}>{c.title}</Link> — {c.section}, p.{c.page}
                            </Typography>
                          ))}
                        </Box>
                      )}
                      {m.role === "assistant" && (m.suggested_actions?.length ?? 0) > 0 && (
                        <Stack direction="row" spacing={1} sx={{ mt: 1, flexWrap: "wrap" }}>
                          {m.suggested_actions!.map((a, i) => (
                            <Button key={i} size="small" variant="outlined" onClick={async () => {
                              if (a.type === "OPEN_POLICY") nav(`/app/policies/${a.ref}`);
                              if (a.type === "START_CLAIM") nav("/app/claims/new");
                              if (a.type === "GET_QUOTE") nav("/app/products");
                              if (a.type === "HANDOFF") { await mutate({ url: `/v1/assistant/conversations/${cid}/handoff` }); conv.refetch(); }
                            }}>{a.label ?? a.type.replace("_", " ").toLowerCase()}</Button>
                          ))}
                        </Stack>
                      )}
                      {m.role === "assistant" && m.id !== "pending" && !m.id.startsWith("u") && (m.citations?.length ?? 0) > 0 && (
                        <Stack direction="row" sx={{ mt: 0.5 }}>
                          <Tooltip title="Helpful"><IconButton size="small" onClick={() => mutate({ url: `/v1/assistant/messages/${m.id}/feedback`, body: { rating: "UP" } })}><ThumbUpIcon fontSize="inherit" /></IconButton></Tooltip>
                          <Tooltip title="Not helpful"><IconButton size="small" onClick={() => mutate({ url: `/v1/assistant/messages/${m.id}/feedback`, body: { rating: "DOWN" } })}><ThumbDownIcon fontSize="inherit" /></IconButton></Tooltip>
                        </Stack>
                      )}
                    </Paper>
                  </Box>
                ))}
                <div ref={bottom} />
              </Box>
              {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
              {conv.data?.status === "HANDED_OFF" && <Alert severity="info" sx={{ mb: 1 }}>A member of our team will contact you.</Alert>}
              <Stack direction="row" spacing={1} component="form" onSubmit={(e) => { e.preventDefault(); send(); }}>
                <TextField fullWidth size="small" placeholder="e.g. Am I covered for flood damage? What's my claim status?" value={input} onChange={(e) => setInput(e.target.value)} disabled={busy || conv.data?.status === "HANDED_OFF"} inputProps={{ maxLength: 4000, "aria-label": "Message" }} />
                <IconButton type="submit" color="primary" disabled={busy} aria-label="Send"><SendIcon /></IconButton>
              </Stack>
            </>
          )}
        </Paper>
      </Stack>
    </>
  );
}
