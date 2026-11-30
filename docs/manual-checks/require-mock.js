// Every browser check and the screenshot script start with this: they send messages, and must
// never reach a real AI provider. The backend names its provider in /api/health outside
// production (backend/app/modules/health.py); anything but "mock" stops the run before it does
// anything else. Asked through the frontend, so it is the backend the browser will really use.
//
// Start the backend for checks with the mock set for that process only, never by editing
// backend/.env:
//
//   $env:MODEL_PROVIDER = "mock"; .venv\Scripts\uvicorn app.main:app --port 8000 --no-proxy-headers

const BASE = process.env.BASE_URL || "http://localhost:3000";

module.exports = async function requireMock() {
  let provider = "unreachable";
  try {
    const response = await fetch(`${BASE}/api/health`);
    provider = (await response.json()).provider ?? "not reported";
  } catch {
    // stays "unreachable"
  }
  if (provider !== "mock") {
    console.log(`REFUSED  the backend's model provider is "${provider}", not "mock". Nothing was run.`);
    console.log("         Start the backend with MODEL_PROVIDER=mock for that process (see require-mock.js).");
    process.exit(2);
  }
};
