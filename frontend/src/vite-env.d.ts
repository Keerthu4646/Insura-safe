/// <reference types="vite/client" />
interface ImportMetaEnv {
  readonly VITE_AUTH_MODE?: "local" | "msal";
  readonly VITE_ENTRA_CLIENT_ID?: string;
  readonly VITE_ENTRA_AUTHORITY?: string;
  readonly VITE_ENTRA_KNOWN_AUTHORITY?: string;
  readonly VITE_LOCAL_LOGIN?: string;
}
interface ImportMeta { readonly env: ImportMetaEnv }
