// dotfiles 側の devshell-env glue。Repository・trust・環境準備は固定版 plugin の lib/bun が所有し、
// ここは with-env の起動計画、.env の読込み、Claude session の reload/hook だけを持つ。
// 起動元の bash wrapper が DEVSHELL_ENV_LIB（検証済み lib/bun）を渡す。
import { dlopen, FFIType } from "bun:ffi";
import { createHash, randomUUID } from "node:crypto";
import {
  appendFileSync,
  closeSync,
  existsSync,
  lstatSync,
  mkdirSync,
  openSync,
  readFileSync,
  renameSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { homedir } from "node:os";
import path from "node:path";

import { DotenvError, dotenvEnvironment } from "./dotenv.ts";

const lib = process.env.DEVSHELL_ENV_LIB;
if (!lib) {
  console.error(
    "devshell-env: fixed plugin environment unavailable: missing DEVSHELL_ENV_LIB"
  );
  process.exit(1);
}
const self = process.env.DEVSHELL_ENV_SELF;
// wrapper の内部変数は Nix 準備と起動先へ渡さない。
delete process.env.DEVSHELL_ENV_LIB;
delete process.env.DEVSHELL_ENV_SELF;
const load = (name: string) => import(path.join(lib, name));
const environmentModule = await load("devshell-environment.ts");
const gitContext = await load("git-context.ts");
const {
  PreparationError,
  executable,
  prepareEnvironment,
  reuseEnvironment,
  selectedOutput,
  trusted,
  trustCommand,
} = environmentModule;
const { InvalidContext, Repository } = gitContext;

type Environment = Record<string, string | undefined>;
interface RepositoryLike {
  readonly root: string;
  readonly identity: () => unknown;
}
const here = import.meta.dirname;
const FILTERED = [
  "CLAUDE_",
  "ANTHROPIC_",
  "DEVSHELL_ENV_",
  "BASH",
  "__devshell_",
];

// 固定版の runner は起動前に環境を変える（DO_NOT_TRACK、BUN_*、NODE_* など）。
// wrapper が fd 3 に渡す起動元の環境へ戻し、dotenv の展開と exec 差分の基準を旧版と揃える。
const restoreCallerEnvironment = (): Environment | null => {
  let bytes: Buffer;
  try {
    bytes = readFileSync(3);
  } catch {
    return null;
  }
  const entries = environmentModule
    .decodeSurrogateEscape(bytes)
    .split("\0")
    .filter(Boolean);
  for (const key of Object.keys(process.env)) {
    Reflect.deleteProperty(process.env, key);
  }
  // process.env への代入は不対サロゲート（非 UTF-8 の値）を U+FFFD に変えるため、正確な値はこの辞書で持つ。
  const exact: Environment = {};
  for (const entry of entries) {
    const separator = entry.indexOf("=");
    if (separator > 0) {
      const name = entry.slice(0, separator);
      exact[name] = entry.slice(separator + 1);
      process.env[name] = exact[name];
    }
  }
  return exact;
};

const withEnv = async (): Promise<number> => {
  const { rawArguments, writeExecFrame } = await load("raw-exec-frame.ts");
  let args: string[] = rawArguments();
  args = args.slice(1);
  const reusePrepared = args[0] === "--prepared";
  if (reusePrepared) {
    args = args.slice(1);
  }
  if (args[0] === "--") {
    args = args.slice(1);
  }
  if (!args.length) {
    throw new PreparationError(
      "usage: devshell-env with-env [--prepared] -- command [args...]"
    );
  }
  const inherited: Environment = restoreCallerEnvironment() ?? {
    ...process.env,
  };
  const repo = Repository.discover(process.cwd(), { allowGitfile: true });
  let prepared: Environment;
  if (reusePrepared) {
    prepared = reuseEnvironment(repo, inherited);
  } else {
    // The normal public entry always prepares, regardless of ambient metadata.
    delete inherited.DEVSHELL_ENV_CONTEXT;
    prepared = prepareEnvironment(repo, inherited, { requireTrust: false });
    delete prepared.DEVSHELL_ENV_CONTEXT;
  }
  // This read-only copy is installed only inside the raw outer namespace.
  const isolated = self === "/nix/codex-isolation/bin/devshell-env";
  const environment = isolated
    ? prepared
    : dotenvEnvironment(repo.root, prepared, inherited);
  writeExecFrame(args, environment);
  return 0;
};

// --- Claude session ---

const stateRoot = (): string =>
  path.join(
    process.env.CLAUDE_CONFIG_DIR ?? path.join(homedir(), ".claude"),
    "projects/.devshell-env"
  );

const validateSession = (directory: string): string => {
  const root = stateRoot();
  if (
    path.dirname(directory) !== root ||
    !/^[0-9a-f]{64}$/u.test(directory.slice(root.length + 1))
  ) {
    throw new InvalidContext("invalid Claude session state path");
  }
  for (const entry of [directory, root]) {
    try {
      if (lstatSync(entry).isSymbolicLink()) {
        throw new InvalidContext("symlinked Claude session state");
      }
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== "ENOENT") {
        throw error;
      }
    }
  }
  mkdirSync(directory, { mode: 0o700, recursive: true });
  const stat = statSync(directory);
  if (stat.uid !== (process.getuid?.() ?? -1) || stat.mode % 0o100 !== 0) {
    throw new InvalidContext(
      "Claude session state must be private to the current user"
    );
  }
  return directory;
};

const claudeSession = (sessionId: unknown): string => {
  if (typeof sessionId !== "string" || !sessionId) {
    throw new InvalidContext("missing Claude session_id");
  }
  return validateSession(
    path.join(stateRoot(), createHash("sha256").update(sessionId).digest("hex"))
  );
};

const LOCK_EX = 2;
const flock = (descriptor: number): number =>
  dlopen("libc.so.6", {
    flock: { args: [FFIType.i32, FFIType.i32], returns: FFIType.i32 },
  }).symbols.flock(descriptor, LOCK_EX);

// 排他 lock を保持したまま action を実行する。fd を閉じると lock が解放される。
const locked = <T>(directory: string, action: () => T): T => {
  const descriptor = openSync(path.join(directory, "lock"), "a");
  try {
    if (flock(descriptor) !== 0) {
      throw new InvalidContext("cannot lock Claude session");
    }
    return action();
  } finally {
    closeSync(descriptor);
  }
};

const writeSessionFile = (file: string, content: string) => {
  const temporary = `${file}.${randomUUID()}.tmp`;
  writeFileSync(temporary, content, { mode: 0o600 });
  renameSync(temporary, file);
};

const quote = (value: string) => `'${value.replaceAll("'", `'"'"'`)}'`;

const claudeEnvironment = (repo: RepositoryLike): Record<string, string> => {
  // Only a small bootstrap reaches Nix. In particular, an inherited value that
  // shellHook copies under another name must never reach a session file.
  const paths = [
    ...new Set(
      ["nix", "bash", "git", "cat"]
        .map((name) => executable(name))
        .filter((tool): tool is string => !!tool)
        .map((tool) => path.dirname(tool))
    ),
  ];
  const bootstrap: Environment = { HOME: homedir(), PATH: paths.join(":") };
  const prepared: Environment = prepareEnvironment(repo, bootstrap, {
    timeoutMs: 50_000,
  });
  const changes: Record<string, string> = {};
  for (const [key, value] of Object.entries(prepared)) {
    if (
      value !== undefined &&
      bootstrap[key] !== value &&
      /^[A-Za-z_][A-Za-z0-9_]*$/u.test(key) &&
      !FILTERED.some((prefix) => key.startsWith(prefix))
    ) {
      changes[key] = value;
    }
  }
  changes.PATH = (prepared.PATH ?? "")
    .split(":")
    .filter((entry) => entry && !paths.includes(entry))
    .join(":");
  return changes;
};

const writeClaudeEnvironment = (
  directory: string,
  changes: Record<string, string>
) => {
  const helper = path.resolve(here, "claude-env.sh");
  const lines = [
    `source ${quote(helper)}`,
    `__devshell_begin ${quote(randomUUID())} || return 0`,
    `export DEVSHELL_ENV_SESSION=${quote(directory)}`,
  ];
  for (const [key, value] of Object.entries(changes)) {
    lines.push(
      `${key === "PATH" ? "__devshell_path" : `__devshell_set ${key}`} ${quote(value)}`
    );
  }
  writeSessionFile(path.join(directory, "env.sh"), `${lines.join("\n")}\n`);
};

const updateClaudeEnvironment = (
  directory: string,
  cwd: unknown,
  force = false
): string | null => {
  let repo: RepositoryLike = null;
  let reason = "";
  let target: Record<string, unknown>;
  try {
    if (typeof cwd !== "string") {
      throw new InvalidContext("missing Claude cwd");
    }
    repo = Repository.discover(cwd);
    target = {
      flake:
        existsSync(path.join(repo.root, "flake.nix")) &&
        statSync(path.join(repo.root, "flake.nix")).isFile(),
      identity: repo.identity(),
      output: selectedOutput(repo),
      root: repo.root,
      trusted: trusted(repo),
    };
  } catch (error) {
    repo = null;
    target = { cwd: String(cwd) };
    reason = (error as Error).message;
  }
  const state = path.join(directory, "state.json");
  const serialized = JSON.stringify(target, (_, value) =>
    typeof value === "bigint" ? String(value) : value
  );
  try {
    if (
      !force &&
      existsSync(state) &&
      JSON.stringify(JSON.parse(readFileSync(state, "utf-8"))) === serialized
    ) {
      return null;
    }
  } catch {
    // Unreadable state is rebuilt below.
  }
  // Clear before evaluation, including timeout/interruption. A partial or failed
  // preparation must never leave the previous project's overlay active.
  writeClaudeEnvironment(directory, {});
  writeSessionFile(state, serialized);
  if (!repo) {
    throw new PreparationError(reason);
  }
  writeClaudeEnvironment(directory, claudeEnvironment(repo));
  return `devshell-env: ready; ${repo.root}#${target.output}`;
};

const claudeHook = (): number => {
  const payload = JSON.parse(readFileSync(0, "utf-8"));
  const event = payload?.hook_event_name;
  if (!["SessionStart", "CwdChanged", "PreToolUse"].includes(event)) {
    throw new InvalidContext("unsupported Claude hook event");
  }
  const directory = claudeSession(payload.session_id);
  const envFile = process.env.CLAUDE_ENV_FILE;
  if (!envFile && event !== "PreToolUse") {
    throw new InvalidContext("Claude hook did not supply CLAUDE_ENV_FILE");
  }
  const message = locked(directory, () => {
    const script = path.join(directory, "env.sh");
    if (event === "PreToolUse" && !existsSync(script)) {
      throw new InvalidContext(
        "SessionStart has not connected the Claude environment"
      );
    }
    if (!existsSync(script)) {
      writeClaudeEnvironment(directory, {});
    }
    const source = `\nsource ${quote(script)}\n`;
    if (envFile) {
      const current = existsSync(envFile) ? readFileSync(envFile, "utf-8") : "";
      if (!current.includes(source)) {
        appendFileSync(envFile, source);
      }
    }
    // CwdChanged is asynchronous and is absent on EnterWorktree in Claude
    // 2.1.263. Only synchronous events activate an overlay, using their actual
    // cwd, so a delayed CwdChanged can never overwrite a newer environment.
    if (event === "CwdChanged") {
      return null;
    }
    return updateClaudeEnvironment(
      directory,
      payload.cwd,
      event === "SessionStart"
    );
  });
  if (message) {
    console.log(JSON.stringify({ systemMessage: message }));
  }
  return 0;
};

const claudeReload = (): number => {
  const session = process.env.DEVSHELL_ENV_SESSION;
  if (!session || !existsSync(path.join(session, "state.json"))) {
    throw new InvalidContext("reload requires a managed Claude Bash session");
  }
  const directory = validateSession(session);
  const message = locked(directory, () =>
    updateClaudeEnvironment(directory, process.cwd(), true)
  );
  console.log(`${message}; applies to subsequent Bash commands`);
  return 0;
};

const KNOWN = [PreparationError, InvalidContext, DotenvError];
const expected = (error: unknown) =>
  KNOWN.some((type) => error instanceof type) ||
  ["ENOENT", "EACCES", "EEXIST", "ENOTDIR", "ETIMEDOUT"].includes(
    (error as NodeJS.ErrnoException).code ?? ""
  ) ||
  error instanceof SyntaxError;

const usage =
  "usage: devshell-env {trust|untrust|status|with-env|reload|claude-hook}";
const [command, ...rest] = process.argv.slice(2);
try {
  switch (command) {
    case "with-env": {
      try {
        process.exitCode = await withEnv();
      } catch (error) {
        if (!expected(error)) {
          throw error;
        }
        console.error(`with-env: ${(error as Error).message}`);
        process.exitCode = 1;
      }
      break;
    }
    case "reload": {
      try {
        process.exitCode = claudeReload();
      } catch (error) {
        if (!expected(error)) {
          throw error;
        }
        console.error(
          `devshell-env: ${(error as Error).message}; no project environment`
        );
        process.exitCode = 1;
      }
      break;
    }
    case "claude-hook": {
      try {
        process.exitCode = claudeHook();
      } catch (error) {
        console.log(
          JSON.stringify({
            systemMessage: `devshell-env: ${(error as Error).message}; no project environment`,
          })
        );
        process.exitCode = 0;
      }
      break;
    }
    case "trust":
    case "untrust":
    case "status": {
      if (rest.length > 1 || rest[0]?.startsWith("-")) {
        console.error(usage);
        process.exitCode = 2;
        break;
      }
      console.log(trustCommand(command, Repository.discover(rest[0] ?? ".")));
      break;
    }
    case "-h":
    case "--help": {
      console.log(usage);
      break;
    }
    default: {
      console.error(usage);
      process.exitCode = 2;
    }
  }
} catch (error) {
  console.error(`devshell-env: ${(error as Error).message}`);
  process.exitCode = 1;
}
