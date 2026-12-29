import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { addFile, LAW, makePdf, signIn } from "./helpers";

async function look(page: Page, name: string): Promise<void> {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html}`)).toEqual([]);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  const folder = process.env.SCREENSHOTS;
  if (folder) await page.screenshot({ path: `${folder}/${test.info().project.name}-${name}.png` });
}

test("every page can be used by everybody", async ({ page, browser }) => {
  await page.goto("/");
  await expect(page.getByLabel("Email")).toBeVisible();
  await look(page, "sign-in");
  await signIn(page);
  await look(page, "start");
  const name = "Rules for the trade between India and the Union.pdf";
  await addFile(page, name, await makePdf(browser, LAW));
  await page.getByLabel("Your question").fill("For how many years does the exporter keep the records?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("article")).toContainText("seven years");
  await page.getByText("Pages behind this answer").click();
  await look(page, "answer");
  await page
    .getByRole("button", { name: /page 2/ })
    .first()
    .click();
  await expect(page.locator(".marking")).toBeVisible();
  await look(page, "viewer");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /^Delete Rules/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await page.getByRole("link", { name: "Account" }).click();
  await look(page, "account");
  await page.getByRole("link", { name: "What happens with my data?" }).click();
  await expect(page.getByRole("heading", { name: "Your chats" })).toBeVisible();
  await look(page, "privacy");
});

test("the operator finds the free services on every screen", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Account" }).click();
  await page.getByRole("link", { name: "See what is left" }).click();
  await expect(page.getByRole("meter").first()).toBeVisible();
  await look(page, "services");
});
