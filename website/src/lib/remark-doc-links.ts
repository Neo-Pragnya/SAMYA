import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { Root } from "mdast";
import type { Plugin } from "unified";
import { site } from "./site";

// Rewrites relative links between Markdown files in the docs folder (e.g. `../guides/release.md#3-what`) to site
// routes (`/docs/guides/release/#3-what`), so the same Markdown works on GitHub and on the site.
const docsRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../../docs");
const repoRoot = path.resolve(docsRoot, "..");
const siteBase = process.env.SITE_BASE ?? "/";
const basePrefix = siteBase === "/" ? "" : `/${siteBase.replace(/^\/+|\/+$/g, "")}`;

interface LinkNode {
  type: string;
  url?: string;
  alt?: string | null;
  children?: unknown[];
}

const assetsRoot = path.join(docsRoot, "assets");

// An image under docs/assets/ is served from <base>docs/assets/ (astro.config.mjs copies the folder into public/).
// It is wrapped in a link to the full-size file, so a reader on a phone can open and zoom an animated figure.
export function assetRoute(filePath: string): string | undefined {
  const relative = path.relative(assetsRoot, filePath);
  if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) return undefined;
  return `${basePrefix}/docs/assets/${relative.replace(/\\/g, "/")}`;
}

export function docRoute(filePath: string): string | undefined {
  const relative = path.relative(docsRoot, filePath);
  if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) return undefined;
  if (!relative.toLowerCase().endsWith(".md")) return undefined;
  const route = relative.replace(/\\/g, "/").replace(/(^|\/)index\.md$/i, "$1").replace(/\.md$/i, "");
  return `/docs/${route}${route && !route.endsWith("/") ? "/" : ""}`;
}

// A relative link to a file elsewhere in the repository (for example `../benchmarks/README.md`) has no page on the
// site, so it points at the file on GitHub instead. Only files that exist are rewritten.
export function repoBlob(filePath: string): string | undefined {
  const relative = path.relative(repoRoot, filePath);
  if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) return undefined;
  if (!existsSync(filePath)) return undefined;
  return `${site.repo}/blob/main/${relative.replace(/\\/g, "/")}`;
}

export const remarkDocLinks: Plugin<[], Root> = () => (tree, file) => {
  const source = file.history[0];
  if (!source || !path.isAbsolute(source) || !docRoute(source)) return;

  const walk = (node: LinkNode) => {
    if (!Array.isArray(node.children)) return;
    const children = node.children as LinkNode[];
    for (const [index, child] of children.entries()) {
      if (child.type === "image" && typeof child.url === "string" && !/^(?:[a-z][a-z\d+.-]*:|\/|#)/i.test(child.url)) {
        const route = assetRoute(path.resolve(path.dirname(source), child.url));
        if (route) {
          child.url = route;
          if (node.type !== "link") children[index] = { type: "link", url: route, children: [child] };
        }
        continue;
      }
      if (
        (child.type === "link" || child.type === "definition") &&
        typeof child.url === "string" &&
        !/^(?:[a-z][a-z\d+.-]*:|\/|#)/i.test(child.url)
      ) {
        const [pathname, ...fragment] = child.url.split("#");
        const target = path.resolve(path.dirname(source), pathname ?? "");
        const hash = fragment.length ? `#${fragment.join("#")}` : "";
        const route = docRoute(target);
        if (route) child.url = `${basePrefix}${route}${hash}`;
        else {
          const blob = repoBlob(target);
          if (blob) child.url = `${blob}${hash}`;
        }
      }
      walk(child);
    }
  };
  walk(tree as unknown as LinkNode);
};
