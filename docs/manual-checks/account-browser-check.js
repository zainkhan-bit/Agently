// Real-browser check of account deletion and the security headers (Slice 6.5): the headers on a
// page and on /api, a wrong password deletes nothing and keeps the session, the right one deletes
// the account and signs out, screen sizes and accessibility.
// Setup: see agents-browser-check.js. The backend must run with MODEL_PROVIDER=mock. Never
// against a real provider. Registers one throwaway account, which the page itself deletes (the
// cleanup at the end deletes it only if the run stopped before).
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/account-browser-check.js

const path = require("path");
const { chromium } = require("playwright");
const requireMock = require(path.resolve("docs/manual-checks/require-mock.js"));
const deleteAccounts = require(path.resolve("docs/manual-checks/delete-accounts.js"));

const BASE = process.env.BASE_URL || "http://localhost:3000";
const AXE = path.resolve("frontend/node_modules/axe-core/axe.min.js");
const run = Date.now();
const password = `check ${Math.random()} ${Math.random()}`;
const SIZES = { narrow: [320, 640], mobile: [375, 700], tablet: [768, 1024], laptop: [1280, 800] };
const ID = "[0-9a-f-]{36}";

const registered = [];
let failures = 0;
function check(name, ok) {
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}`);
  if (!ok) failures += 1;
}

async function accessible(page, name) {
  await page.addScriptTag({ path: AXE });
  const violations = await page.evaluate(async () =>
    (await window.axe.run()).violations.map(
      ({ id, nodes }) => `${id}: ${nodes.map((node) => node.target).join(", ")}`,
    ),
  );
  violations.forEach((text) => console.log(`      ${text}`));
  check(`${name}: no accessibility violations`, violations.length === 0);
  const overflows = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
  );
  check(`${name}: no horizontal scroll`, !overflows);
}

async function main(browser) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  context.setDefaultTimeout(15000);
  const page = await context.newPage();
  const email = `browser-check-account-${run}@example.com`;
  await page.goto(`${BASE}/register`, { waitUntil: "load" }); // the human check never goes network-idle
  // Fill only once the page is live and the human check has passed: earlier input can be lost.
  await page.waitForFunction(() => document.querySelector('button[type="submit"]')?.disabled === false);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  registered.push(email);
  await page.getByLabel(/I am 18 or older/).check();
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL(new RegExp(`/workspaces/${ID}$`));

  // Security headers, on a page and on a proxied API response.
  const pageResponse = await page.goto(`${BASE}/account`);
  const apiResponse = await context.request.get(`${BASE}/api/auth/me`);
  for (const [name, response] of [["page", pageResponse], ["api", apiResponse]]) {
    const headers = response.headers();
    check(`${name}: nosniff`, headers["x-content-type-options"] === "nosniff");
    check(`${name}: no framing`, headers["x-frame-options"] === "DENY");
    check(`${name}: referrer policy`, headers["referrer-policy"] === "strict-origin-when-cross-origin");
    check(`${name}: permissions policy`, (headers["permissions-policy"] || "").includes("camera=()"));
  }

  const button = page.getByRole("button", { name: "Delete my account for good" });
  await button.waitFor();
  check("the button waits for both fields", await button.isDisabled());
  for (const [name, [width, height]] of Object.entries(SIZES)) {
    await page.setViewportSize({ width, height });
    await accessible(page, `account, ${name}`);
  }
  await page.setViewportSize({ width: 1280, height: 800 });

  // A wrong password deletes nothing and keeps the session.
  await page.getByLabel("Your password").fill("not the password at all");
  await page.getByLabel('Type "delete my account" to confirm').fill("delete my account");
  await button.click();
  // Not getByRole("alert"): Next's route announcer has that role too.
  await page.getByText("The password is incorrect.").waitFor();
  check("a wrong password is refused", true);
  check("and the session stays", (await context.request.get(`${BASE}/api/auth/me`)).status() === 200);

  // The right password deletes the account and signs out.
  await page.getByLabel("Your password").fill(password);
  await button.click();
  await page.waitForURL(`${BASE}/login`);
  check("deleting goes to the sign-in page", true);
  check("the session is gone", (await context.request.get(`${BASE}/api/auth/me`)).status() === 401);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByText("Email or password is incorrect.").waitFor();
  check("the account cannot sign in again", page.url().endsWith("/login"));
  registered.splice(registered.indexOf(email), 1); // deleted by the page itself
  await page.emulateMedia({ colorScheme: "dark" });
  await accessible(page, "sign-in after deletion, dark");
}

(async () => {
  await requireMock();
  const browser = await chromium.launch();
  try {
    await main(browser);
  } catch (error) {
    check(`journey completed (${error.message.split("\n").slice(0, 3).join(" ")})`, false);
  } finally {
    await browser.close();
    check("the run's accounts are deleted", deleteAccounts(registered));
  }
  console.log(failures ? `${failures} check(s) FAILED` : "All checks passed");
  process.exitCode = failures ? 1 : 0;
})();
