import { expect, test } from "@playwright/test";
import { addFile, LAW, LOCAL, makePdf, makeScan, signIn } from "./helpers";

test("from a PDF to an answer with its page", async ({ page, browser }) => {
  await signIn(page);
  // From here on the browser has nothing to complain about, also not about the content security policy.
  const problems: string[] = [];
  page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
  await addFile(page, "Law.pdf", await makePdf(browser, LAW));

  await page.getByLabel("Also search the India-EU agreement").uncheck();
  await page.getByLabel("Your question").fill("For how many years does the exporter keep the records?");
  await page.keyboard.press("Enter");
  const answer = page.getByRole("article");
  await expect(answer).toContainText("at least seven years after the export.");
  await expect(page).toHaveURL(/\?chat=/);

  // The number opens the page, and the passage is marked.
  await answer.getByRole("button", { name: "Law.pdf, page 2" }).first().click();
  const viewer = page.getByRole("dialog", { name: "Law.pdf" });
  await expect(viewer.getByRole("status")).toHaveText("Page 2 of 3");
  await expect(viewer.locator(".marking")).toBeInViewport();
  await viewer.getByRole("button", { name: "Next page" }).click();
  await expect(viewer.getByRole("status")).toHaveText("Page 3 of 3");
  await expect(viewer.locator(".marking")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(viewer).toBeHidden();

  // After a reload the PDF comes from the storage, and the conversation is still there.
  await page.reload();
  await expect(answer).toContainText("at least seven years");
  const loaded: number[] = [];
  page.on("response", (response) => response.url().includes(".pdf?") && loaded.push(response.status()));
  await answer.getByRole("button", { name: "Law.pdf, page 2" }).first().click();
  await expect(viewer.getByRole("status")).toHaveText("Page 2 of 3");
  await expect(viewer.locator(".marking")).toBeInViewport();
  await expect
    .poll(() => viewer.locator("canvas").evaluate((sheet: HTMLCanvasElement) => sheet.width))
    .toBeGreaterThan(300);
  expect(loaded.length, "only parts, because the traffic is limited").toBeGreaterThan(0);
  expect(new Set(loaded)).toEqual(new Set([206]));
  await page.keyboard.press("Escape");

  // The PDF stays open, so looking again and again costs no traffic.
  const before = loaded.length;
  for (let round = 0; round < 8; round += 1) {
    await answer.getByRole("button", { name: "Law.pdf, page 2" }).first().click();
    await expect(viewer.locator(".marking")).toBeInViewport();
    await page.keyboard.press("Escape");
    await expect(viewer).toBeHidden();
  }
  expect(loaded.length).toBe(before);

  // Deleting takes the quotes along.
  await page.getByRole("button", { name: "Delete Law.pdf" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(page.getByText("You have no documents yet.")).toBeVisible();
  await page.reload();
  await expect(page.getByText("The document behind this answer was deleted.")).toBeVisible();
  expect(problems).toEqual([]);
});

test("a PDF that did not load can be opened again", async ({ page, browser }) => {
  await signIn(page);
  await addFile(page, "Again.pdf", await makePdf(browser, LAW));
  await page.reload(); // now the PDF comes from the storage
  await page.route("**/*.pdf?*", (route) => route.abort());
  await page.getByRole("button", { name: "Again.pdf" }).first().click();
  const viewer = page.getByRole("dialog", { name: "Again.pdf" });
  await expect(viewer.getByRole("alert")).toBeVisible({ timeout: 20_000 });
  await page.unroute("**/*.pdf?*");
  await viewer.getByRole("button", { name: "Try again" }).click();
  await expect(viewer.getByRole("status")).toHaveText("Page 1 of 3");
});

test("a tab that is older than the last release says how to go on", async ({ page }) => {
  await signIn(page);
  await page.route("**/assets/account-*.js", (route) => route.fulfill({ status: 404 }));
  await page.getByRole("link", { name: "Account" }).click();
  await expect(page.getByRole("heading", { name: "This page could not be shown" })).toBeVisible();
  await page.unroute("**/assets/account-*.js");
  await page.getByRole("button", { name: "Load the page again" }).click();
  await expect(page.getByRole("heading", { name: "Account" })).toBeVisible();
});

test("an ended session leads back to the form to sign in", async ({ page }) => {
  await signIn(page);
  await page.context().clearCookies();
  await page.getByLabel("Your question").fill("Which records?");
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Email")).toBeVisible();
});

test("a scanned page can be asked too", async ({ page, browser }) => {
  await signIn(page);
  const text =
    "<h2>Notice 45</h2><p>Leather shoes need a certificate from the export inspection council.</p>";
  await addFile(page, "Scan.pdf", await makeScan(browser, text));
  await expect(page.getByText("1 page read from a scan")).toBeVisible();
  await page.getByLabel("Your question").fill("Which certificate do leather shoes need?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("article")).toContainText("certificate from the export inspection council");
  await page.getByText("Pages behind this answer").click();
  await expect(page.getByText("Read from a scan, so compare numbers with the page.").first()).toBeVisible();
});

test("a file that is no PDF gets a clear answer", async ({ page }) => {
  await signIn(page);
  const add = page.getByLabel("Add PDFs");
  await add.setInputFiles({ name: "photo.png", mimeType: "image/png", buffer: Buffer.from("x") });
  await expect(page.getByRole("alert")).toHaveText("Only PDF files can be added.");
  await add.setInputFiles({ name: "broken.pdf", mimeType: "application/pdf", buffer: Buffer.from("x") });
  await expect(page.getByText("This file is not a readable PDF.")).toBeVisible();
});

test("the operator invites somebody, who sees only their own documents", async ({ page, browser }) => {
  await signIn(page);
  await addFile(page, "Secret.pdf", await makePdf(browser, LAW));
  await page.getByRole("link", { name: "Account" }).click();
  await page.getByLabel("Name").fill("Asha");
  await page.getByLabel("Email").fill("asha@example.com");
  await page.getByRole("button", { name: "Invite" }).click();
  await expect(page.getByText("Asha can sign in now, and the invitation is on its way.")).toBeVisible();
  await page.getByRole("button", { name: /Send the invitation again/ }).click();
  const invitations = async () => {
    const mails: { to: string; subject: string }[] = await (await fetch(`${LOCAL}/mail`)).json();
    return mails.filter(({ to, subject }) => to === "asha@example.com" && subject.includes("invites you"))
      .length;
  };
  await expect.poll(invitations).toBe(2);

  const other = await browser.newContext();
  const guest = await other.newPage();
  await signIn(guest, "asha@example.com");
  await expect(guest.getByText("You have no documents yet.")).toBeVisible();
  await guest.getByRole("link", { name: "Account" }).click();
  await expect(guest.getByRole("heading", { name: "Asha" })).toBeVisible();
  await expect(guest.getByRole("heading", { name: "People who can use NiryatPath" })).toBeHidden();
  await guest.getByRole("button", { name: "Sign out" }).click();
  await expect(guest.getByRole("button", { name: "Send me a code" })).toBeVisible();
  await other.close();
});

test("the tools say that they are starting", async ({ page }) => {
  test.skip(Boolean(process.env.API_URL), "They are awake.");
  await signIn(page);
  await page.getByRole("link", { name: "Duty and origin tools" }).click();
  await expect(page.getByRole("heading", { name: "The tools are starting" })).toBeVisible();
});
