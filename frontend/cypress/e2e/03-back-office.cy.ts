// Back office: dashboard, risk rules, claims desk, audit (AC-ADM-*, AC-AUD-01)
describe("Back office", () => {
  it("admin sees dashboard and documents/RAG", () => {
    cy.login("admin@insurasafe.local");
    cy.contains("Operations dashboard").should("be.visible");
    cy.visit("/admin/documents");
    cy.contains("Indexed sources").should("be.visible");
  });

  it("underwriter sees risk rules in force", () => {
    cy.login("underwriter@insurasafe.local");
    cy.visit("/admin/risk-rules");
    cy.contains(/In force: v/).should("be.visible");
    cy.contains("RR-12").should("be.visible");
  });

  it("auditor verifies the hash chain", () => {
    cy.login("auditor@insurasafe.local");
    cy.visit("/admin/audit");
    cy.contains("button", "Verify chain integrity").click();
    cy.contains("Chain valid").should("be.visible");
  });

  it("customers cannot open the admin console", () => {
    cy.login("customer@insurasafe.local");
    cy.visit("/admin");
    cy.location("pathname").should("eq", "/app");
  });
});
