import { spawnSync } from "node:child_process";
import {
  chmodSync,
  closeSync,
  constants,
  fstatSync,
  linkSync,
  lstatSync,
  mkdirSync,
  openSync,
  readFileSync,
  realpathSync,
  renameSync,
  rmdirSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { isDeepStrictEqual } from "node:util";

// Recognize both profiles when validating a registration made before #671.
const registrationProfiles = ["dotfiles", "dotfiles-secure"] as const;
type Profile = (typeof registrationProfiles)[number];
interface Grant {
  profile: Profile;
  directory: string;
}
interface Config {
  permissions?: Partial<
    Record<Profile, { filesystem?: Record<string, unknown> }>
  >;
}
interface ProjectFile {
  text: string;
  mode: number;
  inode: number;
  device: number;
}

const begin = "\n# BEGIN codex-git-read\n";
const end = "# END codex-git-read\n";
const conflictingRule = "対象 Git dir の既存の権限設定と衝突しました。";
// open(2) の読み取り・symlink 拒否フラグ。
/* oxlint-disable no-bitwise */
const openFlags =
  constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK;
/* oxlint-enable no-bitwise */
const decoder = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

const contains = (directory: string, target: string): boolean => {
  const remainder = path.relative(directory, target);
  return (
    remainder !== ".." &&
    !remainder.startsWith(`..${path.sep}`) &&
    !path.isAbsolute(remainder)
  );
};

const parseConfig = (text: string): Config => {
  try {
    return Bun.TOML.parse(text) as Config;
  } catch {
    throw new Error(".codex/config.toml の TOML を読み込めません。");
  }
};

const render = (grants: Grant[]): string =>
  grants
    .map(
      ({ profile, directory }) =>
        `[permissions."${profile}".filesystem.${JSON.stringify(directory)}]\n"." = "read"\n`
    )
    .join("");

const normalizeDirectoryKey = (directory: string): string =>
  directory.replace(/\/+$/u, "") || directory.slice(0, 1);

const rulesForDirectory = (
  filesystem: Record<string, unknown> | undefined,
  directory: string
): unknown[] =>
  Object.entries(filesystem ?? {})
    .filter(([key]) => normalizeDirectoryKey(key) === directory)
    .map(([, rule]) => rule);

const addGrants = (config: Config, grants: Grant[]): Config => {
  const result = structuredClone(config);
  result.permissions ??= {};
  for (const { profile, directory } of grants) {
    result.permissions[profile] ??= {};
    const policy = result.permissions[profile];
    policy.filesystem ??= {};
    const { filesystem } = policy;
    if (rulesForDirectory(filesystem, directory).length > 0) {
      throw new Error(conflictingRule);
    }
    filesystem[directory] = { ".": "read" };
  }
  return result;
};

const splitConfig = (
  text: string,
  gitDirectories: readonly string[]
): { base: string; block: string } => {
  const start = text.indexOf(begin);
  if (
    start === -1 &&
    !text.includes(begin.trim()) &&
    !text.includes(end.trim())
  ) {
    return { base: text, block: "" };
  }
  const stop = text.indexOf(end, start + begin.length);
  if (start === -1 || stop === -1) {
    throw new Error("codex-git-read の管理ブロックが不完全です。");
  }

  const block = text.slice(start + begin.length, stop);
  const base = text.slice(0, start) + text.slice(stop + end.length);
  const contents = parseConfig(block);
  const grants = registrationProfiles.flatMap((profile) =>
    Object.keys(contents.permissions?.[profile]?.filesystem ?? {}).map(
      (directory) => ({
        directory,
        profile,
      })
    )
  );
  if (
    grants.length === 0 ||
    grants.length > 4 ||
    grants.some(({ directory }) => !gitDirectories.includes(directory)) ||
    render(grants) !== block ||
    !isDeepStrictEqual(parseConfig(text), addGrants(parseConfig(base), grants))
  ) {
    throw new Error("codex-git-read の管理ブロックを安全に照合できません。");
  }
  return { base, block };
};

const projectDirectory = (directory: string): boolean => {
  const entry = lstatSync(directory, { throwIfNoEntry: false });
  if (entry && (!entry.isDirectory() || entry.uid !== process.getuid?.())) {
    throw new Error(
      ".codex は現在の利用者が所有する通常ディレクトリである必要があります。"
    );
  }
  return entry !== undefined;
};

const readConfig = (filename: string): ProjectFile | undefined => {
  let fd: number;
  try {
    fd = openSync(filename, openFlags);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") {
      return undefined;
    }
    throw new Error(".codex/config.toml を通常ファイルとして開けません。", {
      cause: error,
    });
  }
  try {
    const info = fstatSync(fd);
    if (!info.isFile() || info.uid !== process.getuid?.() || info.nlink !== 1) {
      throw new Error(
        ".codex/config.toml は現在の利用者が所有する通常ファイルである必要があります。"
      );
    }
    return {
      device: info.dev,
      inode: info.ino,
      mode: info.mode % 0o1000,
      text: decoder.decode(readFileSync(fd)),
    };
  } finally {
    closeSync(fd);
  }
};

const publish = (
  directory: string,
  filename: string,
  previous: ProjectFile | undefined,
  text: string
) => {
  if (!projectDirectory(directory)) {
    mkdirSync(directory, { mode: 0o700 });
  }
  const staging = path.join(directory, ".codex-git-read.lock");
  try {
    mkdirSync(staging, { mode: 0o700 });
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "EEXIST") {
      throw new Error("別の登録処理が進行中か、前回のロックが残っています。", {
        cause: error,
      });
    }
    throw error;
  }
  const candidate = path.join(staging, "config.toml");
  try {
    writeFileSync(candidate, text, {
      flag: "wx",
      mode: previous?.mode ?? 0o600,
    });
    if (previous) {
      chmodSync(candidate, previous.mode);
    }
    projectDirectory(directory);
    if (!isDeepStrictEqual(readConfig(filename), previous)) {
      throw new Error("処理中に .codex/config.toml が更新されました。");
    }
    if (previous) {
      renameSync(candidate, filename);
    } else {
      linkSync(candidate, filename);
    }
  } finally {
    if (lstatSync(candidate, { throwIfNoEntry: false })) {
      unlinkSync(candidate);
    }
    rmdirSync(staging);
  }
};

try {
  const [library, option] = process.argv.slice(2);
  const remove = option === "--remove";
  const { Repository, InvalidContext, gitEnvironment } = await import(
    path.join(library, "git-context.ts")
  );
  let repository;
  try {
    repository = Repository.discover(process.cwd(), { linkedOnly: true });
  } catch (error) {
    if (error instanceof InvalidContext) {
      throw new TypeError(
        "所属を照合できる linked worktree で実行してください。",
        { cause: error }
      );
    }
    throw error;
  }
  const paths: string[] = [repository.gitDir, repository.commonDir];
  if (paths.some((directory) => /[*?[\]]/u.test(directory))) {
    throw new Error(
      "Git dir に Codex が glob として扱う文字が含まれています。"
    );
  }
  const userHome = realpathSync(homedir());
  if (
    paths.some(
      (directory) =>
        contains(directory, repository.root) || contains(directory, userHome)
    )
  ) {
    throw new Error("worktree やホーム全体を含む Git dir は登録できません。");
  }
  const identity = repository.identity();
  const tracked = spawnSync(
    "git",
    ["-C", repository.root, "ls-files", "-z", "--", ".codex/config.toml"],
    { env: { ...gitEnvironment(), GIT_OPTIONAL_LOCKS: "0" } }
  );
  if (tracked.status !== 0) {
    throw new Error(".codex/config.toml の追跡状態を確認できません。");
  }
  if (tracked.stdout.length) {
    throw new Error(
      "Git で追跡されている .codex/config.toml は変更できません。"
    );
  }

  const configDirectory = path.join(repository.root, ".codex");
  const filename = path.join(configDirectory, "config.toml");
  const previous = projectDirectory(configDirectory)
    ? readConfig(filename)
    : undefined;
  const original = previous?.text ?? "";
  const { base, block } = splitConfig(original, paths);
  let updated = base;
  if (!remove) {
    const config = parseConfig(base);
    const candidates: Grant[] = paths.map((directory) => ({
      directory,
      profile: "dotfiles",
    }));
    const grants = candidates.filter(({ profile, directory }) => {
      const existing = rulesForDirectory(
        config.permissions?.[profile]?.filesystem,
        directory
      );
      if (
        existing.some(
          (rule) =>
            rule !== "read" &&
            (rule as { "."?: string } | undefined)?.["."] !== "read"
        )
      ) {
        throw new Error(conflictingRule);
      }
      return existing.length === 0;
    });
    const next = render(grants);
    if (next) {
      updated = next === block ? original : base + begin + next + end;
    }
    const expected = addGrants(config, grants);
    if (!isDeepStrictEqual(parseConfig(updated), expected)) {
      throw new Error("既存の TOML と権限設定を安全に結合できません。");
    }
  }
  if (updated !== original) {
    repository.checkUnchanged(identity);
    publish(configDirectory, filename, previous, updated);
  }
  console.log(
    remove
      ? "この worktree の Git 読み取り登録を解除しました。"
      : "この worktree の Git 読み取り設定を確認しました。"
  );
} catch (error) {
  console.error(
    `codex-git-read: ${error instanceof Error ? error.message : "登録処理に失敗しました。"}`
  );
  process.exitCode = 1;
}
