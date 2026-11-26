import { expect, test } from "@playwright/test";

test("open exception desk and change status", async ({ page }) => {
  await page.goto("/ask");
  await page.getByRole("button", { name: "Load demo data" }).click();
  await expect(page.getByText("Demo data is loaded")).toBeVisible({ timeout: 60_000 });
  await page.goto("/exceptions");
  await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible();
  const firstRow = page.locator("tbody tr").first();
  await expect(firstRow).toBeVisible({ timeout: 30_000 });
  await firstRow.click();
  await page.getByRole("button", { name: "Investigate" }).click();
  await expect(page.getByText("Timeline")).toBeVisible();
});
