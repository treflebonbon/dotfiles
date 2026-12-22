import {
  closeSync,
  constants,
  fstatSync,
  lstatSync,
  openSync,
  readFileSync,
  realpathSync,
  statSync,
} from "node:fs";
import path from "node:path";

export class DotenvError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DotenvError";
  }
}

type Environment = Record<string, string | undefined>;

const ESCAPES: Record<string, string> = {
  '"': '"',
  "'": "'",
  "\\": "\\",
  a: "\u0007",
  b: "\b",
  f: "\f",
  n: "\n",
  r: "\r",
  t: "\t",
  v: "\v",
};

// python-dotenv の文法: `export` 接頭辞、単一・二重引用符（複数行可）、行末コメント、値なしの bare key。
const LINE =
  /[^\S\r\n]*(?:export[^\S\r\n]+)?(?:'(?<quotedKey>[^']*)'|(?<plainKey>[^=#\s]+))[^\S\r\n]*(?:(?<equals>=)[^\S\r\n]*(?:'(?<single>(?:\\[\s\S]|[^'\\])*)'|"(?<double>(?:\\[\s\S]|[^"\\])*)"|(?!['"])(?<bare>(?:[^\r\n#]|(?<=\S)#)*))?)?[^\S\r\n]*(?:#[^\r\n]*)?(?:\r\n|\n|\r|$)/uy;

const BLANK = /[^\S\r\n]*(?:#[^\r\n]*)?(?:\r\n|\n|\r|$)/uy;
const NEWLINE = /\r\n|\n|\r/gu;
const SINGLE_ESCAPE = /\\(?<char>['\\])/gu;
const DOUBLE_ESCAPE = /\\(?<char>[\\'"abfnrtv])/gu;
const REFERENCE = /\$\{(?<name>[^}:]*)(?::-(?<fallback>[^}]*))?\}/gu;

export const parseDotenv = (
  text: string
): { key: string; value: string; line: number }[] => {
  const bindings: { key: string; value: string; line: number }[] = [];
  let position = 0;
  let line = 1;
  while (position < text.length) {
    BLANK.lastIndex = position;
    const blank = BLANK.exec(text);
    if (blank) {
      line += 1;
      position += blank[0].length;
      continue;
    }
    LINE.lastIndex = position;
    const match = LINE.exec(text);
    if (!match?.groups) {
      throw new DotenvError(`invalid root .env at line ${line}`);
    }
    const { quotedKey, plainKey, equals, single, double, bare } = match.groups;
    const key = quotedKey ?? plainKey;
    if (equals === undefined) {
      // bare key: python-dotenv は値なしとして無視する
    } else if (single !== undefined) {
      bindings.push({
        key,
        line,
        value: single.replaceAll(SINGLE_ESCAPE, "$<char>"),
      });
    } else if (double === undefined) {
      bindings.push({ key, line, value: (bare ?? "").trim() });
    } else {
      bindings.push({
        key,
        line,
        value: double.replaceAll(
          DOUBLE_ESCAPE,
          (_match, char: string) => ESCAPES[char]
        ),
      });
    }
    line += (match[0].match(NEWLINE) ?? []).length;
    position += match[0].length;
  }
  return bindings;
};

const own = (environment: Environment, name: string): string | undefined =>
  Object.hasOwn(environment, name) ? environment[name] : undefined;

export const expand = (value: string, environment: Environment): string =>
  value.replaceAll(
    REFERENCE,
    (_match, name: string, fallback?: string) =>
      own(environment, name) ?? fallback ?? ""
  );

// root の `.env` だけを読む。root 内の通常ファイルへ解決し、開いた inode が解決結果と一致することを確かめる。
// 検査と open の間の差替えは検出するが、防ぐものではない（ADR-0092 参照）。
// Codex の dotenv deny は、`.env` がなければ unlink 済みの空 inode を置く。realpath は ENOENT になる（lstat・stat・fstat は通る）。
// symlink のときだけ realpath で解決し、通常ファイルは root からの path をそのまま使う。
const resolveEnvFile = (physicalRoot: string, file: string): string =>
  lstatSync(file).isSymbolicLink()
    ? realpathSync(file)
    : `${physicalRoot + path.sep}.env`;

export const readRootDotenv = (root: string): string | null => {
  const file = `${root + path.sep}.env`;
  try {
    lstatSync(file);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") {
      return null;
    }
    throw new DotenvError(
      `cannot read root .env (${(error as NodeJS.ErrnoException).code ?? "lstat"})`
    );
  }
  let descriptor: number | undefined;
  try {
    const physicalRoot = realpathSync(root);
    const target = resolveEnvFile(physicalRoot, file);
    if (!target.startsWith(physicalRoot + path.sep)) {
      throw new DotenvError(
        target === physicalRoot
          ? "root .env must be a regular file"
          : "root .env must stay inside the current worktree"
      );
    }
    // O_NOFOLLOW は最終成分だけを守るため、開いた後に解決結果と inode の一致も確認する。
    descriptor = openSync(
      target,
      constants.O_RDONLY + constants.O_NOFOLLOW + constants.O_NONBLOCK
    );
    const opened = fstatSync(descriptor, { bigint: true });
    if (!opened.isFile()) {
      throw new DotenvError("root .env must be a regular file");
    }
    const again = resolveEnvFile(physicalRoot, file);
    const current = statSync(again, { bigint: true });
    if (
      again !== target ||
      current.dev !== opened.dev ||
      current.ino !== opened.ino
    ) {
      throw new DotenvError("cannot read root .env (changed while reading)");
    }
    return new TextDecoder("utf-8", { fatal: true }).decode(
      readFileSync(descriptor)
    );
  } catch (error) {
    if (error instanceof DotenvError) {
      throw error;
    }
    throw new DotenvError(
      `cannot read root .env (${(error as NodeJS.ErrnoException).code ?? "decode"})`
    );
  } finally {
    if (descriptor !== undefined) {
      closeSync(descriptor);
    }
  }
};

export const dotenvEnvironment = (
  root: string,
  prepared: Environment,
  inherited: Environment
): Environment => {
  const raw = readRootDotenv(root);
  if (raw === null) {
    return prepared;
  }
  // 旧版は Python のテキストストリームで読み、CRLF と CR を LF にしていた。
  const text = raw.replaceAll(/\r\n?/gu, "\n");
  const environment: Environment = Object.assign(Object.create(null), prepared);
  const expansion: Environment = Object.assign(
    Object.create(null),
    prepared,
    inherited
  );
  for (const { key, value, line } of parseDotenv(text)) {
    if (
      !key ||
      key.includes("=") ||
      key.includes("\0") ||
      value.includes("\0")
    ) {
      throw new DotenvError(`invalid root .env at line ${line}`);
    }
    const resolved = expand(value, expansion);
    environment[key] = own(inherited, key) ?? own(prepared, key) ?? resolved;
    expansion[key] = environment[key];
  }
  return environment;
};
