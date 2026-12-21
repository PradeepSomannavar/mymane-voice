import { test, expect } from "@playwright/test";
test("two local LiveKit participants exchange synthetic audio", async ({
  page,
  request,
}) => {
  test.skip(
    !(await (await request.get("/api/status")).json()).local,
    "Local mode only",
  );
  await page.goto("/");
  await page.getByText("Local server").click();
  await page.getByText("Test local audio").click();
  await expect(page.getByRole("status")).toContainText(
    "Audio received in both directions",
    { timeout: 22000 },
  );
  expect(await page.locator("audio").count()).toBe(0);
});
test("sample, history and appearance", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Local server")).toBeVisible();
  if (process.env.TRIAL_CAPTURE)
    await page.screenshot({ path: process.env.TRIAL_CAPTURE, fullPage: true });
  await page.getByText("Play sample call").click();
  await expect(page.getByText(/Namaskara/)).toBeVisible();
  await page.getByText("Pause", { exact: true }).click();
  await page.getByText("Resume", { exact: true }).click();
  await page.getByText("End call", { exact: true }).click();
  await page.getByText("Session history", { exact: true }).click();
  await page.locator("dialog .option").first().click();
  await expect(page.locator("dialog")).toContainText("Namaskara");
  await page.keyboard.press("Escape");
  await page.getByLabel("Theme").click();
  await page.getByText("Dark", { exact: true }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "Dark");
});
test("narrow layout and absent provider settings", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/status", (r) =>
    r.fulfill({ json: { missing: ["LIVEKIT_URL"], rates: null } }),
  );
  await page.goto("/");
  await page.getByText("Rental enquiry", { exact: true }).click();
  await page.getByText(/Language switch/).click();
  await expect(
    page.getByText("Kannada + English", { exact: true }),
  ).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  if (process.env.TRIAL_CAPTURE)
    await page.screenshot({
      path: process.env.TRIAL_CAPTURE.replace(".png", "-mobile.png"),
      fullPage: true,
    });
  await page.getByText("Live mic", { exact: true }).click();
  await page.getByText("Set up live mic").click();
  await expect(page.locator("dialog")).toContainText("LIVEKIT_URL");
});
test("reject microphone denial before requesting a room", async ({ page }) => {
  let requested = false;
  await page.route("**/api/status", (r) =>
    r.fulfill({ json: { missing: [], rates: null } }),
  );
  await page.route("**/api/join", (r) => {
    requested = true;
    return r.abort();
  });
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException("Denied", "NotAllowedError");
    };
  });
  await page.goto("/");
  await page.getByText("Live mic", { exact: true }).click();
  await page.getByText("Start live call").click();
  await expect(page.getByRole("alert")).toContainText("Microphone blocked");
  expect(requested).toBe(false);
});
