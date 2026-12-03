import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { CssBaseline, ThemeProvider, type PaletteMode } from "@mui/material";
import { makeTheme } from "./theme";

interface Ctx { mode: PaletteMode; toggle: () => void }
const ColorModeContext = createContext<Ctx>({ mode: "light", toggle: () => undefined });

function initial(): PaletteMode {
  try {
    const saved = localStorage.getItem("insurasafe.colorMode");
    if (saved === "dark" || saved === "light") return saved;
  } catch { /* storage unavailable */ }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function ColorModeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<PaletteMode>(initial);
  const value = useMemo(() => ({
    mode,
    toggle: () => setMode((m) => {
      const next = m === "light" ? "dark" : "light";
      try { localStorage.setItem("insurasafe.colorMode", next); } catch { /* ignore */ }
      return next;
    }),
  }), [mode]);
  const theme = useMemo(() => makeTheme(mode), [mode]);
  return (
    <ColorModeContext.Provider value={value}>
      <ThemeProvider theme={theme}><CssBaseline />{children}</ThemeProvider>
    </ColorModeContext.Provider>
  );
}

export const useColorMode = () => useContext(ColorModeContext);
