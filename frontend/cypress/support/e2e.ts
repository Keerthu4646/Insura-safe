/// <reference types="cypress" />
declare global {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace Cypress {
    interface Chainable {
      login(email: string): Chainable<void>;
      apiLogin(email: string): Chainable<string>;
    }
  }
}

Cypress.Commands.add("login", (email: string) => {
  cy.visit("/login");
  cy.get("input[type=email]").clear().type(email);
  cy.get("input[type=password]").clear().type(Cypress.env("password"), { log: false });
  cy.contains("button", "Continue").click();
  cy.location("pathname").should("match", /^\/(app|admin)/);
});

Cypress.Commands.add("apiLogin", (email: string) =>
  cy.request("POST", "/v1/auth/login", { email, password: Cypress.env("password") }).its("body.access_token"));

export {};
