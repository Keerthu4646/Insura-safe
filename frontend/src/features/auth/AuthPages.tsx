import { useState, type ChangeEvent, type FormEvent, type ReactNode } from "react";
import { Link as RouterLink, useNavigate, useSearchParams } from "react-router-dom";
import { Alert, Box, Button, Divider, Link, Paper, Stack, TextField, Typography } from "@mui/material";
import ShieldIcon from "@mui/icons-material/Shield";
import { isStaff, problemMessage, setSession, useMutateMutation, type SessionUser } from "../../api/api";
import { LOCAL_LOGIN_ENABLED, LOGIN_SCOPES, MSAL_ENABLED, msalInstance } from "../../auth/msal";
import { useAppDispatch } from "../../app/store";

function Shell({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2, background: "linear-gradient(135deg,#EEF3FF 0%,#F6F8FB 60%)" }}>
      <Paper sx={{ p: 4, width: "100%", maxWidth: 440 }}>
        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 3 }}>
          <ShieldIcon color="primary" fontSize="large" />
          <Typography variant="h5" fontWeight={800}>InsuraSafe</Typography>
        </Stack>
        <Typography variant="h6" component="h1" sx={{ mb: 2 }}>{title}</Typography>
        {children}
      </Paper>
    </Box>
  );
}

export function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfa, setMfa] = useState<{ token: string; code: string } | null>(null);
  const [error, setError] = useState("");
  const [mutate, { isLoading }] = useMutateMutation();
  const dispatch = useAppDispatch();
  const nav = useNavigate();

  const finish = (res: { access_token: string; user: SessionUser }) => {
    dispatch(setSession({ token: res.access_token, user: res.user }));
    nav(isStaff(res.user) && !res.user.roles.includes("CUSTOMER") ? "/admin" : "/app");
  };
  /** MSAL popup sign-in, then exchange the Entra ID token for InsuraSafe tokens (roles from Entra app roles). */
  const microsoft = async () => {
    setError("");
    try {
      await msalInstance!.initialize();
      const res = await msalInstance!.loginPopup({ scopes: LOGIN_SCOPES, prompt: "select_account" });
      finish(await mutate({ url: "/v1/auth/entra/exchange", body: { id_token: res.idToken } }).unwrap());
    } catch (err) {
      setError(problemMessage(err) === "Something went wrong" ? `Microsoft sign-in failed: ${(err as Error).message ?? ""}` : problemMessage(err));
    }
  };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      if (mfa) return finish(await mutate({ url: "/v1/auth/mfa/verify", body: { mfa_token: mfa.token, code: mfa.code } }).unwrap());
      const res = await mutate({ url: "/v1/auth/login", body: { email, password } }).unwrap();
      if (res.mfa_required) setMfa({ token: res.mfa_token, code: "" });
      else finish(res);
    } catch (err) {
      setError(problemMessage(err));
    }
  };
  return (
    <Shell title={mfa ? "Enter your verification code" : "Sign in"}>
      {MSAL_ENABLED && (
        <Stack spacing={2} sx={{ mb: 2 }}>
          <Button variant="outlined" size="large" onClick={microsoft} disabled={isLoading}>Sign in with Microsoft</Button>
          {LOCAL_LOGIN_ENABLED && <Divider>or</Divider>}
        </Stack>
      )}
      {LOCAL_LOGIN_ENABLED && <form onSubmit={submit} noValidate>
        <Stack spacing={2}>
          {error && <Alert severity="error">{error}</Alert>}
          {!mfa ? (
            <>
              <TextField label="E-mail" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required fullWidth />
              <TextField label="Password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required fullWidth />
            </>
          ) : (
            <TextField label="6-digit code" inputMode="numeric" value={mfa.code} onChange={(e) => setMfa({ ...mfa, code: e.target.value })} autoFocus />
          )}
          <Button type="submit" variant="contained" size="large" disabled={isLoading}>Continue</Button>
          <Stack direction="row" justifyContent="space-between">
            <Link component={RouterLink} to="/register">Create an account</Link>
            <Link component={RouterLink} to="/forgot-password">Forgot password?</Link>
          </Stack>
          <Divider />
          <Typography variant="caption" color="text.secondary">
            Demo accounts (local only): customer@insurasafe.local, admin@, underwriter@, adjuster@, actuary@, pricing@, analyst@, auditor@insurasafe.local
            — password <b>InsuraSafe@2026</b>
          </Typography>
        </Stack>
      </form>}
      {!LOCAL_LOGIN_ENABLED && error && <Alert severity="error">{error}</Alert>}
    </Shell>
  );
}

export function RegisterPage() {
  const [f, setF] = useState({ first_name: "", last_name: "", email: "", password: "", phone_e164: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [mutate, { isLoading }] = useMutateMutation();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      const body = { ...f, phone_e164: f.phone_e164 || undefined, accept_terms_version: "v1" };
      const r = await mutate({ url: "/v1/auth/register", body }).unwrap();
      setMsg({ ok: true, text: `${r.message} You can now sign in.` });
    } catch (err) {
      setMsg({ ok: false, text: problemMessage(err) });
    }
  };
  const set = (k: keyof typeof f) => (e: ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Shell title="Create your account">
      <form onSubmit={submit}>
        <Stack spacing={2}>
          {msg && <Alert severity={msg.ok ? "success" : "error"}>{msg.text}</Alert>}
          <Stack direction="row" spacing={2}>
            <TextField label="First name" value={f.first_name} onChange={set("first_name")} required fullWidth />
            <TextField label="Last name" value={f.last_name} onChange={set("last_name")} required fullWidth />
          </Stack>
          <TextField label="E-mail" type="email" value={f.email} onChange={set("email")} required />
          <TextField label="Mobile (optional, e.g. +919876543210)" value={f.phone_e164} onChange={set("phone_e164")} />
          <TextField label="Password" type="password" value={f.password} onChange={set("password")} helperText="At least 12 characters with letters and numbers" required />
          <Typography variant="caption" color="text.secondary">By creating an account you accept the terms of use and privacy notice (v1).</Typography>
          <Button type="submit" variant="contained" disabled={isLoading}>Create account</Button>
          <Link component={RouterLink} to="/login">Already have an account? Sign in</Link>
        </Stack>
      </form>
    </Shell>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [done, setDone] = useState("");
  const [mutate] = useMutateMutation();
  return (
    <Shell title="Reset your password">
      <Stack spacing={2} component="form" onSubmit={async (e: FormEvent) => { e.preventDefault(); const r = await mutate({ url: "/v1/auth/password/forgot", body: { email } }).unwrap(); setDone(r.message); }}>
        {done && <Alert severity="success">{done} (Locally, open Mailpit at http://localhost:8025.)</Alert>}
        <TextField label="E-mail" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <Button type="submit" variant="contained">Send reset link</Button>
        <Link component={RouterLink} to="/login">Back to sign in</Link>
      </Stack>
    </Shell>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const [pw, setPw] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [mutate] = useMutateMutation();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await mutate({ url: "/v1/auth/password/reset", body: { token: params.get("token") ?? "", new_password: pw } }).unwrap();
      setMsg({ ok: true, text: "Password updated. You can sign in now." });
    } catch (err) {
      setMsg({ ok: false, text: problemMessage(err) });
    }
  };
  return (
    <Shell title="Choose a new password">
      <Stack spacing={2} component="form" onSubmit={submit}>
        {msg && <Alert severity={msg.ok ? "success" : "error"}>{msg.text}</Alert>}
        <TextField label="New password" type="password" value={pw} onChange={(e) => setPw(e.target.value)} required />
        <Button type="submit" variant="contained">Save password</Button>
        <Link component={RouterLink} to="/login">Sign in</Link>
      </Stack>
    </Shell>
  );
}
