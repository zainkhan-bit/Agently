// Screenshots of every page, for design review (docs/design/DESIGN.md). Not a pass/fail check.
//
// Needs the frontend (npm run dev) and backend (mock provider) running. From the repository root:
//
//   node "<playwright-skill dir>/run.js" docs/manual-checks/design-screenshots.js
//
// SHOTS_DIR chooses the folder (default docs/design/after). One throwaway account is made with an
// agent, a conversation, a memory note and a document, and deleted at the end.

const crypto = require("crypto");
const path = require("path");
const { chromium } = require("playwright");
const requireMock = require(path.resolve("docs/manual-checks/require-mock.js"));
const deleteAccounts = require(path.resolve("docs/manual-checks/delete-accounts.js"));

const BASE = process.env.BASE_URL || "http://localhost:3000";
const OUT = path.resolve(process.env.SHOTS_DIR || "docs/design/after");
const email = `browser-check-design-${Date.now()}@example.com`;
const password = `check ${Math.random()} ${Math.random()}`;
const SIZES = [
  [1440, 900],
  [390, 844],
];
const SCHEMES = ["light", "dark"];

async function api(request, method, url, data, headers = {}) {
  const response = await request.fetch(`${BASE}${url}`, {
    method,
    headers: { Origin: BASE, ...headers },
    ...(data === undefined ? {} : typeof data === "string" ? { data } : { data }),
  });
  if (!response.ok()) throw new Error(`${method} ${url}: ${response.status()} ${await response.text()}`);
  return response.status() === 204 ? null : response.json();
}

async function seed(request) {
  await api(request, "POST", "/api/auth/register", {
    email,
    password,
    captcha_token: "XXXX.DUMMY.TOKEN.XXXX",
    accept_terms: true,
  });
  const [workspace] = await api(request, "GET", "/api/workspaces");
  const ws = `/api/workspaces/${workspace.id}`;
  const agent = await api(request, "POST", `${ws}/agents`, {
    name: "Garden helper",
    purpose: "Answers questions about our plant shop",
    instructions: "Answer questions about the shop's plants, opening hours and care tips. Be brief.",
  });
  await api(request, "POST", `${ws}/agents`, {
    name: "Weekly report writer",
    instructions: "Turn notes into a short weekly report.",
  });
  const agentUrl = `${ws}/agents/${agent.id}`;
  const conversation = await api(request, "POST", `${agentUrl}/conversations`, {});
  const chat = `${agentUrl}/conversations/${conversation.id}`;
  // Sending needs the notice the person saw: who receives what they type.
  const { disclosure } = await api(request, "GET", `${ws}/agent-builder`);
  for (const content of ["When do you open on Saturdays?", "Which plants are easy to care for?"]) {
    await api(request, "POST", `${chat}/messages?disclosure=${encodeURIComponent(disclosure)}`, {
      request_id: crypto.randomUUID(),
      content,
    });
  }
  await api(request, "PUT", `${agentUrl}/memory/settings`, { enabled: true });
  await api(request, "POST", `${agentUrl}/memory/notes`, { text: "Prefers short answers with a list." });
  await api(
    request,
    "POST",
    `${agentUrl}/sources`,
    "Petal & Pine opens at nine on weekdays and ten on Saturdays.\nSucculents need little water.\n",
    { "Content-Type": "text/plain", "X-File-Name": "opening-hours.txt" },
  );
  const app = `/workspaces/${workspace.id}`;
  const agentPage = `${app}/agents/${agent.id}`;
  return [
    ["dashboard", app],
    ["agents", `${app}/agents`],
    ["agent", agentPage],
    ["agent-edit-tools", `${agentPage}/edit`],
    ["conversations", `${agentPage}/conversations`],
    ["chat", `${agentPage}/conversations/${conversation.id}`],
    ["knowledge", `${agentPage}/knowledge`],
    ["memory", `${agentPage}/memory`],
    ["versions", `${agentPage}/versions`],
    ["new-agent", `${app}/agents/new`],
    ["usage", `${app}/usage`],
    ["activity", `${app}/activity`],
    ["settings", `${app}/settings`],
    ["account", "/account"],
  ];
}

async function shoot(context, name, url, signedOut = false) {
  const page = await context.newPage();
  for (const [width, height] of SIZES) {
    for (const scheme of SCHEMES) {
      await page.setViewportSize({ width, height });
      await page.emulateMedia({ colorScheme: scheme });
      // Signup's human check keeps a request open forever: never network-idle.
      await page.goto(`${BASE}${url}`, { waitUntil: url === "/register" ? "load" : "networkidle" });
      await page.waitForTimeout(signedOut ? 1500 : 400);
      // As tall as the page, so that what is sized to the window (the fixed sidebar, the pinned
      // chat composer) is drawn as a person would see it, not cut at the first screen.
      const tall = await page.evaluate(() => document.documentElement.scrollHeight);
      await page.setViewportSize({ width, height: Math.max(height, tall) });
      await page.waitForTimeout(150);
      await page.screenshot({ path: path.join(OUT, `${name}-${width}-${scheme}.png`), fullPage: true });
    }
  }
  await page.close();
  console.log(`shot ${name}`);
}

(async () => {
  await requireMock();
  const browser = await chromium.launch();
  let failed = false;
  try {
    const visitor = await browser.newContext();
    for (const [name, url] of [["home", "/"], ["signin", "/login"], ["signup", "/register"]]) {
      await shoot(visitor, name, url, true);
    }
    await visitor.close();
    const context = await browser.newContext();
    context.setDefaultTimeout(30000);
    const pages = await seed(context.request);
    for (const [name, url] of pages) await shoot(context, name, url);
  } catch (error) {
    failed = true;
    console.log(`FAILED: ${error.message.split("\n")[0]}`);
  } finally {
    await browser.close();
    deleteAccounts([email]);
  }
  console.log(failed ? "Screenshots incomplete" : `Screenshots in ${OUT}`);
  process.exitCode = failed ? 1 : 0;
})();
