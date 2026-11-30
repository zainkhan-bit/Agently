// Real-browser check of tools (Slice 5.3): the Tools section of the agent editor, the tools on the
// agent page, "Used calculator" under an answer, screen sizes, accessibility. Setup: see
// agents-browser-check.js. The backend must run with MODEL_PROVIDER=mock (the mock asks for the
// tools typed as [[tool:name json]] lines). Never against a real provider. Registers one throwaway
// account and deletes it at the end.
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/tools-browser-check.js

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
  const email = `browser-check-tools-${run}@example.com`;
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
  const heading = (name) => page.getByRole("heading", { level: 1, name, exact: true });
  const button = (name) => page.getByRole("button", { name, exact: true });

  // A new agent with the calculator ticked.
  await page.goto(`${workspace}/agents/new`);
  await heading("New agent").waitFor();
  const calculator = page.getByLabel("calculator", { exact: true });
  await calculator.waitFor();
  check("the editor lists the calculator", await calculator.isVisible());
  check("and the current time", await page.getByLabel("current time", { exact: true }).isVisible());
  check("both start unticked", !(await calculator.isChecked()));
  for (const [name, [width, height]] of Object.entries(SIZES)) {
    await page.setViewportSize({ width, height });
    await accessible(page, `new agent with tools, ${name}`);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByLabel(/^Name/).fill("Counter");
  await page.getByLabel(/^Instructions/).fill("Help with sums.");
  await calculator.check();
  await button("Create agent").click();
  await page.waitForURL(new RegExp(`/agents/${ID}$`));
  const agentUrl = page.url();
  const agentId = agentUrl.split("/").pop();
  await heading("Counter").waitFor();
  check("the agent page lists its tool", await page.getByText("calculator", { exact: true }).isVisible());
  const saved = await (await context.request.get(`${api}/agents/${agentId}`)).json();
  check("the tool is saved on the agent", JSON.stringify(saved.tools) === '["calculator"]');

  // The calculator in chat, through the mock.
  const chats = `${api}/agents/${agentId}/conversations`;
  const chat = await (await context.request.post(chats, { headers: { Origin: BASE } })).json();
  await page.goto(`${agentUrl}/conversations/${chat.id}`);
  await page.getByLabel("Message").fill('What is 17 times 23?\n[[tool:calculator {"expression": "17*23"}]]');
  await button("Send").click();
  await page.getByText("Used calculator").waitFor();
  check("the answer says it used the calculator", await page.getByText("Used calculator").isVisible());
  check(
    "and the calculator's result reached the model",
    (await page.locator("main").innerText()).includes("391"),
  );
  await page.reload();
  await page.getByText("Used calculator").waitFor();
  check("the history keeps the line", await page.getByText("Used calculator").isVisible());
  await page.setViewportSize({ width: 375, height: 700 });
  await accessible(page, "chat with tool activity, mobile");
  await page.setViewportSize({ width: 1280, height: 800 });

  // Swapping the tools in the edit page.
  await page.goto(`${agentUrl}/edit`);
  await page.getByLabel("calculator", { exact: true }).waitFor();
  check("the edit page shows the saved choice", await page.getByLabel("calculator", { exact: true }).isChecked());
  await page.getByLabel("calculator", { exact: true }).uncheck();
  await page.getByLabel("current time", { exact: true }).check();
  await button("Save changes").click();
  await page.waitForURL(agentUrl);
  await heading("Counter").waitFor();
  check("the agent page shows the new choice", await page.getByText("current time", { exact: true }).isVisible());
  const edited = await (await context.request.get(`${api}/agents/${agentId}`)).json();
  check("the new choice is saved as a new version", JSON.stringify(edited.tools) === '["current_time"]' && edited.version === 2);
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto(`${agentUrl}/edit`);
  await page.getByLabel("current time", { exact: true }).waitFor();
  await accessible(page, "edit with tools, dark");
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
