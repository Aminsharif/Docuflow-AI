import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const workflowsDir = path.join(here, "..", "workflows");
const expected = [
  "WF-01-invoice-approved.json",
  "WF-02-processing-failed.json",
  "WF-03-daily-summary.json",
  "WF-04-demo-cleanup.json",
];

function load(name) {
  return JSON.parse(fs.readFileSync(path.join(workflowsDir, name), "utf8"));
}

test("all recovery workflows are present and importable", () => {
  const names = fs.readdirSync(workflowsDir).filter((name) => name.endsWith(".json"));
  assert.deepEqual(names.sort(), expected.sort());
});

for (const name of expected) {
  test(`${name} has valid node references and no embedded credentials`, () => {
    const workflow = load(name);
    assert.ok(workflow.name, "missing workflow name");
    assert.ok(Array.isArray(workflow.nodes) && workflow.nodes.length > 0);
    assert.equal(workflow.active, false);

    const nodeNames = new Set(workflow.nodes.map((node) => node.name));
    const nodeIds = new Set(workflow.nodes.map((node) => node.id));
    assert.equal(nodeIds.size, workflow.nodes.length, "duplicate node id");

    for (const [source, outputs] of Object.entries(workflow.connections)) {
      assert.ok(nodeNames.has(source), `unknown connection source ${source}`);
      for (const branch of outputs.main ?? []) {
        for (const target of branch) {
          assert.ok(nodeNames.has(target.node), `unknown connection target ${target.node}`);
        }
      }
    }

    const serialized = JSON.stringify(workflow).toLowerCase();
    assert.ok(!serialized.includes("password"), "workflow must not contain passwords");
    assert.ok(!serialized.includes("bearer "), "workflow must not contain bearer tokens");
  });
}

test("WF-03 and WF-04 use schedule triggers", () => {
  for (const name of ["WF-03-daily-summary.json", "WF-04-demo-cleanup.json"]) {
    const workflow = load(name);
    assert.ok(
      workflow.nodes.some((node) => node.type === "n8n-nodes-base.scheduleTrigger"),
      `${name} needs a schedule trigger`,
    );
  }
});

test("WF-04 calls the token-authenticated maintenance endpoint", () => {
  const workflow = load("WF-04-demo-cleanup.json");
  const request = workflow.nodes.find((node) => node.type === "n8n-nodes-base.httpRequest");
  assert.ok(request);
  assert.match(request.parameters.url, /DOCUFLOW_MAINTENANCE_URL/);
  const headers = request.parameters.headerParameters.parameters;
  assert.ok(headers.some((header) => header.name === "X-Maintenance-Token"));
});
