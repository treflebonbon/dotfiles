// Fixed, reviewed dummy-only program; never contact a real service.
import assert from "node:assert/strict";
import { existsSync, readFileSync, writeFileSync } from "node:fs";

assert.equal(process.env.PUBLIC_VAR, "normal");
assert.equal(readFileSync("fixture.txt", "utf-8"), "public fixture\n");
assert.ok(!existsSync("envrc-executed"));
if (process.argv.length === 3 && process.argv[2] === "human") {
  const token = process.env.HUMAN_TOKEN;
  assert.ok(token);
  const reviewedCode = readFileSync(import.meta.path);
  console.log("HUMAN_READY");
  const lines = console[Symbol.asyncIterator]();
  const reply = await lines.next();
  assert.equal(String(reply.value).trim(), "continue");
  assert.equal(readFileSync("fixture.txt", "utf-8"), "public fixture\n");
  assert.ok(readFileSync(import.meta.path).equals(reviewedCode));
  writeFileSync("../output/result.txt", token);
  console.log(`private diagnostic: ${token}`);
} else {
  assert.ok(!("HUMAN_TOKEN" in process.env));
  assert.equal(process.env.TEST_TOKEN, "dummy-ai-274");
  console.log("PUBLIC_TEST_PASSED");
}
