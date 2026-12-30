import { expect, test } from "@playwright/test";

test("dashboard renders clean navigation without Voice Studio or Properties", async ({
  page,
}) => {
  await page.route("**/api/status", (r) =>
    r.fulfill({
      json: {
        missing: [],
        provider: "sarvam",
        model: "sarvam-105b-conversations",
        ttsProvider: "sarvam",
        sttProvider: "sarvam",
      },
    }),
  );
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await expect(page.getByText("Voice studio")).toHaveCount(0);
  await expect(page.getByText("Properties & docs")).toHaveCount(0);

  await page.getByLabel("Theme").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "Dark");
});
