import { test, expect } from "@playwright/test";

test.describe("Fortline User Journeys", () => {
  test("loads overview and displays operations workspace", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("text=Fortline")).toBeVisible();
    await expect(page.locator("text=Keep every shipment")).toBeVisible();
  });

  test("exception desk navigation and list view", async ({ page }) => {
    await page.goto("/exceptions");
    await expect(page).toHaveURL(/.*exceptions/);
  });

  test("ask fortline assistant layout", async ({ page }) => {
    await page.goto("/ask");
    await expect(page.locator("text=Ask Fortline")).toBeVisible();
  });
});
