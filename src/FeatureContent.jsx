import { createElement } from "react";
const reactAttributeNames = {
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
  // 통계·구독 화면의 SVG 아이콘이 쓰는 속성. React는 camelCase만 받는다.
  "stroke-width": "strokeWidth",
  "stroke-linecap": "strokeLinecap",
  "stroke-linejoin": "strokeLinejoin",
  "fill-rule": "fillRule",
  "clip-rule": "clipRule",
  "stroke-dasharray": "strokeDasharray",
  "stroke-opacity": "strokeOpacity",
  "fill-opacity": "fillOpacity",
};
const booleanAttributes = new Set([
  "hidden",
  "disabled",
  "required",
  "multiple",
  "open",
  "readOnly",
  "inert",
  "autoFocus",
]);
function toReactNode(node, key) {
  if (node.nodeType === Node.TEXT_NODE) return node.data;
  if (node.nodeType !== Node.ELEMENT_NODE) return null;
  const tag = node.localName;
  const props = {
    key,
  };
  for (const attr of node.attributes) {
    const name = reactAttributeNames[attr.name] || attr.name;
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
    else props[name] = booleanAttributes.has(name) ? true : attr.value;
  }
  if (tag === "svg") {
    props.dangerouslySetInnerHTML = {
      __html: node.innerHTML,
    };
    return createElement(tag, props);
  }
  if (tag === "textarea")
    return createElement(tag, {
      ...props,
      defaultValue: node.value,
    });
  if (tag === "select")
    props.defaultValue = node.multiple
      ? [...node.selectedOptions].map((o) => o.value)
      : node.value;
  return createElement(tag, props, ...Array.from(node.childNodes, toReactNode));
}
// 메일·통계 등에서 만든 HTML 조각을 React 요소로 변환한다.
// 폼 값은 defaultValue/defaultChecked로 옮겨 사용자가 직접 수정할 수 있게 한다.
export function featureNodes(markup) {
  const template = document.createElement("template");
  template.innerHTML = markup;
  return Array.from(template.content.childNodes, toReactNode);
}
