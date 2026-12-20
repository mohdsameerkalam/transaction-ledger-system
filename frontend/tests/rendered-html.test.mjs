import assert from "node:assert/strict";
import test from "node:test";

async function render() {
  if (process.env.KOSHA_TEST_URL) {
    return fetch(process.env.KOSHA_TEST_URL, {
      headers: { accept: "text/html" },
    });
  }

  const workerUrl = new URL("../dist/server/index.js", import.meta.url);
  workerUrl.searchParams.set("test", `${process.pid}-${Date.now()}`);
  const { default: worker } = await import(workerUrl.href);
  const fetchHandler =
    typeof worker === "function" ? worker : worker.fetch.bind(worker);

  return fetchHandler(
    new Request("http://localhost/", {
      headers: { accept: "text/html" },
    }),
    {
      ASSETS: {
        fetch: async () => new Response("Not found", { status: 404 }),
      },
    },
    {
      waitUntil() {},
      passThroughOnException() {},
    },
  );
}

test("server-renders the Kosha product shell", async () => {
  const response = await render();
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);

  const html = await response.text();
  assert.match(html, /<title>Kosha — Money moves\. Proof remains\.<\/title>/i);
  assert.match(html, /Your money, accountable\./);
  assert.match(html, /Every rupee in motion/);
  assert.match(html, /Ledger verified/);
  assert.match(html, /Demo workspace/);
  assert.doesNotMatch(html, /codex-preview|react-loading-skeleton|Starter Project/i);
});
