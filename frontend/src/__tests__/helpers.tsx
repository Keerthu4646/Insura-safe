import type { ReactNode } from "react";
import { Provider } from "react-redux";
import { MemoryRouter } from "react-router-dom";
import { ThemeProvider } from "@mui/material";
import { render } from "@testing-library/react";
import { store } from "../app/store";
import { theme } from "../app/theme";

export function renderWithProviders(ui: ReactNode, route = "/") {
  return render(<Provider store={store}><ThemeProvider theme={theme}><MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter></ThemeProvider></Provider>);
}
