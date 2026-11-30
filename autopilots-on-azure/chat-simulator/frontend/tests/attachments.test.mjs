import assert from "node:assert/strict";
import test from "node:test";
import { clipboardFiles, oversizeMessage } from "../src/attachments.ts";

const at = new Date(2026, 0, 2, 3, 4, 5);
const png = (name) => new File([new Uint8Array([137, 80, 78, 71])], name, { type: "image/png" });

test("generic clipboard images get a timestamped name while named files are kept", () => {
  const report = new File(["x"], "report.docx", { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" });
  const [single] = clipboardFiles([png("image.png")], at);
  assert.equal(single.name, "pasted-image-20260102-030405.png");
  assert.equal(single.type, "image/png");
  const [first, kept, second, document] = clipboardFiles(
    [png("image.png"), png("diagram.png"), new File(["x"], "", { type: "image/jpeg" }), report], at);
  assert.deepEqual([first.name, kept.name, second.name, document.name],
    ["pasted-image-20260102-030405-1.png", "diagram.png", "pasted-image-20260102-030405-2.jpg", "report.docx"]);
});

test("oversize messages use the server-provided limit", () => {
  const limit = 250 * 1024 * 1024;
  assert.equal(oversizeMessage({ name: "small.bin", size: limit }, limit), null);
  assert.equal(oversizeMessage({ name: "big.bin", size: limit + 1 }, limit),
    "big.bin is too large. Files must be 250 MB or smaller.");
  assert.equal(oversizeMessage({ name: "unknown.bin", size: limit + 1 }), null);
});
