import type { Browser, BrowserContext, Page } from "@playwright/test";
import { expect } from "@playwright/test";

export const LOCAL = "http://127.0.0.1:8799";

type Cookies = Awaited<ReturnType<BrowserContext["cookies"]>>;
/** One address gets five codes in a quarter of an hour. So a person signs in once, and later tests take the same session. */
const sessions = new Map<string, Cookies>();

export async function signIn(page: Page, email = "owner@example.com"): Promise<void> {
  const known = sessions.get(email);
  if (known) {
    await page.context().addCookies(known);
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Your documents" })).toBeVisible();
    return;
  }
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send me a code" }).click();
  await expect(page.getByLabel("Code from the email")).toBeVisible();
  const mail = async () => {
    const mails: { to: string; subject: string }[] = await (await fetch(`${LOCAL}/mail`)).json();
    return mails.findLast(({ to }) => to === email)?.subject.slice(0, 6) ?? "";
  };
  await expect.poll(mail).toMatch(/^\d{6}$/);
  await page.getByLabel("Code from the email").fill(await mail());
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Your documents" })).toBeVisible();
  sessions.set(email, await page.context().cookies());
}

const FILLER = "The competent authorities exchange information about the application of these provisions. ";
const page = (title: string, text: string) =>
  `<section><h2>${title}</h2><p>${text}</p>${`<p>${FILLER.repeat(4)}</p>`.repeat(3)}</section>`;

export const LAW = [
  page("Article 1<br>Scope", "These rules apply to goods that are traded between India and the Union."),
  page(
    "Article 2<br>Records",
    "The exporter shall keep the statement on origin and all records for at least seven years after the export.",
  ),
  page("Article 3<br>Penalties", "A false statement on origin leads to a fine of up to EUR 9,500."),
].join("");

const STYLE = `<style>
  body { font: 12pt/1.5 Georgia, serif; margin: 0 }
  h2 { font-size: 15pt; text-align: center }
  section { break-after: page }
</style>`;

/** A PDF with real text. */
export async function makePdf(browser: Browser, html: string): Promise<Buffer> {
  const sheet = await browser.newPage();
  await sheet.setContent(STYLE + html);
  const pdf = await sheet.pdf({
    format: "A4",
    margin: { top: "2cm", bottom: "2cm", left: "2cm", right: "2cm" },
  });
  await sheet.close();
  return pdf;
}

/** A PDF with a picture of the text, like one from a scanner. */
export async function makeScan(browser: Browser, html: string): Promise<Buffer> {
  const sheet = await browser.newPage({ viewport: { width: 794, height: 1123 }, deviceScaleFactor: 2 });
  await sheet.setContent(`${STYLE}<div style="padding: 60px">${html}</div>`);
  const picture = (await sheet.screenshot()).toString("base64");
  await sheet.close();
  return makePdf(browser, `<img style="width: 100%" src="data:image/png;base64,${picture}">`);
}

export async function addFile(page: Page, name: string, buffer: Buffer): Promise<void> {
  await page.getByLabel("Add PDFs").setInputFiles({ name, mimeType: "application/pdf", buffer });
  await expect(page.getByRole("checkbox", { name: `Search in ${name}` })).toBeEnabled({ timeout: 60_000 });
}
