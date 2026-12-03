import { createTheme, type PaletteMode } from "@mui/material/styles";

export function makeTheme(mode: PaletteMode) {
  const dark = mode === "dark";
  return createTheme({
    palette: {
      mode,
      primary: { main: dark ? "#7AA2FF" : "#0B5FFF" },
      secondary: { main: dark ? "#5EEAD4" : "#0F766E" },
      success: { main: dark ? "#4ADE80" : "#15803D" },
      warning: { main: dark ? "#FBBF24" : "#B45309" },
      background: dark ? { default: "#0B1220", paper: "#111A2E" } : { default: "#F6F8FB", paper: "#FFFFFF" },
      text: dark ? { primary: "#E5E7EB", secondary: "#9CA3AF" } : { primary: "#1F2937", secondary: "#4B5563" },
      divider: dark ? "#22304D" : "#E5E7EB",
    },
    shape: { borderRadius: 12 },
    typography: {
      fontFamily: '"Inter", "Segoe UI", Roboto, system-ui, sans-serif',
      h3: { fontWeight: 800, letterSpacing: -1 },
      h4: { fontWeight: 700, letterSpacing: -0.5 },
      h5: { fontWeight: 700 },
      h6: { fontWeight: 600 },
      button: { textTransform: "none", fontWeight: 600 },
    },
    components: {
      MuiPaper: { defaultProps: { elevation: 0 }, styleOverrides: { root: ({ theme }) => ({ border: `1px solid ${theme.palette.divider}`, backgroundImage: "none" }) } },
      MuiAppBar: { styleOverrides: { root: { border: "none" } } },
      MuiCard: { defaultProps: { elevation: 0 } },
      MuiButton: { defaultProps: { disableElevation: true } },
      MuiTableCell: { styleOverrides: { head: ({ theme }) => ({ fontWeight: 600, background: theme.palette.mode === "dark" ? "#16213A" : "#F9FAFB" }) } },
      MuiChip: { styleOverrides: { root: { fontWeight: 600 } } },
    },
  });
}

/** Back-compat export used by tests. */
export const theme = makeTheme("light");
