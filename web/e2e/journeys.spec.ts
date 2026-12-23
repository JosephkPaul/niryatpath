import { expect, type Page, test } from "@playwright/test";

async function shoot(page: Page, name: string) {
  await page.screenshot({ path: `test-results/screens/journey-${name}.png`, fullPage: true });
}

/** A new account for each test, so that tests can run at the same time and in any order. */
async function signUp(page: Page) {
  await page.goto("/sign-in");
  await page.getByRole("button", { name: "I have no account yet" }).click();
  await page.getByLabel("Your name").fill("Asha Rao");
  await page.getByLabel("Company name").fill("Rao Knitwear");
  await page.getByLabel("Email").fill(`asha-${crypto.randomUUID()}@example.com`);
  await page.getByLabel("Password").fill(crypto.randomUUID());
  await page.getByRole("button", { name: "Create an account" }).click();
  await expect(page.getByRole("heading", { name: "Rao Knitwear" })).toBeVisible();
}

async function enterShirt(page: Page, work: string[]) {
  await page.goto("/origin?code=610910");
  await page.getByLabel("Ex-works price").fill("5");
  await page.getByLabel("FOB price").fill("5.50");
  await page.getByRole("button", { name: "Add a material" }).click();
  await page.getByLabel("Material", { exact: true }).fill("Chinese cotton yarn");
  await page.getByLabel("HS code").fill("5205 24");
  await page.getByLabel("Value").fill("2");
  for (const step of work) await page.getByRole("checkbox", { name: step }).check();
  await page.getByRole("button", { name: "Check origin" }).click();
}

test("find a product and see what the buyer saves", async ({ page }) => {
  await page.goto("/opportunities");
  await page.getByRole("combobox", { name: "Product name or HS code" }).fill("cotton tshirt");
  await page.getByRole("option", { name: /Cotton T-shirts/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Cotton T-shirts" })).toBeVisible();
  await expect(page.getByText("9.6 %").first()).toBeVisible();
  await page.getByLabel("Value of the goods in euro").fill("50,000");
  await expect(page.getByText("Your buyer pays €4,800 less duty")).toBeVisible();
  await page.getByRole("checkbox", { name: "My buyer uses GSP today" }).uncheck();
  await expect(page.getByText("Your buyer pays €6,000 less duty")).toBeVisible();
});

test("the origin check explains what is missing", async ({ page }) => {
  await enterShirt(page, ["Cutting and sewing the article"]);
  await expect(page.getByText("Does not qualify yet")).toBeVisible();
  await expect(page.getByRole("heading", { name: "What you can change" })).toBeVisible();
  await page.getByRole("checkbox", { name: "Knitting or crocheting" }).check();
  await page.getByRole("button", { name: "Check origin" }).click();
  await expect(page.locator(".verdict.qualifies")).toContainText("Qualifies");
  await shoot(page, "origin");
});

test("compare the landed cost for a buyer in France", async ({ page }) => {
  await page.goto("/landed-cost?code=610910");
  await page.getByLabel("Destination").selectOption({ label: "France" });
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: /Your buyer saves €1,02/ })).toBeVisible();
  await expect(page.getByText("You could raise your price")).toBeVisible();
  await shoot(page, "landed-cost");
});

test("from a checked product to a Statement on Origin and an export plan", async ({ page }) => {
  await signUp(page);
  await enterShirt(page, ["Knitting or crocheting", "Cutting and sewing the article"]);
  await page.getByLabel("Your name for the product").fill("Round-neck T-shirt");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Round-neck T-shirt")).toBeVisible();
  await page.getByRole("link", { name: "Create a Statement on Origin" }).click();
  await page.getByLabel("Invoice number").fill("RK-2027-001");
  await page.getByLabel("Place of signature").fill("Tiruppur");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByText("Draft: the agreement is not in force")).toBeVisible();
  await expect(page.getByText("RK-2027-001").first()).toBeVisible();
  await shoot(page, "statement");

  await page.goto("/my/plans?code=610910");
  await page.getByRole("button", { name: "Create a plan" }).click();
  await page.getByRole("link", { name: "Cotton T-shirts" }).click({ timeout: 30_000 });
  await expect(page.getByRole("heading", { name: "Export plan: Cotton T-shirts → Germany" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Steps" })).toBeVisible();
  await shoot(page, "plan");
});

test("a visitor gets an answer from a few words, corrects a fact and keeps the conversation", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("textbox").fill("cotton t-shirts to Hamburg, 50000 euro");
  await page.getByRole("textbox").press("Enter");
  await expect(page.getByText("€4,800 less duty")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("link", { name: "Save my work" })).toBeVisible();
  await expect(page).toHaveURL(/\?chat=/);
  await shoot(page, "first-answer");

  await page.getByRole("button", { name: "Change: Germany" }).click();
  await expect(page.getByRole("textbox")).toHaveValue("My buyer is in ");
  await page.getByRole("textbox").pressSequentially("France");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("button", { name: "Change: France" })).toBeVisible({ timeout: 30_000 });

  await expect(page.getByRole("article")).toHaveCount(2); // finished ones, a running answer is no article yet
  await page.reload();
  await expect(page.getByRole("article")).toHaveCount(2);
  await expect(page.getByRole("button", { name: "Change: France" })).toBeVisible();
});

test("somebody who sells IT services gets an answer with sources and next questions", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "I want to sell IT services" }).click();
  await expect(page.getByText(/^Yes, the agreement also covers IT services/)).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.getByRole("heading", { name: "IT services under the agreement" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Change: IT services" })).toBeVisible();
  await page.getByRole("button", { name: "Can I send my staff to a client in the EU?" }).click();
  await expect(page.locator("article.answer")).toHaveCount(2, { timeout: 30_000 });
  await expect(page.locator("article.answer").last()).toContainText("12 months");
});

test("one tap answers the question of the assistant", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("textbox").fill("Do my cotton t-shirts count as Indian?");
  await page.getByRole("textbox").press("Enter");
  const choice = page.locator(".question .choices button").first();
  await expect(choice).toBeVisible({ timeout: 30_000 });
  const label = await choice.innerText();
  await choice.click();
  await expect(page.locator(".own-words").last()).toContainText(label);
  await expect(page.locator(".answer[aria-busy]")).toHaveCount(0, { timeout: 30_000 });
  await expect(page.locator("article.answer")).toHaveCount(2);
});

test("a question in Hindi switches the app to Hindi, with sources and a rating", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("textbox").fill("सूती टी-शर्ट पर EU में कितना शुल्क बचेगा?");
  await page.getByRole("textbox").press("Enter");
  await expect(page.getByRole("link", { name: "और टूल" })).toBeVisible();
  await expect(page.getByText(/कम शुल्क$/)).toBeVisible({ timeout: 30_000 });
  await page.getByText(/^स्रोत \(/).click();
  await expect(page.locator(".sources li").first()).toBeVisible();
  await page.getByRole("button", { name: "हाँ", exact: true }).click();
  await expect(page.getByRole("button", { name: "हाँ", exact: true })).toHaveAttribute("aria-pressed", "true");
  await shoot(page, "hindi-answer");
});

test("the assistant prepares a statement but saves it only after approval", async ({ page }) => {
  await signUp(page);
  await enterShirt(page, ["Knitting or crocheting", "Cutting and sewing the article"]);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("link", { name: "Create a Statement on Origin" })).toBeVisible();
  await page.goto("/");
  const question = "Prepare a statement on origin for invoice RK-77 dated 2027-06-15, signed in Tiruppur";
  await page.getByRole("textbox").fill(question);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("heading", { name: "Please check this statement" })).toBeVisible();
  await shoot(page, "approval");
  await page.getByRole("button", { name: "Approve and save" }).click();
  await expect(page.getByText(/I saved Statement on Origin/)).toBeVisible();
  await page.goto("/my/documents");
  await expect(page.locator(".list li")).toHaveCount(1);
});

test("delete the account with all its data", async ({ page }) => {
  await signUp(page);
  await page.getByRole("link", { name: "Profile" }).click();
  await page.getByRole("button", { name: "Delete my account" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete my account" }).click();
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
});
