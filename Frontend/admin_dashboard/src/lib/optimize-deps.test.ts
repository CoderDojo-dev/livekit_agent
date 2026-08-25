import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { APP_RUNTIME_DEPS, NOT_PRE_BUNDLED, OPTIMIZE_DEPS_INCLUDE } from "./optimize-deps";

/**
 * Guards the invariant described at the top of optimize-deps.ts: every
 * third-party package the app imports must be pre-bundled in Vite's cold-start
 * pass, or explicitly acknowledged as deliberately not pre-bundled.
 *
 * The failure this prevents is not a build error — it is a page that renders
 * fine nine times out of ten and then dies with "Cannot read properties of null
 * (reading 'useContext')" because a late-discovered dependency rolled
 * browserHash under a live React tree. Nothing about adding an import warns you
 * that you re-armed it, so the warning has to live here.
 */

const SRC = join(import.meta.dirname, "..");

function* sourceFiles(dir: string): Generator<string> {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) yield* sourceFiles(path);
    else if (/\.tsx?$/.test(entry.name)) yield path;
  }
}

/** `@scope/name/sub` -> `@scope/name`; `name/sub` -> `name`. Subpaths are separate
 *  optimizer entries, so `motion/react` must stay `motion/react`, but a deep
 *  import such as `@tanstack/react-start/server` resolves through its package. */
function packageEntry(specifier: string): string {
  const parts = specifier.split("/");
  return specifier.startsWith("@") ? parts.slice(0, 2).join("/") : (parts[0] ?? specifier);
}

/** Comments out, before anything looks for an import.
 *
 *  Prose is allowed to contain the word "from" followed by a quoted phrase, and
 *  in this codebase it does -- a JSDoc line reading `from "we could not ask"`
 *  was being reported as an unlisted dependency. A scanner that fails on the
 *  file's own documentation trains people to ignore it. `//` inside a string
 *  (a URL) can be truncated by this, which at worst hides a specifier that was
 *  never a package name anyway. */
function withoutComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
}

function importedPackages(): Set<string> {
  const found = new Set<string>();
  const pattern = /(?:from|import)\s+["']([^"']+)["']/g;
  for (const file of sourceFiles(SRC)) {
    const source = withoutComments(readFileSync(file, "utf8"));
    for (const [, specifier] of source.matchAll(pattern)) {
      // Relative paths, the "@/" alias, and node: builtins are not packages.
      if (!specifier || /^[.@]\/|^\.|^node:/.test(specifier)) continue;
      found.add(specifier);
    }
  }
  return found;
}

describe("optimizeDeps.include completeness", () => {
  const acknowledged = new Set<string>([...OPTIMIZE_DEPS_INCLUDE, ...NOT_PRE_BUNDLED]);

  it("covers every third-party package imported from src/", () => {
    const unlisted = [...importedPackages()].filter(
      (specifier) => !acknowledged.has(specifier) && !acknowledged.has(packageEntry(specifier)),
    );
    expect(
      unlisted,
      "Add these to APP_RUNTIME_DEPS (pre-bundle them) or to NOT_PRE_BUNDLED " +
        "(with a comment saying why) in src/lib/optimize-deps.ts. See the header " +
        "there for what happens if you skip this.",
    ).toEqual([]);
  });

  it("lists no package twice", () => {
    expect(OPTIMIZE_DEPS_INCLUDE.length).toBe(new Set(OPTIMIZE_DEPS_INCLUDE).size);
  });

  it("never both pre-bundles and excludes the same package", () => {
    const overlap = APP_RUNTIME_DEPS.filter((name) =>
      (NOT_PRE_BUNDLED as readonly string[]).includes(name),
    );
    expect(overlap).toEqual([]);
  });
});
