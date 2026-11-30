// Real-browser check of Cloudflare Turnstile on signup and on login after repeated failures.
//
// Needs the frontend (npm run dev) and backend running, and network access to
// challenges.cloudflare.com: the real widget loads with Cloudflare's always-passing test site key,
// and the backend (ENVIRONMENT=development, no TURNSTILE_SECRET_KEY) uses the matching test
// secret. Run from the repository root with the Playwright skill's runner:
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/turnstile-browser-check.js
//
// Login failures from this machine count for 15 minutes (LOGIN_WINDOW_MINUTES), and after 3
// (LOGIN_CAPTCHA_AFTER_FAILURES) every login from here needs the check: run this one last.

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

// Cloudflare puts its iframe in a closed shadow root, out of reach of locators: look for the frame.
async function waitForWidget(page) {
  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    if (page.frames().some((frame) => frame.url().includes("challenges.cloudflare.com"))) return;
    await page.waitForTimeout(200);
  }
  throw new Error("Cloudflare's widget did not load");
}

async function main(browser) {
  const context = await browser.newContext({ viewport: { width: 375, height: 800 } });
  context.setDefaultTimeout(30000);
  const page = await context.newPage();
  const consoleErrors = [];
  page.on("console", (message) => {
    const text = message.text();
    // Refused passwords and checks are logged by the browser as failed resources: expected here.
    const expected = text.includes("challenges.cloudflare.com") || text.startsWith("Failed to load resource");
    if (message.type() === "error" && !expected) {
      consoleErrors.push(text);
    }
  });

  await page.goto(`${BASE}/register`, { waitUntil: "load" }); // the human check never goes network-idle
  // Fill only once the page is live and the human check has passed: earlier input can be lost.
  await page.waitForFunction(() => document.querySelector('button[type="submit"]')?.disabled === false);
  const button = page.getByRole("button", { name: "Create account" });
  check("signup shows the human check", (await page.getByTestId("turnstile").count()) === 1);
  await waitForWidget(page);
  check("Cloudflare's widget loads", true);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.waitForFunction(
    () => !document.querySelector('button[type="submit"]').disabled,
  );
  check("signup opens once the check passes", await button.isEnabled());
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  check("no sideways scrolling at 375px", !overflow);

  registered.push(email);
  await page.getByLabel(/I am 18 or older/).check();
  await button.click();
  await page.waitForURL(/\/workspaces\/[0-9a-f-]{36}$/);
  check("signup with the check opens the dashboard", true);

  await context.request.post(`${BASE}/api/auth/logout`, { headers: { Origin: BASE } });
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  check("login shows no check at first", (await page.getByTestId("turnstile").count()) === 0);

  // Earlier failures from this machine (other checks) count too, so the check may come sooner.
  const refused = page.getByText("Email or password is incorrect.");
  const asked = page.getByText("Please confirm you are a person");
  let wrong = 0;
  while (wrong <= 3) {
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill("a wrong password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await refused.or(asked).first().waitFor();
    if (await asked.isVisible()) break;
    wrong += 1;
  }
  check(`login asks for the check after repeated failures (${wrong} here)`, wrong <= 3); // exact counts: test_captcha.py
  await waitForWidget(page);
  check("login now shows Cloudflare's widget", true);

  await page.getByLabel("Password").fill(password);
  await page.waitForFunction(() => !document.querySelector('button[type="submit"]').disabled);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/\/workspaces\/[0-9a-f-]{36}$/);
  check("the right password with the check signs in", true);

  await page.emulateMedia({ colorScheme: "dark" });
  await context.request.post(`${BASE}/api/auth/logout`, { headers: { Origin: BASE } });
  await page.goto(`${BASE}/register`, { waitUntil: "load" }); // the human check never goes network-idle
  // Fill only once the page is live and the human check has passed: earlier input can be lost.
  await page.waitForFunction(() => document.querySelector('button[type="submit"]')?.disabled === false);
  await waitForWidget(page);
  check("the widget loads in dark mode", true);

  const direct = await context.request.post(`${BASE}/api/auth/register`, {
    headers: { Origin: BASE },
    data: { email: `nobody-${email}`, password, accept_terms: true },
  });
  const body = await direct.json();
  check("signup without a token is refused", direct.status() === 400 && body.error.code === "captcha_required");
  check("no console errors from the app", consoleErrors.length === 0);
  if (consoleErrors.length) console.log(consoleErrors.join("\n"));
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
