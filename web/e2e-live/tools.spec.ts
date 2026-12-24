import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

/** Worker, Python and Java together. Needs both programs and one PostgreSQL: see "All three parts" in docs/live.md. */
test.skip(!process.env.API_URL || !process.env.DATABASE_URL, "The Python and Java programs are not running.");

test("the tools of Python and Java work after one sign-in", async ({ page }) => {
  test.setTimeout(240_000);
  await signIn(page);
  await page.getByRole("link", { name: "Duty and origin tools" }).click();
  await expect(page.getByRole("heading", { name: "The tools are starting" })).toBeHidden({
    timeout: 180_000,
  });

  // Duties come from Python and the database.
  await page.goto("/products/610910");
  await expect(page.getByRole("heading", { level: 1, name: "Cotton T-shirts" })).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByText("9.6 %").first()).toBeVisible();

  // Origin comes from Java.
  await page.goto("/origin?code=610910");
  await page.getByLabel("Ex-works price").fill("5");
  await page.getByLabel("FOB price").fill("5.50");
  await page.getByRole("button", { name: "Add a material" }).click();
  await page.getByLabel("Material", { exact: true }).fill("Chinese cotton yarn");
  await page.getByLabel("HS code").fill("5205 24");
  await page.getByLabel("Value").fill("2");
  await page.getByRole("checkbox", { name: "Cutting and sewing the article" }).check();
  await page.getByRole("button", { name: "Check origin" }).click();
  await expect(page.getByText("Does not qualify yet")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("checkbox", { name: "Knitting or crocheting" }).check();
  await page.getByRole("button", { name: "Check origin" }).click();
  await expect(page.locator(".verdict.qualifies")).toContainText("Qualifies", { timeout: 30_000 });

  // The product belongs to the person who signed in at the Worker.
  await page.getByLabel("Your name for the product").fill("Round-neck T-shirt");
  // Who is invited has no company yet, so the form asks for it once.
  await page.getByLabel("Company name").fill("Rao Knitwear");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Round-neck T-shirt").first()).toBeVisible({ timeout: 30_000 });

  // An export plan is work in the background, inside the Python program.
  await page.goto("/my/plans?code=610910");
  await page.getByRole("button", { name: "Create a plan" }).click();
  await page.getByRole("link", { name: "Cotton T-shirts" }).first().click({ timeout: 90_000 });
  await expect(page.getByRole("heading", { name: "Export plan: Cotton T-shirts → Germany" })).toBeVisible();
});

test("the assistant answers with a source", async ({ page }) => {
  test.setTimeout(240_000);
  await signIn(page);
  await page.goto("/assistant");
  const question = page.getByRole("textbox").last();
  await expect(question).toBeVisible({ timeout: 180_000 });
  await question.fill("What duty does my buyer in Germany pay for cotton T-shirts?");
  await question.press("Enter");
  // The folded steps of the work name the duty too, so only visible text of the finished answer counts.
  const answer = page.locator("article.answer").last();
  await expect(answer.locator(".sources")).toBeVisible({ timeout: 90_000 });
  await expect(
    answer
      .getByText(/9\.6 ?%/)
      .filter({ visible: true })
      .first(),
  ).toBeVisible();
});
