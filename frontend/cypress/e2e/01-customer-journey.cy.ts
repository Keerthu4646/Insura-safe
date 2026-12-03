// Customer: register → KYC → quote → buy → pay → policy documents (AC-IDN-01, AC-QUO-01, AC-POL-01, AC-DOC-01)
describe("Customer buys a motor policy", () => {
  const email = `cy.${Date.now()}@insurasafe.local`;

  it("registers and signs in", () => {
    cy.visit("/register");
    cy.get("input").eq(0).type("Cypress");
    cy.get("input").eq(1).type("Tester");
    cy.get("input[type=email]").type(email);
    cy.get("input[type=password]").type(Cypress.env("password"));
    cy.contains("button", "Create account").click();
    cy.contains("You can now sign in").should("be.visible");
    cy.login(email);
    cy.contains("Overview").should("be.visible");
  });

  it("completes KYC, quotes and buys", () => {
    cy.login(email);
    cy.visit("/app/profile");
    cy.get("input").filter('[value=""]').last().type("ABCDE1234F");
    cy.contains("button", "Verify identity").click();
    cy.contains("KYC verified").should("be.visible");

    cy.visit("/app/products");
    cy.contains("Private Car Comprehensive").parents(".MuiCard-root").contains("Get a quote").click();
    cy.contains("button", "Calculate premium").click();
    cy.contains("Total premium incl. taxes").should("be.visible");
    cy.contains("button", "Explain this premium (AI)").click();
    cy.contains("Premium explained").should("be.visible");
    cy.contains("button", "Go to my quotes to buy").click();

    cy.contains("tr", "Private Car Comprehensive").contains("Buy").click();
    cy.contains("I declare that the information provided is true").click();
    cy.contains("button", "Submit proposal").click();
    cy.contains("Approved! Complete payment").should("be.visible");
    cy.contains("button", "Pay now").click();
    cy.contains("button", "Pay").click();
    cy.contains("button", "Pay successfully").click();
    cy.contains("Payment received").should("be.visible");
    cy.contains("button", "Continue").click();
    cy.contains("td", /POL-MOT-\d{4}-\d{6}/, { timeout: 30000 }).click();
    cy.contains("Policy Schedule", { timeout: 30000 }).should("be.visible");
  });
});
