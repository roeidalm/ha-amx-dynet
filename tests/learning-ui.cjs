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

const sample = require("node:fs")
  .readFileSync(require("node:path").join(__dirname, "../examples/webconsole-demo.txt"), "utf8")
  .trim();

test("WebConsole snapshots are deduplicated before stripping timestamps, preserving later actions", () => {
  const ui = context();
  const [first, up, second, up2, again, up3] = sample.split("\n");
  ui.submit([first, up, second, up2, second, up2, again, up3].join("\r\n"));
  const another = push.replace("1:7", "2:7").replace("61", "62");
  assert.deepEqual(ui.call.params, {
    text: [push, release, another, another.replace("PUSH", "RELEASE"), push, release].join("\n"),
    omitted: 2,
  });
});

test("preserve source identity and distinguish input from feedback", () => {
  const ui = context();
  const wrong = [
    "09/13/2006 16:40:44.717 CHON[11001:1:7,61]",
    "09/13/2006 16:40:44.717 PUSH[0:1:2,255]",
    "PUSH[11001:22:7,61]",
    "PUSH[11001:0:7,61]",
    "PUSH[11001:1:0,61]",
    "PUSH[11001:1:65536,61]",
    "PUSH[11001:1:7,3958]",
    "PUSH[11001:1:7,0]",
    "Line 1 (10:12:12):: PUSH[11001:1:7,61]",
    "Command: PUSH[11001:1:7,61]",
    "PUSH[11001:1:7,61] private",
    "Input Status:PUSH[11001:1:7,61]",
    "PUSH[11001:1:7,61",
    "PUSH[11001:1:7,６１]",
  ];
  ui.submit([...wrong, "RELEASE[11001:1:7,61]"].join("\n"));
  assert.equal(ui.call, undefined);
  ui.submit(
    [
      ...wrong,
      "PUSH[11001:1:7,61]",
      "1:12:12.004 push[ 11001 : 01 : 0008 , 061 ]",
      "1:12:12.004 PUSH[11001:1:8,61]",
      "1:12:12.004 PUSH[11002:1:8,61]",
    ].join("\n"),
  );
  assert.deepEqual(ui.call.params, {
    text: [push, push.replace(":7]", ":8]"), push.replace("11001:1:7", "11002:1:8")].join("\n"),
    omitted: wrong.length + 1,
  });
});

test("WebConsole preview is local, counts distinct addresses and sources and blocks empty sessions", () => {
  const ui = context();
  const input = {},
    status = {},
    submit = {};
  ui.get = (s) => (s === "#paste" ? input : s === "#input-preview" ? status : submit);
  input.value = sample + "\nPUSH[11002:2:7,62]\nCHON[11001:1:7,61]";
  ui.previewInputs();
  assert.equal(submit.disabled, false);
  assert.equal(
    status.textContent,
    "Distinct addresses · 3   /   Sources · 2   /   Rows skipped · 1",
  );
  assert.equal(ui.call, undefined);
  for (const value of [
    "",
    "RELEASE[11001:1:7,61]",
    "a".repeat(524289),
    "PUSH[11001:1:1,1]\n".repeat(24000),
  ]) {
    input.value = value;
    ui.previewInputs();
    assert.equal(submit.disabled, true);
    assert.equal(status.textContent, "");
  }
});

test("direct WebConsole keeps only its configured panel and system before upload", () => {
  const ui = context();
  ui.c = { webconsole: true, origin: "11001:7" };
  const other = "PUSH[11002:1:7,61]\nPUSH[11001:1:8,61]";
  const paste = { value: other },
    submit = {},
    preview = {};
  ui.get = (s) => (s === "#paste" ? paste : s === "#input-preview" ? preview : submit);
  ui.previewInputs();
  assert.ok(submit.disabled);
  assert.match(ui.error, /11001:7/);
  ui.submit(other);
  assert.equal(ui.call, undefined);
  paste.value += "\nPUSH[11001:1:7,61]";
  ui.previewInputs();
  assert.equal(submit.disabled, false);
  assert.match(preview.textContent, /Distinct addresses · 1/);
  ui.submit(paste.value);
  assert.deepEqual(ui.call.params, { text: push, omitted: 2 });
  delete ui.c.origin;
  delete ui.call;
  ui.submit(paste.value);
  assert.equal(ui.call, undefined);
});

function reviewDialog() {
  const ui = context();
  ui.c = { mode: "amx", webconsole: true, origin: "11001:7", expected: [] };
  const rows = [{ key: "channel 1 61", hits: 1, role: "button" }];
  ui.data = {
    source: "studio",
    origins: {
      "11002:7": { count: 2, rows: [{ key: "channel 2 90", role: "button" }] },
      "11001:7": { count: 1, rows },
    },
    events: 3,
  };
  const body = {},
    foot = {},
    stage = { checked: true };
  ui.get = (s) =>
    ({ ".body": body, ".bottom": foot, "#stage-devices": stage, "#label0": { value: "Light On" } })[
      s
    ];
  ui.root = {
    querySelectorAll: (s) => (s === ".choose:checked" ? [{ dataset: { index: 0 } }] : []),
  };
  ui.escape = String;
  ui.paint = Learning.prototype.paint;
  ui.restore = ui.updateCount = () => {};
  return { ui, body, foot, stage };
}

test("a fixed source is selected automatically and cannot be changed on save", () => {
  const { ui, body, foot } = reviewDialog();
  ui.paint();
  assert.equal(ui.origin, "11001:7");
  assert.match(body.innerHTML, /channel 1 61/);
  assert.doesNotMatch(body.innerHTML, /channel 2 90|id="origin"/);
  ui.origin = "11002:7";
  ui.handle("save");
  assert.equal(ui.call, undefined);
  assert.match(ui.error, /11001:7/);
  delete ui.data.origins["11001:7"];
  ui.paint();
  assert.match(body.innerHTML, /11001:7/);
  assert.doesNotMatch(foot.innerHTML, /data-do="save"/);
  assert.match(foot.innerHTML, /data-do="discard"/);
});

test("device drafts are optional on explicit button imports and absent for feedback", () => {
  const { ui, body, stage } = reviewDialog();
  ui.paint();
  assert.match(body.innerHTML, /id="stage-devices" checked/);
  ui.handle("save");
  assert.equal(ui.call.params.stage_devices, true);
  assert.deepEqual(ui.call.params.names, { "channel 1 61": "Light On" });
  stage.checked = false;
  ui.handle("save");
  assert.ok(!("stage_devices" in ui.call.params));
  ui.c.webconsole = false;
  ui.data.source = "live";
  ui.data.origins = { live: { count: 1, rows: [{ key: "channel 1 61", role: "indicator" }] } };
  stage.checked = true;
  ui.paint();
  assert.doesNotMatch(body.innerHTML, /stage-devices/);
  ui.handle("save");
  assert.ok(!("stage_devices" in ui.call.params));
});

test("draft cap permits retry and the save notice includes the draft count", async () => {
  const ui = context();
  ui.request = Learning.prototype.request;
  ui.c = {};
  ui.modal = { close: () => (ui.closed = true) };
  ui.panel = {
    reset() {},
    toast(text) {
      ui.notice = text;
    },
    _hass: {
      callWS: async () => {
        throw { code: "device_limit" };
      },
    },
  };
  await ui.request("save");
  assert.match(ui.error, /Nothing was saved/);
  assert.ok(!ui.closed);
  ui.panel._hass.callWS = async () => ({ saved: 4, staged: 2 });
  await ui.request("save");
  assert.match(ui.notice, /Device drafts · 2/);
  assert.ok(ui.closed);
});

test("WebConsole direct capture is opt-in and alternate import remains available", () => {
  const { ui, body, foot } = reviewDialog();
  ui.data = { source: "", active: false };
  ui.paint();
  assert.equal(ui.call, undefined);
  assert.match(body.innerHTML, /Input Channel Changes/);
  assert.match(body.innerHTML, /11001/);
  assert.match(body.innerHTML, /data-do="studio"/);
  assert.doesNotMatch(body.innerHTML, /data-do="live"/);
  assert.match(foot.innerHTML, /data-do="diagnostics"/);
  ui.inputPage = (body, foot, chooser) => {
    body.innerHTML = chooser;
  };
  ui.handle("studio");
  assert.match(body.innerHTML, /data-do="direct"/);
  ui.handle("diagnostics");
  assert.equal(ui.call, undefined);
  ui.handle("direct");
  assert.equal(ui.call, undefined);
  ui.handle("diagnostics");
  assert.equal(ui.call.op, "diagnostics");
  ui.c.webconsole = false;
  delete ui.call;
  ui.handle("diagnostics");
  assert.equal(ui.call, undefined);
});

test("capture shows baseline, presses, final poll and normal locked draft review", () => {
  const { ui, body, foot } = reviewDialog();
  const diagnostics = { phase: "starting", polls: 0, last: [], reason: "" };
  Object.assign(ui.data, { active: true, diagnostics, remaining: 1196, events: 0 });
  ui.paint();
  assert.match(body.innerHTML, /Wait before pressing/);
  assert.doesNotMatch(body.innerHTML, /Press buttons now/);
  assert.match(foot.innerHTML, /data-do="stop"/);
  ui.data.events = 1;
  Object.assign(diagnostics, { phase: "recording", polls: 2, last: ["channel 1 61"] });
  ui.paint();
  assert.match(body.innerHTML, /Press buttons now/);
  assert.match(body.innerHTML, /channel 1 61/);
  assert.match(body.innerHTML, /19:56/);
  assert.doesNotMatch(body.innerHTML, /stage-devices/);
  ui.handle("stop");
  assert.equal(ui.call.op, "stop");
  diagnostics.phase = "stopping";
  ui.paint();
  assert.match(foot.innerHTML, /data-do="stop"[^>]*disabled/);
  assert.match(body.innerHTML, /last check/);
  ui.data.active = false;
  Object.assign(diagnostics, { phase: "done", reason: "cannot_connect" });
  ui.paint();
  assert.match(body.innerHTML, /Cannot reach the controller/);
  assert.match(body.innerHTML, /id="stage-devices" checked/);
  assert.doesNotMatch(body.innerHTML, /channel 2 90/);
  ui.handle("save");
  assert.equal(ui.call.params.origin, "11001:7");
  assert.equal(ui.call.params.stage_devices, true);
});

test("empty direct captures describe the cause and reset without auto-starting", () => {
  for (const [reason, expected] of Object.entries({
    stopped: /Input Channel Changes/,
    timeout: /20-minute/,
    limit: /Session full/,
    web_auth: /permissions/,
    web_tls: /certificate/,
    invalid_response: /pasting/,
    cannot_connect: /network/,
    changed: /changed/,
    no_filter: /Enable Input Channel Changes/,
    busy: /active/,
  })) {
    const { ui, body, foot } = reviewDialog();
    Object.assign(ui.data, {
      active: false,
      events: 0,
      origins: {},
      diagnostics: { phase: "done", reason, last: [] },
    });
    ui.paint();
    assert.match(body.innerHTML, expected);
    assert.match(foot.innerHTML, /data-do="discard"/);
    assert.doesNotMatch(foot.innerHTML, /data-do="save"/);
    assert.equal(ui.call, undefined);
    ui.handle("discard");
    assert.equal(ui.call.op, "discard");
  }
});

test("a completed final poll racing a stop is reviewed without another capture", async () => {
  const ui = context();
  ui.request = Learning.prototype.request;
  ui.c = { webconsole: true };
  ui.modal = { open: true };
  ui.data = { active: true, diagnostics: { phase: "recording" } };
  const calls = [];
  ui.panel = {
    _hass: {
      async callWS({ action }) {
        calls.push(action);
        if (action === "stop") throw { code: "invalid" };
        return { active: false, diagnostics: { phase: "done", reason: "timeout" } };
      },
    },
  };
  await ui.request("stop");
  assert.deepEqual(calls, ["stop", "status"]);
  assert.equal(ui.data.diagnostics.phase, "done");
});
