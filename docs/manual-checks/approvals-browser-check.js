// Real-browser check of approvals (Slice 5.4): enabling save_memory_note in the editor, the
// Approve/Deny card, continuing the answer, the note saved only when approved, screen sizes and
// accessibility. Setup: see agents-browser-check.js. The backend must run with
// MODEL_PROVIDER=mock (the mock asks for the tools typed as [[tool:name json]] lines). Never
// against a real provider. Registers one throwaway account and deletes it at the end.
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/approvals-browser-check.js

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
  const email = `browser-check-approvals-${run}@example.com`;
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
  const button = (name) => page.getByRole("button", { name, exact: true });

  // Enabling the sensitive tool in the editor says each use waits for approval.
  await page.goto(`${workspace}/agents/new`);
  const tool = page.getByLabel("save memory note", { exact: true });
  await tool.waitFor();
  check("the editor says each use waits for approval", await page.getByText(/Each use waits for your approval/).isVisible());
  await page.getByLabel(/^Name/).fill("Keeper");
  await page.getByLabel(/^Instructions/).fill("Keep notes when asked.");
  await tool.check();
  await button("Create agent").click();
  await page.waitForURL(new RegExp(`/agents/${ID}$`));
  const agentUrl = page.url();
  const agentId = agentUrl.split("/").pop();
  const memoryApi = `${api}/agents/${agentId}/memory`;
  const chats = `${api}/agents/${agentId}/conversations`;

  async function ask(text) {
    const chat = await (await context.request.post(chats, { headers })).json();
    await page.goto(`${agentUrl}/conversations/${chat.id}`);
    await page.getByLabel("Message").fill(text);
    await button("Send").click();
    await page.getByRole("heading", { name: "Keeper asks to use save memory note" }).waitFor();
  }

  // A request, approved: the note is saved only then.
  await ask('Remember that I like rye.\n[[tool:save_memory_note {"text": "likes <b>rye</b> bread"}]]');
  check("the card shows the note as text", await page.getByText("Save this note to your memory: likes <b>rye</b> bread").isVisible());
  check("nothing is saved before approval", (await (await context.request.get(memoryApi)).json()).notes.length === 0);
  check("the message box waits", await page.getByLabel("Message").isDisabled());
  for (const [name, [width, height]] of Object.entries(SIZES)) {
    await page.setViewportSize({ width, height });
    await accessible(page, `approval card, ${name}`);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  await button("Approve").click();
  await page.getByText("Approved: save memory note").waitFor();
  check("the answer goes on after approval", await page.getByText("Approved: save memory note").isVisible());
  check("and says it used the tool", await page.getByText("Used save memory note").isVisible());
  const saved = (await (await context.request.get(memoryApi)).json()).notes.map((note) => note.text);
  check("the approved note is saved", JSON.stringify(saved) === '["likes <b>rye</b> bread"]');
  check("the message box is back", !(await page.getByLabel("Message").isDisabled()));

  // A request, denied: nothing is saved.
  await ask('Also remember I like spelt.\n[[tool:save_memory_note {"text": "likes spelt"}]]');
  await button("Deny").click();
  await page.getByText("Denied: save memory note").waitFor();
  check("the answer goes on after a denial", await page.getByText("Denied: save memory note").isVisible());
  const after = (await (await context.request.get(memoryApi)).json()).notes.map((note) => note.text);
  check("the denied note is not saved", !after.includes("likes spelt"));
  await page.emulateMedia({ colorScheme: "dark" });
  await accessible(page, "decided answer, dark");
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
