import { expect, test } from "@playwright/test";

// Needs the daemon and the built app: playwright.config.ts starts both.
test("the app shows the live daemon, Home and the module areas", async ({ page }) => {
  await page.goto("/#token=e2e-token");
  await expect(page.getByTestId("state")).toContainText("running");
  await expect(page.locator('[data-area="home"]')).toHaveAttribute("aria-current", "page");
  await expect(page.locator('[data-area="settings"]')).toBeVisible();
});
