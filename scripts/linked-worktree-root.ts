// publish-topic.py 用: 固定版 plugin の Repository で linked task worktree を検証し、root を出力する。
// 失敗時は非0で終了する。lib/bun の場所は PUBLISH_TOPIC_LIB で受け取る。
import path from "node:path";

const lib = process.env.PUBLISH_TOPIC_LIB ?? "";
const { Repository } = await import(path.join(lib, "git-context.ts"));
try {
  console.log(Repository.discover(process.argv[2], { linkedOnly: true }).root);
} catch (error) {
  console.error((error as Error).message);
  process.exitCode = 1;
}
