import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const PAGES = {
  start: { path: "/", ready: "Tell me what you sell. I do the rest." },
  product: { path: "/products/160521", ready: "Duty rate per year" },
  origin: { path: "/origin?code=610910", ready: "What do you do in India?" },
  cost: { path: "/landed-cost?code=610910", ready: "Goods value (EUR)" },
  markets: { path: "/opportunities?sort=saving", ready: "25 of" },
  "sign-in": { path: "/sign-in", ready: "I have no account yet" },
};

for (const [name, { path, ready }] of Object.entries(PAGES)) {
  for (const colorScheme of ["light", "dark"] as const) {
    test(`${name} is accessible in ${colorScheme} mode and fits the screen`, async ({ page }, info) => {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await page.goto(path);
      await expect(page.getByText(ready).first()).toBeVisible();
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(
        violations.map(({ id, nodes }) => `${id}: ${nodes.map((node) => node.target).join(" | ")}`),
      ).toEqual([]);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(0);
      const shot = `test-results/screens/${info.project.name}-${name}-${colorScheme}.png`;
      await page.screenshot({ path: shot, fullPage: true });
    });
  }
}

test("pages that do not exist say so", async ({ page }) => {
  await page.goto("/nothing-here");
  await expect(page.getByRole("heading", { name: "This page does not exist" })).toBeVisible();
});

test("the old address of the assistant fills in the words, but does not send them", async ({ page }) => {
  await page.goto("/assistant?ask=Can%20I%20use%20Chinese%20fabric%3F");
  await expect(page.getByRole("textbox")).toHaveValue("Can I use Chinese fabric?");
  await expect(page.getByRole("log")).toBeHidden();
});
