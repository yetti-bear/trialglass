/**
 * Minimal Zero-Dependency Native DOM JSX Factory (`h`, `Fragment`, `mount`).
 * Keeps PWA bundle <30 KB with zero third-party CDN or npm supply-chain surface.
 */

export type Child = Node | string | number | boolean | null | undefined | Child[];
// deno-lint-ignore no-explicit-any
export type ComponentFn = (props: any) => Node;

export function Fragment(props: { children?: Child[] }): DocumentFragment {
  const frag = document.createDocumentFragment();
  appendChildren(frag, props.children ?? []);
  return frag;
}

function appendChildren(parent: Node, children: Child | Child[]): void {
  if (Array.isArray(children)) {
    for (const c of children) appendChildren(parent, c);
    return;
  }
  if (children === null || children === undefined || typeof children === "boolean") {
    return;
  }
  if (children instanceof Node) {
    parent.appendChild(children);
  } else {
    parent.appendChild(document.createTextNode(String(children)));
  }
}

const SVG_NAMESPACE = "http://www.w3.org/2000/svg";
const SVG_TAGS = new Set([
  "svg",
  "g",
  "path",
  "rect",
  "circle",
  "ellipse",
  "line",
  "polyline",
  "polygon",
  "text",
  "tspan",
  "defs",
  "linearGradient",
  "stop",
  "clipPath",
  "title",
  "desc",
]);

export function h(
  tag: string | ComponentFn,
  // deno-lint-ignore no-explicit-any
  props: Record<string, any> | null,
  ...children: Child[]
): Node {
  if (typeof tag === "function") {
    return tag({ ...(props ?? {}), children });
  }
  const isSvg = SVG_TAGS.has(tag);
  const el = isSvg ? document.createElementNS(SVG_NAMESPACE, tag) : document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "className" || k === "class") {
        if (isSvg) {
          el.setAttribute("class", String(v));
        } else {
          (el as HTMLElement).className = String(v);
        }
      } else if (k === "style" && typeof v === "object") {
        Object.assign((el as HTMLElement).style, v);
      } else if (k.startsWith("on") && typeof v === "function") {
        el.addEventListener(k.slice(2).toLowerCase(), v);
      } else if (k === "htmlFor") {
        el.setAttribute("for", String(v));
      } else if (k === "value" && (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) {
        el.value = String(v);
        el.setAttribute("value", String(v));
      } else if (k === "defaultValue" && (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) {
        el.defaultValue = String(v);
        el.value = String(v);
      } else if (v === true) {
        el.setAttribute(k, "");
      } else {
        el.setAttribute(k, String(v));
      }
    }
  }
  appendChildren(el, children);
  return el;
}

export function mount(container: HTMLElement, node: Node): void {
  container.replaceChildren(node);
}

// Declare JSX IntrinsicElements for strict TypeScript checking
declare global {
  // deno-lint-ignore no-namespace
  namespace JSX {
    type Element = Node;
    interface IntrinsicElements {
      // deno-lint-ignore no-explicit-any
      [elemName: string]: Record<string, any>;
    }
  }
}
