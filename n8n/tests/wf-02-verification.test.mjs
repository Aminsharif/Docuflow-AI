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
    path.join(here, "..", "workflows", "WF-02-processing-failed.json"),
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
    event_id: "22222222-2222-2222-2222-222222222222",
    event_type: "document.processing_failed",
    occurred_at: "2026-12-11T11:00:00+00:00",
    organization_id: "33333333-3333-3333-3333-333333333333",
    aggregate: {
      type: "document",
      id: "44444444-4444-4444-4444-444444444444",
      version: 2,
    },
    data: {
      document_id: "44444444-4444-4444-4444-444444444444",
      document_version: 2,
      error_code: "provider_not_configured",
      execution_id: "55555555-5555-5555-5555-555555555555",
      integration_id: "66666666-6666-6666-6666-666666666666",
      attempt: 2,
    },
    trace_id: "22222222-2222-2222-2222-222222222222",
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

test("accepts a valid processing_failed event and builds a signed callback", async () => {
  const [result] = await runVerify(signedRequest(envelope()));

  assert.equal(result.json.process, true);
  const callback = JSON.parse(result.json.callback_body);
  assert.equal(callback.status, "succeeded");
  assert.equal(callback.execution_id, envelope().data.execution_id);
  assert.equal(callback.integration_id, envelope().data.integration_id);
  assert.equal(callback.attempt, 2);
  assert.equal(callback.sandbox, true);
  assert.equal(callback.simulated_action, "sandbox_processing_failure_notification");
  assert.equal(callback.summary.error_code, "provider_not_configured");
  assert.equal(callback.summary.document_id, envelope().data.document_id);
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

test("rejects approval events on the processing-failure workflow", async () => {
  const request = signedRequest(envelope({ event_type: "document.approved" }));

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
  assert.equal(second.json.body.duplicate, true);
});
