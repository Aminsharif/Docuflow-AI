import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const here = path.dirname(fileURLToPath(import.meta.url));
const workflow = JSON.parse(
  fs.readFileSync(
    path.join(here, "..", "workflows", "WF-01-invoice-approved.json"),
    "utf8",
  ),
);

const verifyNode = workflow.nodes.find(
  (node) => node.name === "Verify signature and deduplicate",
);
const markNode = workflow.nodes.find((node) => node.name === "Mark processed");
const SECRET = "workflow-test-secret";
const PREVIOUS_SECRET = "workflow-test-previous-secret";

function envelope(overrides = {}) {
  return {
    event_id: "11111111-1111-1111-1111-111111111111",
    event_type: "document.approved",
    occurred_at: "2026-12-10T11:00:00+00:00",
    organization_id: "22222222-2222-2222-2222-222222222222",
    aggregate: { type: "document", id: "33333333-3333-3333-3333-333333333333", version: 5 },
    data: {
      invoice_number: "DEMO-1001",
      vendor_name: "Demo Supplies Ltd",
      currency: "USD",
      total: "105.00",
      decision: "approved",
      execution_id: "44444444-4444-4444-4444-444444444444",
      integration_id: "55555555-5555-5555-5555-555555555555",
      attempt: 3,
    },
    trace_id: "11111111-1111-1111-1111-111111111111",
    ...overrides,
  };
}

function signedRequest(body, { timestamp = Math.floor(Date.now() / 1000), secret = SECRET } = {}) {
  const raw = Buffer.from(JSON.stringify(body), "utf8");
  const signature = crypto
    .createHmac("sha256", secret)
    .update(`v1.${timestamp}.`)
    .update(raw)
    .digest("hex");
  return {
    raw,
    item: {
      json: {
        headers: {
          "x-docuflow-signature": `v1=${signature}`,
          "x-docuflow-timestamp": String(timestamp),
        },
      },
    },
  };
}

async function runVerify({ raw, item }, { staticData = {}, env = { DOCUFLOW_WEBHOOK_SECRET: SECRET } } = {}) {
  const fn = new Function(
    "require",
    "$input",
    "$env",
    "$getWorkflowStaticData",
    `return (async () => { ${verifyNode.parameters.jsCode} })();`,
  );
  const context = {
    helpers: {
      getBinaryDataBuffer: async () => raw,
    },
  };
  return fn.call(
    context,
    require,
    { first: () => item, all: () => [item] },
    env,
    () => staticData,
  );
}

async function runMark(verifyOutput, staticData) {
  const fn = new Function(
    "require",
    "$input",
    "$",
    "$getWorkflowStaticData",
    `return (async () => { ${markNode.parameters.jsCode} })();`,
  );
  const item = { json: verifyOutput };
  return fn.call(
    {},
    require,
    { first: () => item, all: () => [item] },
    () => ({ first: () => item }),
    () => staticData,
  );
}

test("accepts a valid signed event and builds a signed sandbox callback", async () => {
  const [result] = await runVerify(signedRequest(envelope()));

  assert.equal(result.json.process, true);
  assert.equal(result.json.event_id, envelope().event_id);
  const callback = JSON.parse(result.json.callback_body);
  assert.equal(callback.status, "succeeded");
  assert.equal(callback.event_id, envelope().event_id);
  assert.equal(callback.execution_id, envelope().data.execution_id);
  assert.equal(callback.integration_id, envelope().data.integration_id);
  assert.equal(callback.attempt, 3);
  assert.equal(callback.summary.total, "105.00");
  const expected = crypto
    .createHmac("sha256", SECRET)
    .update(`v1.${result.json.callback_timestamp}.`)
    .update(result.json.callback_body)
    .digest("hex");
  assert.equal(result.json.callback_signature, expected);
});

test("accepts an event signed with the previous secret during rotation", async () => {
  const [result] = await runVerify(signedRequest(envelope(), { secret: PREVIOUS_SECRET }), {
    env: {
      DOCUFLOW_WEBHOOK_SECRET: SECRET,
      DOCUFLOW_WEBHOOK_PREVIOUS_SECRET: PREVIOUS_SECRET,
    },
  });

  assert.equal(result.json.process, true);
});

test("rejects an invalid signature", async () => {
  const request = signedRequest(envelope());
  request.item.json.headers["x-docuflow-signature"] = `v1=${"0".repeat(64)}`;

  const [result] = await runVerify(request);

  assert.equal(result.json.process, false);
  assert.equal(result.json.responseCode, 401);
  assert.equal(result.json.body.reason, "signature_mismatch");
});

test("rejects a stale timestamp", async () => {
  const request = signedRequest(envelope(), {
    timestamp: Math.floor(Date.now() / 1000) - 301,
  });

  const [result] = await runVerify(request);

  assert.equal(result.json.process, false);
  assert.equal(result.json.responseCode, 401);
  assert.equal(result.json.body.reason, "timestamp_outside_tolerance");
});

test("acknowledges a signed integration probe without a sandbox callback", async () => {
  const request = signedRequest({
    event_type: "integration.test",
    integration_id: "44444444-4444-4444-4444-444444444444",
    message: "DocuFlow connection test",
  });

  const [result] = await runVerify(request);

  assert.equal(result.json.process, false);
  assert.equal(result.json.responseCode, 200);
  assert.equal(result.json.body.test, true);
  assert.equal(result.json.callback_body, undefined);
});

test("rejects an unsigned integration probe", async () => {
  const item = { json: { headers: {} } };
  const raw = Buffer.from(
    JSON.stringify({
      event_type: "integration.test",
      integration_id: "44444444-4444-4444-4444-444444444444",
    }),
    "utf8",
  );

  const [result] = await runVerify({ raw, item });

  assert.equal(result.json.process, false);
  assert.equal(result.json.responseCode, 401);
  assert.equal(result.json.body.reason, "missing_or_invalid_signature");
});

test("rejects unsupported event types", async () => {
  const request = signedRequest(envelope({ event_type: "invoice.paid" }));

  const [result] = await runVerify(request);

  assert.equal(result.json.process, false);
  assert.equal(result.json.responseCode, 400);
  assert.equal(result.json.body.reason, "unsupported_event_type");
});

test("deduplicates a processed event id", async () => {
  const staticData = {};
  const request = signedRequest(envelope());

  const [first] = await runVerify(request, { staticData });
  await runMark(first.json, staticData);
  const [second] = await runVerify(request, { staticData });

  assert.equal(first.json.process, true);
  assert.equal(second.json.process, false);
  assert.equal(second.json.responseCode, 200);
  assert.equal(second.json.body.duplicate, true);
});

test("fails safely when the signing secret is missing", async () => {
  const [result] = await runVerify(signedRequest(envelope()), { env: {} });

  assert.equal(result.json.process, false);
  assert.equal(result.json.responseCode, 500);
  assert.equal(result.json.body.reason, "server_misconfigured");
});
