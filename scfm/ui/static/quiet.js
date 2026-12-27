"use strict";
/* Writes that change nothing do nothing. The pages paint every value at each telemetry frame (about 20 a second),
   nearly always with what is already shown, and the browser redraws whatever is written, changed or not: on a gaming
   PC that is taken from the game. Loaded before a page's own script. */
(() => {
  const el = Element.prototype, setAttribute = el.setAttribute, replaceChildren = el.replaceChildren;
  el.setAttribute = function (name, value) {
    if (this.getAttribute(name) !== String(value)) setAttribute.call(this, name, value);
  };
  const quiet = (proto, name, same) => {
    const own = Object.getOwnPropertyDescriptor(proto, name);
    Object.defineProperty(proto, name, { ...own, set(value) { if (!same(this, value)) own.set.call(this, value); } });
  };
  quiet(el, "className", (e, v) => (e.getAttribute("class") ?? "") === String(v));
  quiet(HTMLElement.prototype, "title", (e, v) => e.title === String(v));
  quiet(HTMLElement.prototype, "hidden", (e, v) => e.hidden === v);
  for (const type of [HTMLButtonElement, HTMLInputElement]) quiet(type.prototype, "disabled", (e, v) => e.disabled === !!v);
  const holds = (node, text) => text === "" ? !node.firstChild
    : node.childNodes.length === 1 && node.firstChild.nodeType === Node.TEXT_NODE && node.firstChild.data === text;
  quiet(Node.prototype, "textContent", (n, v) => n.nodeType === Node.ELEMENT_NODE && holds(n, v == null ? "" : String(v)));
  // The nodes already there, in the same order, stay. New nodes always go in: the page may hold on to them (see swap).
  el.replaceChildren = function (...nodes) {
    const now = this.childNodes;
    if (now.length === nodes.length && nodes.every((n, i) => n === now[i] || typeof n === "string" && now[i].nodeType === Node.TEXT_NODE && now[i].data === n)) return;
    replaceChildren.apply(this, nodes);
  };
  /* replaceChildren for nodes nobody keeps a reference to, and whose click handlers depend only on their place and
     look: new nodes equal to the present ones are dropped. */
  window.swap = (parent, ...nodes) => {
    const now = parent.childNodes;
    if (now.length === nodes.length && nodes.every((n, i) => typeof n === "string" ? now[i].nodeType === Node.TEXT_NODE && now[i].data === n : now[i].isEqualNode(n))) return;
    replaceChildren.apply(parent, nodes);
  };
})();
