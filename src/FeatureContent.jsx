// Preserve the article and chart markup while rendering its elements through React.
import { createElement } from "react";
const names = {
  class: "className",
  for: "htmlFor",
  tabindex: "tabIndex",
  readonly: "readOnly",
  autocomplete: "autoComplete",
  maxlength: "maxLength",
  colspan: "colSpan",
  rowspan: "rowSpan",
  srcset: "srcSet",
  viewbox: "viewBox",
};
const flags = new Set([
  "hidden",
  "disabled",
  "required",
  "multiple",
  "open",
  "readOnly",
  "inert",
  "autoFocus",
]);
function element(node, key) {
  if (node.nodeType === Node.TEXT_NODE) return node.data;
  if (node.nodeType !== Node.ELEMENT_NODE) return null;
  const tag = node.localName;
  const props = { key };
  for (const attr of node.attributes) {
    const name = names[attr.name] || attr.name;
    if (name === "style") {
      props.style = {};
      for (const property of node.style) {
        const jsName = property.startsWith("--")
          ? property
          : property.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
        props.style[jsName] = node.style.getPropertyValue(property);
      }
    } else if (name === "checked") props.defaultChecked = true;
    else if (name === "selected") continue;
    else if (name === "value" && tag === "input")
      props.defaultValue = attr.value;
    else props[name] = flags.has(name) ? true : attr.value;
  }
  if (tag === "svg") {
    props.dangerouslySetInnerHTML = { __html: node.innerHTML };
    return createElement(tag, props);
  }
  if (tag === "textarea")
    return createElement(tag, { ...props, defaultValue: node.value });
  if (tag === "select")
    props.defaultValue = node.multiple
      ? [...node.selectedOptions].map((o) => o.value)
      : node.value;
  return createElement(tag, props, ...Array.from(node.childNodes, element));
}
export function featureNodes(markup) {
  const template = document.createElement("template");
  template.innerHTML = markup;
  return Array.from(template.content.childNodes, element);
}
