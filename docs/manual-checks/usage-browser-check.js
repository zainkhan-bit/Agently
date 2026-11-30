// Real-browser check of the Usage page (Slice 6.1): a chat answer and a tool round show up as
// model calls by agent and by member, another month is empty, screen sizes and accessibility.
// Setup: see agents-browser-check.js. The backend must run with MODEL_PROVIDER=mock. Never
// against a real provider. Registers one throwaway account and deletes it at the end (its usage
// rows stay, without the account, as ADR-0005 requires).
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/usage-browser-check.js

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
  const email = `browser-check-usage-${run}@example.com`;
  await page.goto(`${BASE}/register`, { waitUntil: "load" }); // the human check never goes network-idle
  // Fill only once the page is live and the human check has passed: earlier input can be lost.
  await page.waitForFunction(() => document.querySelector('button[type="submit"]')?.disabled === false);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  registered.push(email);
  await page.getByLabel(/I am 18 or older/).check();
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL(new RegExp(`/workspaces/${ID}$`));
  const workspace = page.url();
  const api = workspace.replace("/workspaces/", "/api/workspaces/");
  const headers = { Origin: BASE };

  // Before any call: the page says so.
  await page.getByRole("link", { name: "Usage" }).click();
  await page.waitForURL(`${workspace}/usage`);
  await page.getByText("No model calls in this month.").waitFor();
  check("an empty month says so", true);

  // An agent with a tool, one plain answer and one answer with a tool round: three calls.
  const agent = await (
    await context.request.post(`${api}/agents`, {
      headers,
      data: { name: "Counter <b>bot</b>", instructions: "Count.", tools: ["calculator"] },
    })
  ).json();
  const chats = `${api}/agents/${agent.id}/conversations`;
  // Sending needs the notice the person saw (who receives what they type), as the chat page sends.
  const { disclosure } = await (await context.request.get(`${api}/agent-builder`)).json();
  const chat = await (await context.request.post(chats, { headers })).json();
  for (const content of ["Hello", 'Add\n[[tool:calculator {"expression": "2+3"}]]']) {
    const sent = await context.request.post(`${chats}/${chat.id}/messages?disclosure=${encodeURIComponent(disclosure)}`, {
      headers,
      data: { request_id: crypto.randomUUID(), content },
    });
    check(`a message is answered (${sent.status()})`, sent.status() === 201);
  }

  await page.reload();
  const agents = page.getByRole("table", { name: "By agent" });
  await agents.waitFor();
  check("the owner sees everyone's use", await page.getByText(/Everyone's use of this workspace/).isVisible());
  check("the agent's name is shown as text", await agents.getByRole("rowheader", { name: "Counter <b>bot</b>" }).isVisible());
  const calls = await page.locator("dt", { hasText: "Model calls" }).locator("xpath=..").locator("dd").innerText();
  check(`three model calls (${calls})`, calls.trim() === "3");
  const members = page.getByRole("table", { name: "By member" });
  check("by member names the owner", await members.getByRole("rowheader", { name: email }).isVisible());
  check("the mock costs nothing", await page.getByText("$0.00").first().isVisible());
  for (const [name, [width, height]] of Object.entries(SIZES)) {
    await page.setViewportSize({ width, height });
    await accessible(page, `usage, ${name}`);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.emulateMedia({ colorScheme: "dark" });
  await accessible(page, "usage, dark");

  // Another month has nothing.
  await page.getByLabel("Month (UTC)").fill("2025-01");
  await page.getByRole("heading", { name: "January 2025" }).waitFor();
  check("another month is empty", await page.getByText("No model calls in this month.").isVisible());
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
