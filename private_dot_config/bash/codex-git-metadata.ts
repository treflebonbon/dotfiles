import path from "node:path";

const { Repository, InvalidContext } = await import(
  path.join(process.argv[2], "git-context.ts")
);

try {
  const { gitDir, commonDir } = Repository.discover(process.cwd(), {
    linkedOnly: true,
  });
  const paths = [gitDir, commonDir];
  // Codex の glob 構文に当たる path には、個別の読み取り許可を設定できない。
  if (!paths.some((entry) => /[*?[\]]/u.test(entry))) {
    // Scoped table 同士のマージで、利用者の子パスの拒否を保持する。
    const entries = paths.map(
      (entry) => `${JSON.stringify(entry)}={"."="read"}`
    );
    console.log(
      `permissions.dotfiles-secure.filesystem={${entries.join(",")}}`
    );
  }
} catch (error) {
  if (!(error instanceof InvalidContext)) {
    throw error;
  }
}
