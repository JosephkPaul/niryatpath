import { expect, type Page, test } from "@playwright/test";

/**
 * The tools for the staff: Django back office, Streamlit console and Grafana. They run only in the container stack
 * (`scripts/stack.ps1 -With office,observe`), so this file is skipped unless OFFICE_PASSWORD is set.
 */
const office = process.env.OFFICE_URL ?? "http://localhost:8090";
const consoleUrl = process.env.CONSOLE_URL ?? "http://localhost:8501";
const grafana = process.env.GRAFANA_URL ?? "http://localhost:3000";
const { OFFICE_USER = "e2e", OFFICE_PASSWORD, GRAFANA_PASSWORD } = process.env;
const pictures = process.env.PICTURES;

async function picture(page: Page, name: string) {
  if (pictures) await page.screenshot({ path: `${pictures}/${name}.png`, fullPage: true });
}

async function logIn(page: Page) {
  await page.getByLabel("Username").fill(OFFICE_USER);
  await page.getByLabel("Password").fill(OFFICE_PASSWORD ?? "");
  await page.getByRole("button", { name: "Log in" }).click();
}

test.describe("staff", () => {
  test.skip(!OFFICE_PASSWORD, "needs the container stack with the staff tools");

  test("a member of staff publishes a news item and exporters see it", async ({ page }) => {
    await page.goto(office);
    await logIn(page);
    await expect(page.getByRole("heading", { name: "To do" })).toBeVisible();
    await picture(page, "office-start");

    await page.goto(`${office}/desk/newsitem/`);
    await picture(page, "office-news");
    const first = page.locator("#result_list tbody th a").first();
    const title = ((await first.textContent()) ?? "").trim();
    await first.click();
    await page.getByLabel("Status").selectOption("published");
    await picture(page, "office-news-item");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(page.getByText(/was changed successfully/)).toBeVisible();

    await page.goto("/tools");
    await expect(page.getByRole("link", { name: title.slice(0, 40) })).toBeVisible();
    await picture(page, "tools-with-news");
  });

  for (const path of ["answer", "note", "task", "exporter"]) {
    test(`back office list: ${path}`, async ({ page }) => {
      await page.goto(office);
      await logIn(page);
      const response = await page.goto(`${office}/desk/${path}/`);
      expect(response?.status()).toBe(200);
      await picture(page, `office-${path}`);
      const first = page.locator("#result_list tbody th a").first();
      if (await first.count()) {
        await first.click();
        await expect(page.locator("#content h1, #content h2").first()).toBeVisible();
        await picture(page, `office-${path}-detail`);
      }
    });
  }

  test("the cost report opens", async ({ page }) => {
    await page.goto(`${office}/cost/`);
    await logIn(page);
    await expect(page.getByRole("heading", { name: "Cost of the last 30 days" })).toBeVisible();
    await picture(page, "office-cost");
  });

  // Streamlit sends a page piece by piece, so each test waits for the last piece.
  for (const [path, last] of [
    ["", "[data-testid=stVegaLiteChart] canvas, [data-testid=stVegaLiteChart] svg"],
    ["search", "text=/An empty rank means/"],
    ["evaluation", "text=/failed question/"],
  ] as const) {
    test(`console page: ${path || "markets"}`, async ({ page }) => {
      await page.goto(`${consoleUrl}/${path}`);
      const end = page.locator(last).first();
      await expect(end.or(page.getByTestId("stException"))).toBeVisible({ timeout: 40_000 });
      await expect(page.getByTestId("stException")).toHaveCount(0);
      await page.waitForTimeout(1000); // a chart draws after it appears
      await picture(page, `console-${path || "markets"}`);
    });
  }

  test("the Grafana dashboard shows numbers", async ({ page }) => {
    test.skip(!GRAFANA_PASSWORD, "needs the monitoring services");
    await page.goto(`${grafana}/login`);
    await page.getByLabel("Email or username").fill("admin");
    await page.getByLabel("Password", { exact: true }).fill(GRAFANA_PASSWORD ?? "");
    await page.getByRole("button", { name: "Log in" }).click();
    await page.waitForURL((url) => !url.pathname.startsWith("/login"));
    await page.goto(`${grafana}/d/niryat-service`);
    await expect(page.getByText("Requests per second")).toBeVisible({ timeout: 20_000 });
    await page.waitForTimeout(3000);
    await expect(page.getByTestId("data-testid Panel status error")).toHaveCount(0);
    await picture(page, "grafana");
  });
});
