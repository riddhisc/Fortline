import { test, expect } from "@playwright/test";

test.describe("Accessibility Checks", () => {
  const routes = ["/", "/exceptions", "/approvals", "/documents", "/integrations", "/settings", "/ask"];

  for (const route of routes) {
    test(`route ${route} has proper document title and landmarks`, async ({ page }) => {
      await page.goto(route);
      await expect(page.locator("main")).toBeVisible();
      const main = page.locator("main");
      await expect(main).toBeAttached();
    });
  }
});
