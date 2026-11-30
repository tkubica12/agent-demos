const mentionTag = /<at>([\s\S]*?)<\/at>/g;
const interactive = "button, input, select, textarea, iframe, object, embed, script, style, .html-widget";

/** Plain-text copy of a response: markdown source with mention tags reduced to names and widgets omitted. */
export function responseText(parts: ({ text: string } | object)[]): string {
  return parts.flatMap((part) => "text" in part && typeof part.text === "string" ? [part.text] : [])
    .join("\n").replace(mentionTag, "$1").replace(/\n{3,}/g, "\n\n").trim();
}

/** Rich-text copy of the rendered response without interactive controls or embedded widgets. */
export function responseHtml(element: Element): string {
  const clone = element.cloneNode(true) as Element;
  clone.querySelectorAll(interactive).forEach((node) => node.remove());
  return clone.innerHTML.trim();
}

export async function copyResponse(plain: string, html: string) {
  const clipboard = globalThis.navigator?.clipboard;
  if (!clipboard) throw new Error("Copying requires clipboard access on a secure (HTTPS) page.");
  if (typeof ClipboardItem === "undefined" || !clipboard.write) {
    await clipboard.writeText(plain);
    return;
  }
  await clipboard.write([new ClipboardItem({
    "text/plain": new Blob([plain], { type: "text/plain" }),
    "text/html": new Blob([html], { type: "text/html" }),
  })]);
}
