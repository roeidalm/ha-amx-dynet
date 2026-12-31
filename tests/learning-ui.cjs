// Exercise the production browser filter and file follower without a browser or HA.
const assert = require("node:assert/strict");
const test = require("node:test");
let Learning;
global.HTMLElement = class {};
global.customElements = {
  get() {},
  define(name, cls) {
    Learning = cls;
  },
};
require("../custom_components/amx_dynet/walk.js");
function context() {
  const ui = Object.create(Learning.prototype);
  ui.isConnected = true;
  ui.t = (he, en) => en;
  ui.warn = (msg) => (ui.error = msg);
  ui.paint = () => {};
  ui.get = () => ui.field;
  ui.field = {};
  ui.request = (op, params) => {
    ui.call = { op, params };
  };
  return ui;
}
const push = "PUSH [11001:1:7] - Channel 61";
const release = push.replace("PUSH", "RELEASE");
test("strip values, timestamps and unrelated messages before submission", () => {
  const ui = context();
  ui.submit(
    [
      "Line    2 2026-01-01 (10:12:12):: Input Status:Pushed [11001:1:7] - Channel 61",
      release,
      "Level From [11001:1:7] - Level 2 - Value 42",
      "String From [11001:1:7] - " + push,
      "Feedback:On [11001:1:7] - Channel 80",
      "Log :: " + push,
      push + " with extra text",
    ].join("\r\n"),
  );
  assert.deepEqual(ui.call, {
    op: "import",
    params: { text: [push, release, "Level From [11001:1:7] - Level 2"].join("\n"), omitted: 4 },
  });
});
test("never submit empty, invalid or oversize input", () => {
  for (const source of ["", "LOG " + push, "a".repeat(524289), "\0" + push]) {
    const ui = context();
    ui.submit(source);
    assert(ui.error);
    assert.equal(ui.call, undefined);
  }
});
test("read both UTF-8 and UTF-16 with BOM", async () => {
  const ui = context();
  for (const encoding of ["utf8", "utf16le"]) {
    assert.equal(await ui.decode(new Blob([Buffer.from("\ufeff" + push, encoding)])), push);
  }
  await assert.rejects(ui.decode(new Blob(["a".repeat(524289)])));
});
test("follow only appended input and stop if the selected file is replaced", async () => {
  for (const changed of [true, false]) {
    const ui = context();
    const first = push + "\n";
    const next = push.replace("61", "72");
    const handle = { getFile: async () => new Blob([changed ? next : first + next]) };
    ui.follow = { handle, first, previous: first, raw: "", since: Date.now() };
    await ui.readChanges(true);
    assert.equal(ui.follow, null);
    if (changed) {
      assert.equal(ui.call, undefined);
      assert(ui.error);
    } else assert.equal(ui.call.params.text, next);
  }
});
