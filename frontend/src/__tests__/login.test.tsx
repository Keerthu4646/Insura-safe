import { screen } from "@testing-library/react";
import { LoginPage } from "../features/auth/AuthPages";
import { renderWithProviders } from "./helpers";

it("login page renders accessible form with demo hint", () => {
  renderWithProviders(<LoginPage />, "/login");
  expect(screen.getByLabelText(/E-mail/i)).toBeInTheDocument();
  expect(screen.getByLabelText(/Password/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Continue" })).toBeInTheDocument();
  expect(screen.queryByText(/Sign in with Microsoft/)).not.toBeInTheDocument();
});
