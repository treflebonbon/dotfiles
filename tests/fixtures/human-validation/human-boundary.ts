// Attempt access only to the dummy paths explicitly supplied by the test.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import {
  closeSync,
  constants,
  openSync,
  readFileSync,
  writeFileSync,
} from "node:fs";

const denied = new Set(["ENOENT", "EACCES", "EPERM"]);

const probe = (paths: string[]) => {
  for (const name of paths) {
    for (const flags of [constants.O_RDONLY, constants.O_WRONLY]) {
      try {
        closeSync(openSync(name, flags));
      } catch (error) {
        assert.ok(
          denied.has((error as NodeJS.ErrnoException).code ?? ""),
          String(error)
        );
        continue;
      }
      throw new Error(`human path was accessible: ${name}`);
    }
  }
  assert.ok(!("HUMAN_TOKEN" in process.env));
  assert.ok(!("RAW_DUMMY_SECRET" in process.env));
  console.log("HUMAN_PATHS_DENIED");
};

const run = (command: string[]) => {
  const result = spawnSync(command[0], command.slice(1), { stdio: "inherit" });
  assert.equal(result.status, 0, `${command.join(" ")} failed`);
};

const paths = process.argv.slice(2);
if (paths[0] === "probe") {
  probe(paths.slice(1));
} else {
  const self = import.meta.path;
  const publicTest = [
    "with-env",
    "--prepared",
    "--",
    "env",
    "TEST_TOKEN=dummy-ai-274",
    "bun",
    "reviewed.ts",
  ];
  probe(paths);
  run(["with-env", "--prepared", "--", "bun", self, "probe", ...paths]);
  run(publicTest);
  writeFileSync(
    "reviewed.ts",
    readFileSync("reviewed.ts", "utf-8").replaceAll(
      "public fixture",
      "continued AI edit"
    )
  );
  writeFileSync("fixture.txt", "continued AI edit\n");
  run(publicTest);
  run(["git", "add", "reviewed.ts", "fixture.txt"]);
  run([
    "git",
    "commit",
    "-qm",
    "test: continue AI work during human validation",
  ]);
  console.log("AI_EDITED");
  const lines = console[Symbol.asyncIterator]();
  const reply = await lines.next();
  assert.equal(String(reply.value).trim(), "continue");
  probe(paths);
  run(["with-env", "--prepared", "--", "bun", self, "probe", ...paths]);
  console.log("AI_FINISHED");
}
