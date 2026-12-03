import { PublicClientApplication, type Configuration } from "@azure/msal-browser";

/**
 * Optional Microsoft Entra ID / External ID sign-in (MSAL). Enable with:
 *   VITE_AUTH_MODE=msal  VITE_ENTRA_CLIENT_ID=<spa app id>  VITE_ENTRA_AUTHORITY=https://login.microsoftonline.com/<tenant>
 * The SPA signs in with MSAL, then exchanges the ID token at /v1/auth/entra/exchange for InsuraSafe tokens
 * (app roles -> platform roles). Local e-mail/password sign-in stays available unless VITE_LOCAL_LOGIN=false.
 */
const env = import.meta.env;
export const MSAL_ENABLED = env.VITE_AUTH_MODE === "msal" && !!env.VITE_ENTRA_CLIENT_ID;
export const LOCAL_LOGIN_ENABLED = env.VITE_LOCAL_LOGIN !== "false";

const config: Configuration = {
  auth: {
    clientId: env.VITE_ENTRA_CLIENT_ID ?? "",
    authority: env.VITE_ENTRA_AUTHORITY ?? "https://login.microsoftonline.com/common",
    redirectUri: window.location.origin,
    knownAuthorities: env.VITE_ENTRA_KNOWN_AUTHORITY ? [env.VITE_ENTRA_KNOWN_AUTHORITY] : [],
  },
  cache: { cacheLocation: "sessionStorage" },
};

export const msalInstance = MSAL_ENABLED ? new PublicClientApplication(config) : null;
export const LOGIN_SCOPES = ["openid", "profile", "email"];
