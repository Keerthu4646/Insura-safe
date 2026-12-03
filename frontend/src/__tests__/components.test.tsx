import { screen } from "@testing-library/react";
import { DataTable, StatusChip } from "../components/common";
import { BarChart, DonutChart } from "../components/charts";
import { QuoteBreakdown } from "../features/customer/Products";
import { ClaimTracker } from "../features/customer/Pages";
import { renderWithProviders } from "./helpers";

const quote = {
  id: "quo_1", valid_until: "2026-12-31",
  premium: { currency: "INR", base_premium: "1000.00", net_premium: "1080.00", total_premium: "1274.40", ruleset_version: "2026.1",
    loadings: [{ code: "AGE_BAND", amount: "200.00" }], riders: [], discounts: [{ code: "ONLINE", amount: "120.00" }],
    taxes: [{ code: "GST", rate_pct: 18, amount: "194.40" }], explanations: ["Base: 1000", "AGE_BAND x1.2"] },
};

describe("components", () => {
  it("StatusChip humanises status", () => {
    renderWithProviders(<StatusChip status="AWAITING_PAYMENT" />);
    expect(screen.getByText("AWAITING PAYMENT")).toBeInTheDocument();
  });
  it("DataTable renders rows and empty state", () => {
    const { rerender } = renderWithProviders(<DataTable rows={[{ a: "x" }]} columns={[{ label: "A", render: (r) => r.a }]} />);
    expect(screen.getByText("x")).toBeInTheDocument();
    rerender(<DataTable rows={[]} columns={[{ label: "A", render: (r) => r.a }]} empty="none" />);
    expect(screen.getByText("none")).toBeInTheDocument();
  });
  it("QuoteBreakdown shows itemised premium and explanations", () => {
    renderWithProviders(<QuoteBreakdown quote={quote} />);
    expect(screen.getByText(/Loading · AGE BAND/)).toBeInTheDocument();
    expect(screen.getByText(/Discount · ONLINE/)).toBeInTheDocument();
    expect(screen.getByText("GST 18%")).toBeInTheDocument();
    expect(screen.getByText("AGE_BAND x1.2")).toBeInTheDocument();
  });
  it("ClaimTracker marks rejected claims as errors", () => {
    renderWithProviders(<ClaimTracker status="REJECTED" />);
    expect(screen.getByText("rejected")).toBeInTheDocument();
  });
  it("charts expose accessible labels", () => {
    renderWithProviders(<><BarChart title="GWP" data={[{ label: "MOT", value: 10 }]} /><DonutChart title="Mix" data={[{ label: "a", value: 2 }, { label: "b", value: 3 }]} /></>);
    expect(screen.getByRole("img", { name: /GWP: MOT/ })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Mix: a 2, b 3/ })).toBeInTheDocument();
  });
});
