import { amount, hasRole, isStaff, money, problemMessage } from "../api/api";

describe("api helpers", () => {
  it("formats RFC 9457 problems with field errors", () => {
    const msg = problemMessage({ data: { title: "Validation failed", status: 422, code: "VALIDATION_FAILED", detail: "Bad", errors: [{ field: "age", message: "too low" }] } });
    expect(msg).toBe("Bad (age: too low)");
  });
  it("detects staff and roles", () => {
    const u = { id: "u", email: "e", first_name: "", last_name: "", roles: ["UNDERWRITER"], user_type: "STAFF" };
    expect(isStaff(u)).toBe(true);
    expect(hasRole(u, "ACTUARY", "UNDERWRITER")).toBe(true);
    expect(isStaff({ ...u, roles: ["CUSTOMER"] })).toBe(false);
  });
  it("formats money from decimal strings without float arithmetic surprises", () => {
    expect(money({ amount: "12345.60", currency: "INR" })).toContain("12,345.60");
    expect(amount(undefined)).toBe("-");
  });
});
