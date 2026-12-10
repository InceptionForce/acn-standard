// The TypeScript validator against the shared conformance corpus: the same
// files the Python reference and every other implementation are tested with.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import {fileURLToPath} from "node:url";
import {ContractError, DOCUMENT_TYPES, checkEnvelope, validateEnvelope} from "../dist/index.js";

const corpus = path.resolve(path.dirname(fileURLToPath(import.meta.url)),
  "../../py/src/open_acn/conformance");
const read = file => JSON.parse(fs.readFileSync(file, "utf8"));
const files = directory => fs.readdirSync(path.join(corpus, directory))
  .filter(name => name.endsWith(".json")).sort().map(name => path.join(corpus, directory, name));

test("every valid fixture is accepted", () => {
  const valid = files("valid");
  assert.ok(valid.length >= 26);
  for (const file of valid) {
    assert.doesNotThrow(() => validateEnvelope(read(file)), path.basename(file));
  }
});

test("every invalid fixture is rejected", () => {
  const invalid = files("invalid");
  assert.ok(invalid.length >= 6);
  for (const file of invalid) {
    assert.throws(() => validateEnvelope(read(file)), ContractError, path.basename(file));
  }
});

test("every envelope in the 36 sequence scenarios is individually valid", () => {
  const scenarios = files("sequences");
  assert.ok(scenarios.length >= 36);
  for (const file of scenarios) {
    for (const [index, step] of read(file).steps.entries()) {
      assert.doesNotThrow(() => validateEnvelope(step.envelope), `${path.basename(file)} step ${index}`);
    }
  }
});

test("all 22 document types are covered", () => {
  assert.equal(DOCUMENT_TYPES.length, 22);
  const seen = new Set(files("valid").map(file => read(file).documentType));
  for (const type of DOCUMENT_TYPES) assert.ok(seen.has(type), `no valid fixture for ${type}`);
});

test("checkEnvelope reports the reason instead of throwing", () => {
  const envelope = read(path.join(corpus, "valid", "quotation.json"));
  assert.deepEqual(checkEnvelope(envelope), {valid: true});
  envelope.document.total = "1.00";
  assert.deepEqual(checkEnvelope(envelope), {valid: false, error: "quotation total is incorrect"});
});

test("totals use exact decimal arithmetic, not floating point", () => {
  const envelope = read(path.join(corpus, "valid", "quotation.json"));
  // 0.1 + 0.2 is 0.30000000000000004 in floating point.
  envelope.document.lines = [
    {rfqLineId: "line-1", quantity: "1", unit: "each", unitPrice: "0.1", lineTotal: "0.10"},
    {rfqLineId: "line-2", quantity: "1", unit: "each", unitPrice: "0.2", lineTotal: "0.20"},
  ];
  envelope.document.total = "0.30";
  assert.doesNotThrow(() => validateEnvelope(envelope));
});

test("timestamps must be RFC 3339 and are compared exactly", () => {
  const envelope = read(path.join(corpus, "valid", "request-for-quote.json"));
  for (const bad of ["2026-01-01", "2026-01-01T10:00:00", "2026-02-30T10:00:00Z",
    "2026-01-01T24:00:00Z", "2026-W01-1T10:00:00Z", "2026-01-01T10Z"]) {
    assert.throws(() => validateEnvelope({...envelope, createdAt: bad}), ContractError, bad);
  }
  // Offsets are honoured and microseconds count: 11:00+01:00 is 10:00 UTC,
  // which is before a createdAt of 10:00:00.000001Z.
  const base = {...envelope, createdAt: "2026-01-01T10:00:00.000001Z", expiresAt: "2026-01-02T10:00:00Z"};
  const deadline = value => ({...base, document: {...envelope.document, responseDeadline: value}});
  assert.throws(() => validateEnvelope(deadline("2026-01-01T11:00:00+01:00")), /responseDeadline must follow/);
  assert.doesNotThrow(() => validateEnvelope(deadline("2026-01-01T11:00:00.000002+01:00")));
});
