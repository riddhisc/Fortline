import { expect, test } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

test("upload document and inspect parsed text", async ({ page }) => {
  await page.goto("/documents");
  const fixture = path.join(root, "tests", "fixtures", "synthetic_docs", "commercial_invoice_1page.pdf");
  await page.getByLabel("Document file").setInputFiles(fixture);
  await page.getByRole("button", { name: "Upload document" }).click();
  await expect(page.getByText("Uploaded and queued for processing.")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("commercial_invoice_1page.pdf")).toBeVisible();
  await expect(async () => {
    await page.reload();
    await page.getByRole("table").getByText("commercial_invoice_1page.pdf").click();
    await expect(page.getByText("Page 1 · text")).toBeVisible({ timeout: 5_000 });
  }).toPass({ timeout: 60_000 });
  await expect(page.getByText("Invoice No: INV-SYN-1001")).toBeVisible();
});
