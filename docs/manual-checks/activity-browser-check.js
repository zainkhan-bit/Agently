// Real-browser check of the Activity page (Slice 6.2): the owner's own runs with status, tools
// and cost, no message text, the owner's workspace counts, older pages, screen sizes and
// accessibility.
// Setup: see agents-browser-check.js. The backend must run with MODEL_PROVIDER=mock. Never
// against a real provider. Registers one throwaway account and deletes it at the end.
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/activity-browser-check.js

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
  const email = `browser-check-activity-${run}@example.com`;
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

  await page.getByRole("link", { name: "Activity" }).click();
  await page.waitForURL(`${workspace}/activity`);
  await page.getByText("You have not run an agent in this workspace yet.").waitFor();
  check("no runs yet says so", true);

  const agent = await (
    await context.request.post(`${api}/agents`, {
      headers,
      data: { name: "Runner <i>x</i>", instructions: "Run.", tools: ["calculator"] },
    })
  ).json();
  const chats = `${api}/agents/${agent.id}/conversations`;
  // Sending needs the notice the person saw (who receives what they type), as the chat page sends.
  const { disclosure } = await (await context.request.get(`${api}/agent-builder`)).json();
  const chat = await (await context.request.post(chats, { headers })).json();
  const secret = `Private words ${run}`;
  const messages = [
    `${secret}\n[[tool:calculator {"expression": "6*7"}]]`,
    ...Array.from({ length: 26 }, (_, n) => `Message ${n}`),
  ];
  for (const content of messages) {
    const sent = await context.request.post(`${chats}/${chat.id}/messages?disclosure=${encodeURIComponent(disclosure)}`, {
      headers,
      data: { request_id: crypto.randomUUID(), content },
    });
    if (sent.status() !== 201) check(`a message is answered (${sent.status()})`, false);
  }

  await page.reload();
  const list = page.getByRole("list").filter({ has: page.getByText("Runner <i>x</i>") }).first();
  await list.waitFor();
  check("25 runs on the first page", (await list.getByRole("listitem").count()) === 25);
  check("the agent's name is text", await list.getByText("Runner <i>x</i>").first().isVisible());
  check("no message text anywhere", !(await page.content()).includes(secret));
  check("owners see the workspace counts", await page.getByRole("heading", { name: /The workspace in/ }).isVisible());
  for (const [name, [width, height]] of Object.entries(SIZES)) {
    await page.setViewportSize({ width, height });
    await accessible(page, `activity, ${name}`);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole("button", { name: "Show older runs" }).click();
  await page.getByText("2 older runs shown.").waitFor();
  check("older runs are added", (await list.getByRole("listitem").count()) === 27);
  check("the oldest run used the calculator", await list.getByText("calculator").isVisible());
  check("the button goes after the last page", (await page.getByRole("button", { name: "Show older runs" }).count()) === 0);
  await page.emulateMedia({ colorScheme: "dark" });
  await accessible(page, "activity, dark");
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
