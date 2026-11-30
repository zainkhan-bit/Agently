// Real-browser check of memory (Slice 5.1): the Memory tab, Remember this, deleting a chat with its
// notes, privacy between members, screen sizes, accessibility. Setup: see agents-browser-check.js.
// The backend must run with MODEL_PROVIDER=mock. Never against a real provider. Registers two
// throwaway accounts and deletes them at the end.
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/memory-browser-check.js

const path = require("path");
const { spawnSync } = require("child_process");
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

async function shot(page, name) {
  if (!process.env.SCREENSHOTS) return;
  await page.screenshot({ path: path.join(process.env.SCREENSHOTS, `memory-${name}.png`), fullPage: true });
}

async function signUp(browser, name) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  context.setDefaultTimeout(15000);
  const page = await context.newPage();
  const email = `browser-check-memory-${name}-${run}@example.com`;
  await page.goto(`${BASE}/register`, { waitUntil: "load" }); // the human check never goes network-idle
  // Fill only once the page is live and the human check has passed: earlier input can be lost.
  await page.waitForFunction(() => document.querySelector('button[type="submit"]')?.disabled === false);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  registered.push(email);
  await page.getByLabel(/I am 18 or older/).check();
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL(new RegExp(`/workspaces/${ID}$`));
  return { context, page, email, workspace: page.url() };
}

/** Make B a member of A's workspace, directly in the local database. */
function addMember(email, workspaceId) {
  const code = [
    "import sys, uuid",
    "from sqlalchemy import select",
    "from app.core.database import get_session_factory",
    "from app.models import Membership, User",
    "with get_session_factory()() as s:",
    "    user = s.scalar(select(User).where(User.email == sys.argv[1]))",
    "    s.add(Membership(user_id=user.id, workspace_id=uuid.UUID(sys.argv[2]), role='member'))",
    "    s.commit()",
  ].join("\n");
  const result = spawnSync(path.resolve("backend/.venv/Scripts/python.exe"), ["-c", code, email, workspaceId], {
    cwd: path.resolve("backend"),
    encoding: "utf8",
  });
  if (result.status !== 0) throw new Error(`could not add the member: ${result.stderr}`);
}

async function main(browser) {
  const a = await signUp(browser, "a");
  const { page, context, workspace } = a;
  const api = workspace.replace("/workspaces/", "/api/workspaces/");
  const headers = { Origin: BASE };
  const heading = (name) => page.getByRole("heading", { level: 1, name, exact: true });
  const button = (name) => page.getByRole("button", { name, exact: true });
  const status = page.locator("main [role=status]").first();
  const dialogs = [];
  page.on("dialog", async (dialog) => {
    dialogs.push(dialog.message());
    await dialog.accept();
  });

  const agent = await (await context.request.post(`${api}/agents`, {
    headers,
    data: { name: "Helper", instructions: "Be kind." },
  })).json();
  const agentUrl = `${workspace}/agents/${agent.id}`;
  const memoryApi = `${api}/agents/${agent.id}/memory`;

  // From the agent page to an empty Memory tab.
  await page.goto(agentUrl);
  await heading("Helper").waitFor();
  await page.getByRole("link", { name: "Memory" }).click();
  await heading("Your memory for Helper").waitFor();
  await page.getByText("No notes yet.").waitFor();
  check("memory starts on", await page.getByRole("heading", { name: "Memory is on" }).isVisible());
  check("the page says only you can see the notes", await page.getByText("Only you can see them").isVisible());
  await shot(page, "empty");
  await accessible(page, "empty memory");

  // Adding, as plain text.
  const evil = `<img src=x onerror="window.hit=1">prefers bullet points`;
  await page.getByLabel("Note", { exact: true }).fill(evil);
  check("the counter follows the text", await page.getByText(`${evil.length} of 300 characters`).isVisible());
  await button("Save note").click();
  await status.filter({ hasText: "The note was saved." }).waitFor();
  check("the note is listed as text", (await page.getByText(evil).count()) === 1);
  check("nothing in a note runs as HTML", !(await page.evaluate(() => "hit" in window || document.querySelector("main li img") !== null)));
  check("the counter shows 1 of 30 notes", await page.getByText(/1 of 30 notes/).isVisible());

  // A secret is refused and never repeated.
  await page.getByLabel("Note", { exact: true }).fill("my card is 4111 1111 1111 1111");
  await button("Save note").click();
  const alert = page.locator("main [role=alert]");
  await alert.waitFor();
  const refusal = await alert.innerText();
  check("a card number is refused", refusal.includes("card number"));
  check("and the refusal does not repeat it", !refusal.includes("4111"));
  check("the typed text stays to fix", (await page.getByLabel("Note", { exact: true }).inputValue()).includes("4111"));
  await shot(page, "secret");
  await accessible(page, "secret refused");
  await page.getByLabel("Note", { exact: true }).fill("");

  // Editing.
  await button("Edit note 1").click();
  await page.getByLabel("Edit note 1").fill("prefers short answers");
  await button("Save").click();
  await status.filter({ hasText: "The note was changed." }).waitFor();
  check("editing changes the note", await page.getByText("prefers short answers").isVisible());

  // Off keeps the note, stops adding.
  await button("Turn memory off").click();
  await page.getByRole("heading", { name: "Memory is off" }).waitFor();
  check("off disables adding", await page.getByLabel("Note", { exact: true }).isDisabled());
  check("off keeps the note", await page.getByText("prefers short answers").isVisible());
  check("off keeps edit and delete", await button("Edit note 1").isEnabled() && await button("Delete note 1").isEnabled());
  await shot(page, "off");
  await accessible(page, "memory off");
  await page.reload();
  await page.getByRole("heading", { name: "Memory is off" }).waitFor();
  check("off survives a reload", true);
  await button("Turn memory on").click();
  await page.getByRole("heading", { name: "Memory is on" }).waitFor();

  // Remember this, from a chat.
  await page.goto(`${agentUrl}/conversations`);
  await button("New conversation").click();
  await page.waitForURL(new RegExp(`/conversations/${ID}$`));
  const chatUrl = page.url();
  await page.getByLabel("Message").fill("I work at a bakery in Lahore");
  await page.getByLabel("Message").press("Enter");
  await page.locator("main [role=status]").filter({ hasText: "Answer complete." }).waitFor({ timeout: 30000 });
  check("Remember this is offered on my message only", (await button("Remember this").count()) === 1);
  await button("Remember this").click();
  const editor = page.getByLabel("Note to save to your memory");
  check("the editor holds the message", (await editor.inputValue()) === "I work at a bakery in Lahore");
  await accessible(page, "remember editor");
  await shot(page, "remember");
  await button("Save note").click();
  await page.getByText("Saved to your memory for this agent.").waitFor();
  const saved = await (await context.request.get(memoryApi)).json();
  check("the note was saved with its source", saved.notes.some((n) => n.text === "I work at a bakery in Lahore" && n.from_conversation));

  // Privacy between members.
  const b = await signUp(browser, "b");
  addMember(b.email, workspace.split("/").pop());
  await b.page.goto(`${agentUrl}/memory`);
  await b.page.getByRole("heading", { level: 1, name: "Your memory for Helper" }).waitFor();
  await b.page.getByText("No notes yet.").waitFor();
  const bText = await b.page.locator("main").innerText();
  check("a teammate sees none of my notes", !bText.includes("bakery") && !bText.includes("short answers"));
  const theirs = await b.context.request.patch(`${memoryApi}/notes/${saved.notes[0].id}`, { headers, data: { text: "taken" } });
  check("and cannot change one by its id", theirs.status() === 404);

  // Sizes and colours.
  for (const [size, [width, height]] of Object.entries(SIZES)) {
    await page.setViewportSize({ width, height });
    await page.goto(`${agentUrl}/memory`);
    await heading("Your memory for Helper").waitFor();
    await page.getByText("prefers short answers").waitFor();
    await accessible(page, `${size} memory`);
  }
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto(`${agentUrl}/memory`);
  await page.getByText("prefers short answers").waitFor();
  await accessible(page, "dark memory");
  await page.setViewportSize({ width: 375, height: 700 });
  await shot(page, "mobile-dark");
  await page.emulateMedia({ colorScheme: "light" });
  await page.setViewportSize({ width: 1280, height: 800 });

  // Deleting the chat offers to delete its note, unchecked; checked, the note goes too.
  await page.goto(chatUrl);
  await page.locator("summary", { hasText: "Danger zone" }).click(); // deleting sits in the closed Danger zone
  const box = page.getByLabel("Also delete the 1 note saved from this conversation");
  await box.waitFor();
  check("deleting the chat offers to delete its note, unchecked", !(await box.isChecked()));
  await box.check();
  await button("Delete permanently").click();
  await page.waitForURL(`${agentUrl}/conversations`);
  const afterChat = await (await context.request.get(memoryApi)).json();
  check("checked, the chat's note is deleted and the typed one kept", afterChat.notes.length === 1 && afterChat.notes[0].text === "prefers short answers");

  // Delete all, behind the typed word.
  await page.goto(`${agentUrl}/memory`);
  await page.getByText("prefers short answers").waitFor();
  const all = button("Delete all notes");
  check("delete all waits for the typed word", await all.isDisabled());
  await page.getByLabel(/Type delete to confirm/).fill("delete");
  await all.click();
  await page.getByText("No notes yet.").waitFor();
  check("delete all empties the memory", (await (await context.request.get(memoryApi)).json()).notes.length === 0);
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
