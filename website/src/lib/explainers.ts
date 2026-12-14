// Explainer registry. Every component under src/components/explainers/ is an explainer named by its path without
// the extension: explainers/capacity.astro is "capacity", explainers/mech/bundle-cascade.astro is
// "mech/bundle-cascade". A docs page places one with the Markdown comment <!-- explainer: capacity --> (invisible
// on GitHub); remark-explainers.ts turns the comment into a slot and the docs page renders the component there.
import type { AstroComponentFactory } from "astro/runtime/server/index.js";

const modules = import.meta.glob<{ default: AstroComponentFactory }>("../components/explainers/**/*.astro", {
  eager: true,
});

export const EXPLAINERS: Record<string, AstroComponentFactory> = Object.fromEntries(
  Object.entries(modules).map(([file, mod]) => [
    file.replace(/^\.\.\/components\/explainers\//, "").replace(/\.astro$/, ""),
    mod.default,
  ]),
);

const MARKER = /<!--\s*explainer:\s*([a-z0-9/-]+)\s*-->/g;

/** Explainer names a Markdown body asks for, in order of appearance (each once). */
export function explainersIn(body: string | undefined): string[] {
  const names: string[] = [];
  for (const m of (body ?? "").matchAll(MARKER)) if (!names.includes(m[1])) names.push(m[1]);
  return names;
}
