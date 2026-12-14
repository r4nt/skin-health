import { expect, test } from "@playwright/test";

test("full family workflow: profile, body map, getUserMedia onion-skin capture, ECC flicker, VLM diff, episodes & PDFs", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "skin-health", exact: true })).toBeVisible();

  // 1. Create and edit a family member profile
  await page.getByRole("button", { name: "+ Family Member" }).click();
  await page.getByPlaceholder("e.g. Alex").fill("E2E Member");
  await page.getByPlaceholder("1988").fill("1991");
  await page.getByRole("button", { name: "Save Profile" }).click();
  await expect(page.getByRole("tab", { name: /E2E Member/ })).toBeVisible();

  await page.getByRole("button", { name: "Edit Profile" }).click();
  await page.getByPlaceholder("e.g. Alex").fill("E2E Family");
  await page.getByRole("button", { name: "Update Profile" }).click();
  await expect(page.getByRole("tab", { name: /E2E Family/ })).toBeVisible();

  // 2. Place a spot pin on the SVG body map
  const bodySvg = page.getByRole("img", { name: /front body diagram/i });
  const box = await bodySvg.boundingBox();
  expect(box).not.toBeNull();
  await page.mouse.click(box!.x + box!.width * 0.45, box!.y + box!.height * 0.35);
  await page.getByPlaceholder("e.g. Left shoulder mole").fill("Left forearm e2e");
  await page.getByRole("button", { name: "Save Spot Pin" }).click();
  await expect(page.getByRole("heading", { name: "Left forearm e2e" })).toBeVisible();

  // 3. First close-up via real Chromium fake getUserMedia stream -> canvas -> OpenCV QA -> upload
  await page.getByRole("button", { name: "2. Capture Close-up" }).click();
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
  const shutter = page.getByRole("button", { name: "Capture Frame" });
  await expect(shutter).toBeEnabled({ timeout: 10_000 });
  await shutter.click();

  // Wait for OpenCV QA gate to complete, then save (whether passed or Save Anyway)
  const saveBtn = page.getByRole("button", { name: /Save to Private Archive|Save Anyway/ });
  await expect(saveBtn).toBeEnabled({ timeout: 10_000 });
  await saveBtn.click();
  await expect(page.getByText(/1 capture/)).toBeVisible();

  // 4. Second close-up verifies live onion-skin overlay renders over getUserMedia viewfinder
  await page.getByRole("button", { name: "2. Capture Close-up" }).click();
  await expect(page.getByAltText(/onion-skin guide/i)).toBeVisible();
  const shutter2 = page.getByRole("button", { name: "Capture Frame" });
  await expect(shutter2).toBeEnabled({ timeout: 10_000 });
  await shutter2.click();
  const saveBtn2 = page.getByRole("button", { name: /Save to Private Archive|Save Anyway/ });
  await expect(saveBtn2).toBeEnabled({ timeout: 10_000 });
  await saveBtn2.click();
  await expect(page.getByText(/2 captures/)).toBeVisible();

  // 5. Verify A/B Flicker Comparison & flip
  await expect(page.getByRole("button", { name: /Flip A ↔ B/ })).toBeVisible();
  await page.getByRole("button", { name: /Flip A ↔ B/ }).click();
  await expect(page.getByText(/^B ·/)).toBeVisible();

  // 6. Trigger opt-in longitudinal change check (local_stub in E2E server)
  await page.getByRole("button", { name: "Run Longitudinal Change Check" }).click();
  await expect(page.getByText(/local-deterministic-diff-v1/)).toBeVisible({ timeout: 10_000 });

  // 7. Verify Clinician Spot PDF & Annual Visit PDF downloads return real PDFs with no-store
  const spotPdfHref = await page.getByRole("link", { name: "Clinician PDF" }).getAttribute("href");
  const annualPdfHref = await page
    .getByRole("link", { name: "Annual Visit PDF" })
    .getAttribute("href");
  expect(spotPdfHref).toBeTruthy();
  expect(annualPdfHref).toBeTruthy();

  for (const href of [spotPdfHref!, annualPdfHref!]) {
    const res = await request.get(href);
    expect(res.status()).toBe(200);
    expect(res.headers()["content-type"]).toContain("application/pdf");
    expect(res.headers()["cloudflare-cdn-cache-control"]).toBe("no-store");
    const body = await res.body();
    expect(body.subarray(0, 5).toString("ascii")).toBe("%PDF-");
  }

  // 8. Episodic rash log + in-app episode camera photo
  await page.getByRole("button", { name: "Rash & Episode Log" }).click();
  await page.getByPlaceholder(/Inner elbows/i).fill("Right wrist");
  await page.getByPlaceholder(/Raised red itchy patches/i).fill("Mild itchy redness");
  await page.getByRole("button", { name: "Log Episode" }).click();
  await expect(page.getByRole("heading", { name: "Right wrist" })).toBeVisible();

  await page.getByRole("button", { name: "+ Camera Photo" }).click();
  await expect(page.locator('input[type="file"]')).toHaveCount(0);
  const epShutter = page.getByRole("button", { name: "Capture Frame" });
  await expect(epShutter).toBeEnabled({ timeout: 10_000 });
  await epShutter.click();
  const epSave = page.getByRole("button", { name: /Save to Private Archive|Save Anyway/ });
  await expect(epSave).toBeEnabled({ timeout: 10_000 });
  await epSave.click();
  await expect(page.locator(".episode-photo-fig img")).toHaveCount(1);
});
