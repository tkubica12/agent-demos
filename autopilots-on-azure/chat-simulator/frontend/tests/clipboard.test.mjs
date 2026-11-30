import assert from "node:assert/strict";
import test from "node:test";
import { copyResponse, responseText } from "../src/clipboard.ts";

test("copied response text keeps markdown, reduces mentions to names and omits widgets", () => {
  const text = responseText([
    { text: "### Summary\n\n<at>Jana Svobodová</at>, here is the plan:\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n\n" },
    { widget: { title: "Planner" }, index: 0 },
    { text: "\n- done" },
  ]);
  assert.equal(text, "### Summary\n\nJana Svobodová, here is the plan:\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n- done");
  assert.equal(responseText([{ widget: {}, index: 0 }]), "");
});

function browserGlobals(values) {
  const saved = Object.fromEntries(Object.keys(values).map((name) =>
    [name, Object.getOwnPropertyDescriptor(globalThis, name)]));
  for (const [name, value] of Object.entries(values)) {
    Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
  }
  return () => {
    for (const [name, descriptor] of Object.entries(saved)) {
      if (descriptor) Object.defineProperty(globalThis, name, descriptor);
      else delete globalThis[name];
    }
  };
}

test("copy writes plain and rich text together and fails explicitly without clipboard access", async (context) => {
  const writes = [];
  class ClipboardItem { constructor(items) { this.items = items; } }
  context.after(browserGlobals({ ClipboardItem, navigator: { clipboard: { write: async (items) => writes.push(items) } } }));
  await copyResponse("**Bold**", "<p><strong>Bold</strong></p>");
  const [[item]] = writes;
  assert.deepEqual(Object.keys(item.items).sort(), ["text/html", "text/plain"]);
  assert.equal(await item.items["text/plain"].text(), "**Bold**");
  assert.equal(await item.items["text/html"].text(), "<p><strong>Bold</strong></p>");
  browserGlobals({ navigator: {} });
  await assert.rejects(copyResponse("x", "x"), /secure \(HTTPS\) page/);
});
