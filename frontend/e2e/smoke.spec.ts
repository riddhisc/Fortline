import { expect, test } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

test("upload map ask approve smoke", async ({ page }) => {
  await page.goto("/ask");
  await page.getByRole("button", { name: "Load demo data" }).click();
  await expect(page.getByText("Demo data is loaded")).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(page.getByText("18 of 40 Mundra shipments").first()).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Draft email" }).click();
  await expect(page.getByText("Draft saved")).toBeVisible({ timeout: 30_000 });

  await page.goto("/approvals");
  await page.getByRole("button", { name: /Follow-up|email|Delay|INVESTIGATION/i }).first().click();
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Simulated send recorded")).toBeVisible({ timeout: 30_000 });

  await page.goto("/implementation");
  const sample = path.join(root, "data", "samples", "customer_shipments.csv");
  await page.getByLabel("Customer CSV").setInputFiles(sample);
  await expect(page.getByText("Step 2: column mapping")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: /save profile and validate/i }).click();
  await expect(page.getByText("Step 4: implementation report")).toBeVisible({ timeout: 60_000 });
});
