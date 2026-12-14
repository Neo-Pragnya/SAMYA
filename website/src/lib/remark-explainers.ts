import type { Root } from "mdast";
import type { Plugin } from "unified";

// <!-- explainer: capacity --> on its own line becomes <div class="explainer-slot" data-explainer="capacity">.
// The docs page renders the explainer component and moves it into the slot (see pages/docs/[...slug].astro);
// on GitHub the comment is invisible and the page's static figure stands in for it.
interface Node {
  type: string;
  value?: string;
  children?: Node[];
  data?: { hName?: string; hProperties?: Record<string, unknown> };
}

const MARKER = /^<!--\s*explainer:\s*([a-z0-9/-]+)\s*-->$/;

export const remarkExplainers: Plugin<[], Root> = () => (tree) => {
  const walk = (node: Node) => {
    for (const child of node.children ?? []) {
      const m = child.type === "html" ? MARKER.exec((child.value ?? "").trim()) : null;
      if (m) {
        child.type = "explainerSlot";
        child.data = { hName: "div", hProperties: { className: ["explainer-slot"], dataExplainer: m[1] } };
        delete child.value;
        continue;
      }
      walk(child);
    }
  };
  walk(tree as unknown as Node);
};
