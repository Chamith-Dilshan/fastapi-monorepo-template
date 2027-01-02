import { expect, test } from "@playwright/test"

test("renders the frontend foundation", async ({ page }) => {
  await page.goto("/")

  await expect(page).toHaveTitle(/FastAPI Monorepo Template/)
  await expect(
    page.getByRole("heading", { name: "FastAPI Monorepo Template" })
  ).toBeVisible()
})
