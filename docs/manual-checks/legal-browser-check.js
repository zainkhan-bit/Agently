// Real-browser check of the Privacy Policy and Terms pages, the footer, and the signup checkbox.
//
// Needs the frontend (npm run dev) and backend running, and network access to Cloudflare's widget
// (signup). Run from the repository root with the Playwright skill's runner:
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/legal-browser-check.js

const path = require("path");
const { chromium } = require("playwright");
const requireMock = require(path.resolve("docs/manual-checks/require-mock.js"));
const deleteAccounts = require(path.resolve("docs/manual-checks/delete-accounts.js"));

const BASE = process.env.BASE_URL || "http://localhost:3000";
const email = `browser-check-${Date.now()}@example.com`;
const password = `check ${Math.random()} ${Math.random()}`;
const registered = [];
let failures = 0;
function check(name, ok) {
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}`);
  if (!ok) failures += 1;
}

const noSideways = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

async function main(browser) {
  const context = await browser.newContext();
  context.setDefaultTimeout(30000);
  const page = await context.newPage();
  const footer = page.getByRole("navigation", { name: "Legal" });

  for (const [url, title, phrases] of [
    ["/privacy", "Privacy Policy", ["18 or older", "Google (Gemini API)", "free tier of Google's Gemini API", "Cloudflare (Turnstile)", "Neon"]],
    ["/terms", "Terms of Use", ["18 or older", "United Kingdom or Switzerland", "AI answers can be wrong"]],
  ]) {
    await page.goto(`${BASE}${url}`, { waitUntil: "networkidle" });
    check(`${url} has its heading`, await page.getByRole("heading", { level: 1, name: title }).isVisible());
    const text = await page.locator("main").innerText();
    check(`${url} says what it must`, phrases.every((phrase) => text.includes(phrase)));
    check(`${url} is titled`, (await page.title()).startsWith(title));
    for (const [width, scheme] of [[375, "light"], [1280, "dark"]]) {
      await page.setViewportSize({ width, height: 800 });
      await page.emulateMedia({ colorScheme: scheme });
      check(`${url} fits ${width}px (${scheme})`, await noSideways(page));
    }
    await page.emulateMedia({ colorScheme: "light" });
  }

  await page.goto(BASE, { waitUntil: "networkidle" });
  await footer.getByRole("link", { name: "Terms of Use" }).click();
  await page.waitForURL(`${BASE}/terms`);
  await footer.getByRole("link", { name: "Privacy Policy" }).click();
  await page.waitForURL(`${BASE}/privacy`);
  check("the footer links both documents from the home page", true);

  await page.goto(`${BASE}/register`, { waitUntil: "load" }); // the human check never goes network-idle
  // Fill only once the page is live and the human check has passed: earlier input can be lost.
  await page.waitForFunction(() => document.querySelector('button[type="submit"]')?.disabled === false);
  check("the signup page has the footer too", await footer.isVisible());
  const box = page.getByLabel(/I am 18 or older/);
  check("signup has the checkbox, unticked", (await box.count()) === 1 && !(await box.isChecked()));
  const [opened] = await Promise.all([
    context.waitForEvent("page"),
    page.getByRole("link", { name: "Terms of Use" }).first().click(),
  ]);
  await opened.waitForLoadState();
  check("the terms open in a new tab, keeping the form", opened.url() === `${BASE}/terms`);
  await opened.close();

  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  const button = page.getByRole("button", { name: "Create account" });
  await page.waitForFunction(() => !document.querySelector('button[type="submit"]').disabled);
  await button.click();
  await page.getByText("Confirm that you are 18 or older").waitFor();
  check("signup without the box is refused, with a message", (await box.getAttribute("aria-invalid")) === "true");
  check("and stays on the signup page", page.url() === `${BASE}/register`);

  await box.check();
  registered.push(email);
  await button.click();
  await page.waitForURL(/\/workspaces\/[0-9a-f-]{36}$/);
  check("signup with the box ticked opens the dashboard", true);
  check("signed-in pages have the footer", await footer.isVisible());

  const direct = await context.request.post(`${BASE}/api/auth/register`, {
    headers: { Origin: BASE },
    data: { email: `nobody-${email}`, password, captcha_token: "XXXX.DUMMY.TOKEN.XXXX" },
  });
  check("the API refuses a signup without acceptance", direct.status() === 422);
}

(async () => {
  await requireMock();
  const browser = await chromium.launch();
  try {
    await main(browser);
  } catch (error) {
    check(`journey completed (${error.message.split("\n")[0]})`, false);
  } finally {
    await browser.close();
    check("the run's accounts are deleted", deleteAccounts(registered));
  }
  console.log(failures ? `${failures} check(s) FAILED` : "All checks passed");
  process.exitCode = failures ? 1 : 0;
})();
