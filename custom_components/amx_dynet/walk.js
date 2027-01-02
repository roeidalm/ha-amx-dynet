// AMX learning panel
// Import only panel input metadata. Raw logs, strings and level values stay out of HA.
(() => {
  const elementName = "amx-dynet-learning";
  if (customElements.get(elementName)) return;
  const MAX_BYTES = 512 * 1024;
  const prefix =
    /^Line +\d{1,10} +(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4} +)?\(\d{1,2}:\d\d:\d\d(?:[.,]\d{1,6})?(?: [AP]M)?\) *:: */i;
  const button =
    /^(?:Input +Status *: *)?(Push(?:ed)?|Released?)(?: *:)?(?: +(?:- *)?From)? *\[ *(1\d{4}) *: *(\d{1,5}) *: *(\d{1,5}) *\] *- *Channel +(\d{1,5})$/i;
  const level =
    /^Level +From *:? *\[ *(1\d{4}) *: *(\d{1,5}) *: *(\d{1,5}) *\] *- *Level +(\d{1,5})(?: +(?:- +)?Value(?: *[:=] *| +)[+-]?\d{1,10}(?:\.\d{1,10})?)?$/i;
  // WebConsole firmware v3 fig. 42 / v4 fig. 54. The first field is the
  // reporting device. A CHON or feedback row is never a push.
  const webConsole =
    /^(?:((?:\d{1,2}\/\d{1,2}\/\d{4} +)?\d{1,2}:\d{2}:\d{2}(?:\.\d{1,6})?) +)?(PUSH|RELEASE)\[ *(1\d{4}) *: *(\d{1,5}) *: *(\d{1,5}) *, *(\d{1,5}) *\]$/i;
  function inputs(raw, origin) {
    if (
      raw.length > MAX_BYTES ||
      new TextEncoder().encode(raw).length > MAX_BYTES ||
      raw.includes("\0")
    )
      throw Error("size");
    const lines = [],
      seen = new Set(),
      keys = new Set(),
      panels = new Set();
    let omitted = 0,
      mismatched = 0,
      bytes = 0;
    for (let line of raw.split(/\r\n?|\n/)) {
      line = line.trim().replaceAll("\t", " ");
      if (!line) continue;
      if (line.length > 512) {
        omitted++;
        continue;
      }
      // Match WebConsole before removing a Studio line prefix. Do not
      // recognize a partial event inside a different category of message.
      const w = webConsole.exec(line);
      const studio = line.replace(prefix, "");
      const b = w ? w.slice(1) : button.exec(studio);
      const v = !b && level.exec(studio);
      if (!b && !v) {
        omitted++;
        continue;
      }
      const [device, port, system, number] = (b ? b.slice(2) : v.slice(1)).map(Number);
      if (!port || port > 21 || !system || system > 65535 || !number || number > (b ? 3957 : 13)) {
        omitted++;
        continue;
      }
      if (origin !== undefined && device + ":" + system !== origin) {
        mismatched++;
        omitted++;
        continue;
      }
      const address = `[${device}:${port}:${system}]`;
      const action = b ? (/^p/i.test(b[1]) ? "PUSH" : "RELEASE") : "Level From";
      const row = `${action} ${address} - ${b ? "Channel" : "Level"} ${number}`;
      if (w?.[1]) {
        // Discard overlapping snapshots before dropping timestamps.
        const id = w[1] + " " + row;
        if (seen.has(id)) {
          omitted++;
          continue;
        }
        seen.add(id);
      }
      if (action !== "RELEASE") {
        keys.add(row);
        panels.add(device + ":" + system);
      }
      bytes += row.length + (lines.length ? 1 : 0);
      if (bytes > MAX_BYTES) throw Error("size");
      lines.push(row);
    }
    return { text: lines.join("\n"), omitted, mismatched, unique: keys.size, sources: panels.size };
  }
  const styles = `
    :host{display:contents}
    dialog{width:min(730px,96vw);padding:0;max-height:min(92dvh,900px);overflow:hidden}
    dialog[open]{display:flex;flex-direction:column}
    .heading,.bottom,.controls,.rail,.chooser,.totals{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
    .heading,.bottom{background:var(--paper);padding:12px 20px}
    .heading{border-bottom:1px solid var(--fine);flex-wrap:nowrap}
    .heading .glyph{background:var(--tint);color:var(--sea)}
    .heading small{overflow-wrap:anywhere}.heading h2{font-size:20px}
    .body{padding:18px 22px;overflow:auto;overscroll-behavior:contain}
    .bottom{border-top:1px solid var(--fine);justify-content:space-between}
    .bottom:empty,.error:empty{display:none}
    .bottom button,.controls button{min-height:42px}
    .chooser{display:grid;grid-template-columns:1fr 1fr;gap:4px;background:var(--surface);padding:4px;border-radius:11px;margin-bottom:17px}
    .chooser .current{background:var(--paper);color:var(--sea);box-shadow:0 1px 3px #09243717}
    p{font-size:15px;line-height:1.55}h3{font-size:18px;margin:0 0 5px}
    .how{padding:1px 12px;border-radius:10px;background:var(--surface)}
    .how ol{margin:3px 0 12px;padding-inline-start:23px;font-size:14px;line-height:1.55}
    .how li+li{margin-top:6px}
    .direct-setup{margin:14px 0;padding-inline-start:23px;font-size:15px;line-height:1.55}
    .direct-setup li+li{margin-top:9px}
    .direct-setup bdi{font-weight:600;overflow-wrap:anywhere}
    .diagnostics .rail{font-size:15px}
    .diagnostics .strip strong{display:block;line-height:1.3}
    .diagnostics .strip small{line-height:1.5}
    .diagnostics[data-phase=starting] .rail,.diagnostics[data-phase=stopping] .rail{color:#ffd58d}
    .paste-label{display:block;margin:17px 0 3px;font-weight:600}
    .readings:not(:empty){font-size:14px;border-radius:8px;font-weight:600;background:var(--tint);color:var(--sea);padding:8px 12px;margin:4px 0 9px}
    .controls{margin:12px 0 0}.controls button,.outlined{border:1px solid var(--fine)}
    .controls .primary{border-color:transparent}
    textarea{margin:4px 0;resize:vertical}
    .console{font:13px/1.55 ui-monospace,monospace;direction:ltr;white-space:pre-wrap;overflow-wrap:anywhere}
    .error{color:var(--red);background:var(--rose);font-weight:600;padding:12px 20px}
    .danger{color:var(--red)}
    .strip{padding:18px;border-radius:12px;background:#112f44;color:white}
    .strip strong{font-size:22px}.strip small{color:#c5e2ec;margin-top:5px}
    .rail{justify-content:space-between;font-weight:bold;color:#7fe8ce;gap:8px;margin-bottom:12px}
    .rail .dot{background:#7fe8ce;margin-inline-end:7px}
    .totals{color:var(--muted);font-size:14px;padding-bottom:8px}
    .totals strong{font-size:18px;color:var(--ink)}
    .log{padding:10px 0;border-top:1px solid var(--fine);display:flex;align-items:baseline;gap:10px;overflow-wrap:anywhere}
    .log code{font-size:14px;overflow-wrap:anywhere}.log b{color:var(--sea)}
    .sheet{margin-top:12px}
    .record{display:grid;grid-template-columns:24px 1fr 1.3fr;gap:8px;padding:10px 0;align-items:center;border-top:1px solid var(--fine)}
    .record small{font-size:12px}.record bdi{font:600 14px ui-monospace,monospace}
    input[type=checkbox]{width:19px;min-height:19px;margin:0;accent-color:var(--sea);cursor:pointer}
    .record input[type=text]{font-size:15px}
    .record input:disabled{opacity:.7}
    .occupied{overflow-wrap:anywhere;color:var(--muted)}
    .mini{display:flex;gap:8px;color:var(--muted);align-items:center;font-size:14px}
    .small-action{font-size:14px;color:var(--sea);padding-inline:5px}
    .summary{color:var(--muted);font-size:13px;margin:8px 0}
    .footerNote{flex:1 1 170px}.footerNote b{color:var(--ink)}
    details{margin-top:10px}summary{color:var(--sea);font-weight:600;cursor:pointer;padding-block:6px}
    .picker{width:100%;margin-block:5px 10px}
    @media(max-width:540px){
      dialog{max-height:96dvh;width:96vw}
      .body,.heading,.bottom{padding:13px}.heading .glyph{display:none}
      .heading h2{font-size:18px}.controls{gap:6px}.chooser button,.controls button,.bottom button{font-size:14px}
      .controls button,.bottom button{padding:8px 10px}
      .record{grid-template-columns:22px 1fr;gap:5px}
      .record>:last-child{grid-column:2}.record input[type=text]{font-size:16px}
      .bottom{gap:6px}.footerNote{flex-basis:130px}#count{flex-basis:100%;order:-1}
      .summary{font-size:13px}.totals strong{font-size:16px}
    }

    .agenda textarea{font:inherit;line-height:1.7}
    .agenda .summary{margin:0 0 14px}
    .agenda label{font-weight:600}
    .stage{padding:clamp(16px,4vw,26px);color:#fff;background:#112f44;border-radius:13px;--cue:#ffd58d}
    .stage[data-phase=press]{--cue:#7fe8ce}
    .stage .prompt{color:var(--cue);font-size:19px;font-weight:700}
    .stage .counter{font-weight:500;color:#cee1ed}
    .stage .rail{gap:5px}
    .readout{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 0 20px;min-height:117px}
    .readout strong{font-size:clamp(24px,4.5vw,36px);line-height:1.25;overflow-wrap:anywhere}
    .readout time{display:grid;place-content:center;flex:0 0 auto;width:73px;aspect-ratio:1;border-radius:50%;border:4px solid var(--cue);font-weight:650;font-size:32px;color:var(--cue)}
    .stage .upnext{border-top:1px solid #436075;padding-block-start:13px;color:#daeaf2;overflow-wrap:anywhere}
    .progressNote{display:flex;gap:8px;align-items:center;color:var(--muted);margin:14px 0 2px;min-height:28px}
    .progressNote bdi{overflow-wrap:anywhere}
    .outcome{margin:12px 0 8px;border-block:1px solid var(--fine)}
    .outcome li{display:grid;grid-template-columns:1.15fr 1fr;gap:8px;padding:9px 0;overflow-wrap:anywhere;align-items:baseline}
    .outcome li+li{border-top:1px solid var(--fine)}
    .outcome ol{padding:0;margin:0}
    .outcome .pass{color:var(--sea);font-weight:600}
    .outcome span small{font-size:12px;text-align:match-parent;direction:inherit;unicode-bidi:plaintext}
    .guide-note{color:var(--muted);margin-block:6px 14px}
    .upgrade{font-size:13px;color:var(--sea)}
    .record .upgrade input{margin-inline-end:6px;vertical-align:middle}
    .body .checklist{margin:14px 0;font-size:14px}
    .device-drafts{margin-block:10px;padding:12px;border-radius:10px;background:var(--surface)}
    .device-drafts label{font-weight:600;color:var(--ink)}
    .device-drafts input{flex:none}
    .device-drafts small{margin-block-start:6px;line-height:1.5}
    .pendingList{max-height:180px;overflow:auto}
    .body .summary code{font-size:inherit}
    @media(max-width:540px){
      .readout time{width:58px;font-size:26px;border-width:3px}
      .stage .prompt{font-size:17px}
      .stage .counter{font-size:14px}
      .readout strong{font-size:24px}
      .agenda textarea{font-size:16px}
    }
  `;
  class Learning extends HTMLElement {
    constructor() {
      super();
      this.root = this.attachShadow({ mode: "open" });
      this.get = (s) => this.root.querySelector(s);
    }
    open(panel, helpers) {
      this.panel = panel;
      this.c = panel.current;
      this.t = panel.t.bind(panel);
      this.dir = panel.dir;
      this.toggleAttribute("dark", panel.hasAttribute("dark"));
      Object.assign(this, helpers);
      const { t, escape, icon } = this;
      const title = panel.entries.find((e) => e.id === this.c.entry_id)?.title || this.c.mode;
      this.root.innerHTML = `<style>${helpers.css}${styles}</style><dialog aria-labelledby="learning-title">
        <div class="heading"><span class="glyph">${icon("signal")}</span><div class="space"><h2 id="learning-title">${t("לימוד רציף", "Learn a sequence")}</h2><small><bdi>${escape(title)}</bdi></small></div>
        <button type="button" data-do="close" aria-label="${t("סגירה", "Close")}">${icon("close")}</button></div>
        <div class="body"><p>${t("בודק חיבור…", "Checking connection…")}</p></div>
        <div class="error" role="alert"></div><div class="bottom"></div>
        </dialog>`;
      this.modal = this.get("dialog");
      this.root.addEventListener("click", (e) => {
        const op = e.target.closest("button")?.dataset.do;
        if (op) this.handle(op);
      });
      this.root.addEventListener("change", ({ target }) => {
        if (target.id === "origin") {
          this.remember();
          this.origin = target.value;
          this.paint();
        } else if (target.id === "file" && target.files[0]) this.readFile(target);
        else if (target.id === "all") {
          this.root.querySelectorAll(".choose").forEach((box) => (box.checked = target.checked));
          this.updateCount();
        } else if (target.matches(".choose,.offer,#checklist")) this.updateCount();
      });
      this.modal.oncancel = (e) => {
        e.preventDefault();
        this.handle("close");
      };
      this.modal.showModal();
      this.request("status");
      return new Promise((resolve) => {
        this.modal.onclose = () => {
          clearTimeout(this.timer);
          this.remove();
          resolve();
        };
      });
    }
    disconnectedCallback() {
      clearInterval(this.tick);
      clearTimeout(this.timer);
      if (this.modal?.open) this.modal.close();
    }
    warn(s = "") {
      this.get(".error").textContent = s;
    }
    async request(action, extra = {}) {
      if (this.busy) return;
      const { t, c } = this;
      this.busy = true;
      this.warn();
      clearTimeout(this.timer);
      const { revision, entry_id } = c;
      try {
        const sent = performance.now();
        const reply = await this.panel._hass.callWS({
          type: "amx_dynet/learn",
          entry_id,
          revision,
          action,
          ...(this.data ? { ticket: this.data.ticket } : {}),
          ...extra,
        });
        if (!this.isConnected) return;
        if (action === "save") {
          this.panel.learnDrafts?.delete(this.c.entry_id);
          this.panel.reset(reply.saved ? "map" : "expected");
          let notice = reply.saved
            ? t("נשמרו לקריאה בלבד", "Saved read-only") + " · " + reply.saved
            : t("רשימת האייפד נשמרה", "iPad checklist saved");
          if (reply.staged !== undefined)
            notice += "   /   " + t("טיוטות מכשירים", "Device drafts") + " · " + reply.staged;
          this.panel.toast(notice);
          this.modal.close();
          return;
        }
        this.elapsed = performance.now() - sent;
        this.data = reply;
        this.panel.learnDrafts ??= new Map();
        const drafts = this.panel.learnDrafts.get(this.c.entry_id);
        if (!drafts || drafts.ticket !== reply.ticket) {
          this.panel.learnDrafts.set(this.c.entry_id, { ticket: reply.ticket, items: new Map() });
        }
        if (action === "discard") {
          this.origin = undefined;
        }
        this.paint();
        if (reply.active) {
          const guided = !!reply.guide;
          const delay = guided
            ? Math.min(700, Math.max(120, reply.guide.remaining_ms - this.elapsed / 2 + 25))
            : 1100;
          this.timer = setTimeout(() => this.request(guided ? "pulse" : "status"), delay);
        }
      } catch (error) {
        if (error.code === "stale") {
          clearInterval(this.tick);
          if (this.get(".sheet")) {
            this.remember();
            this.stale = true;
            this.root
              .querySelectorAll("button:not([data-do=close]),input,select,textarea")
              .forEach((field) => (field.disabled = true));
            this.warn(
              t(
                "הנתונים השתנו. העתיקו שמות חשובים לפני סגירה. פתחו שוב כדי לבדוק את הסבב.",
                "Data changed. Copy important names before closing. Reopen to review the current session.",
              ),
            );
            return;
          }
          this.get(".body").textContent = t(
            "החיבור או הסבב השתנו. סגרו את החלון ופתחו אותו שוב.",
            "The connection or session changed. Close and reopen this view.",
          );
          this.get(".bottom").innerHTML = "";
          this.data = null;
        } else if (action === "stop" && this.data?.diagnostics && error.code === "invalid") {
          // The last poll can finish between drawing the stop button and a click.
          this.queued = "status";
        } else if (action === "diagnostics" && this.diagnosticsMessage(error.code)) {
          this.warn(this.diagnosticsMessage(error.code));
        } else if (error.code === "no_events") {
          this.warn(
            t(
              "לא נמצאו לחיצות או ערכי קלט נתמכים. בדקו את סוג האירוע ואת גודל הקובץ.",
              "No supported input events. Check the format and file size.",
            ),
          );
        } else if (error.code === "device_limit") {
          this.warn(
            t(
              "אין מקום לכל הטיוטות. לא נשמר דבר. בחרו פחות כפתורים או בטלו את הכנת הטיוטות ונסו שוב.",
              "Too many device drafts. Nothing was saved. Select fewer buttons or uncheck device drafts and try again.",
            ),
          );
        } else if (error.code === "invalid") {
          this.warn(
            t(
              "בדקו את המצב, מספר הכתובות והשמות. אין להזין פרטי גישה.",
              "Check the session, selection size and names. Do not include credentials.",
            ),
          );
        } else {
          this.warn(
            t(
              "אין כרגע תשובה מ־HA. סגרו ופתחו שוב לבדיקת הסבב.",
              "HA did not respond. Reopen to check the session.",
            ),
          );
        }
      } finally {
        this.busy = false;
        const next = this.queued;
        this.queued = "";
        if (
          next &&
          this.data?.active &&
          this.modal.open &&
          !(next === "stop" && this.data.diagnostics?.phase === "stopping")
        )
          this.request(next);
      }
    }
    async decode(file) {
      if (file.size > MAX_BYTES) throw Error();
      const bytes = new Uint8Array(await file.arrayBuffer());
      const utf =
        bytes[0] === 255 && bytes[1] === 254
          ? "utf-16le"
          : bytes[0] === 254 && bytes[1] === 255
            ? "utf-16be"
            : "utf-8";
      const text = new TextDecoder(utf).decode(bytes);
      if (text.includes("\0") || new TextEncoder().encode(text).length > MAX_BYTES) throw Error();
      return text;
    }
    async readFile(field) {
      const file = field.files[0];
      field.value = "";
      try {
        const text = await this.decode(file);
        if (field.isConnected) this.submit(text);
      } catch {
        this.fileError();
      }
    }
    fileError() {
      this.warn(
        this.t(
          "בחרו קובץ טקסט עד 512 KiB. אפשר לחלק את הרשימה לסבבים.",
          "Use a text file up to 512 KiB or split it into smaller sessions.",
        ),
      );
    }
    requiredOrigin() {
      // A direct WebConsole entry is scoped to one panel and system.
      return this.c?.webconsole ? this.c.origin || "" : undefined;
    }
    wrongOrigin() {
      const origin = this.requiredOrigin();
      return origin
        ? this.t(
            "לא נמצאה לחיצה לפאנל ולמערכת שהוגדרו. בדקו את מספרי הפאנל והמערכת",
            "No matching inputs. Check the configured panel and system",
          ) +
            " · " +
            origin
        : this.t(
            "בדקו את מספרי הפאנל והמערכת בהגדרות החיבור.",
            "Check the panel and system in connection settings.",
          );
    }
    submit(raw) {
      try {
        const { text, omitted, unique, mismatched } = inputs(raw, this.requiredOrigin());
        if (!unique) {
          if (mismatched) return this.warn(this.wrongOrigin());
          this.warn(
            this.t(
              "לא זוהו אירועי קלט. בדקו את הדוגמה.",
              "No supported inputs. Check the example.",
            ),
          );
          return;
        }

        this.request("import", { text, omitted });
      } catch {
        this.fileError();
      }
    }

    btn(id, label, style = "", disabled = false) {
      return `<button type="button" data-do="${id}" class="${style}" ${disabled ? "disabled" : ""}>${label}</button>`;
    }

    showAgenda() {
      const { t, escape } = this;
      const demo = this.c.mode === "demo";
      let pending = this.c.expected.filter((x) => !x.key).map((x) => x.name);
      if (demo && !pending.length)
        pending = t(
          ["אור בסלון", "טמפרטורה במטבח", "דימר בסלון"],
          ["Living room light", "Kitchen temperature", "Living room dimmer"],
        );
      const names = this.guideDraft ?? pending.join("\n");
      this.get(".body").innerHTML = `<section class="agenda">
        <h3>${t("לימוד לפי שמות", "Learn by name")}</h3>
        <p>${t("בכל שלב יופיע שם של פעולה. לחצו פעם אחת בתוך ארבע שניות והמתינו לשם הבא. אם אין משוב, השם יישאר לבירור.", "Each step shows one action. Press once within four seconds, then wait for the next name. Missing reports stay unresolved.")}</p>
        <label for="agenda">${t("שם אחד בכל שורה", "One name per line")}</label>
        <textarea id="agenda" rows="5" dir="auto" spellcheck="false" placeholder="${t("תאורת סלון&#10;תריס מטבח", "Living room light&#10;Kitchen blind")}">${escape(names)}</textarea>
        <small class="summary">${t("עד 120 שמות שונים, עד 75 תווים לשם. הוסיפו שם חדר כדי להבדיל בין פעולות זהות.", "Up to 120 distinct names of 75 characters each. Include room names to distinguish duplicates.")}</small>
        <small>${demo ? t("הדגמה בלבד. לחצו על דימוי משוב בזמן שמוצגת הפעולה.", "Demo only. Select Sample report while each action is shown.") : t("בחרו רק פעולות שבטוח להפעיל בבית. הסבב אוסף משוב בלבד. השאירו את המסך פתוח בזמן הבדיקה.", "Use only safe actions. HA collects feedback only. Keep this view open throughout the test.")}</small>
      </section>`;
      this.get(".bottom").innerHTML =
        this.btn("back", t("חזרה", "Back")) +
        `<small id="duration" class="footerNote"></small>` +
        this.btn("begin", t("התחלת סבב", "Begin"), "primary");
      const textarea = this.get("#agenda");
      textarea.oninput = () => {
        this.warn();
        this.guideDraft = textarea.value;
        const n = this.agendaNames().length;
        this.get("#duration").textContent = n
          ? t("משך משוער", "Duration") +
            " · " +
            Math.floor((n * 6 + 3) / 60) +
            ":" +
            String((n * 6 + 3) % 60).padStart(2, "0")
          : "";
        this.get('[data-do="begin"]').disabled = n === 0 || n > 120;
      };
      textarea.oninput();
    }
    agendaNames() {
      return this.get("#agenda")
        .value.split(/\r?\n/)
        .map((x) => x.trim())
        .filter(Boolean);
    }
    showStep() {
      const { t, data: d, escape } = this,
        g = d.guide;
      const slot = g.current || g.slots[g.index];
      const current = g.labels[g.index];
      const upcoming = g.labels[g.index + 1];
      const demo = this.c.mode === "demo";
      const key = g.index + "-" + g.phase;
      const intro = g.phase === "intro",
        press = g.phase === "press";
      const remaining = Math.max(0, g.remaining_ms - this.elapsed);
      const instruction = intro
        ? t("התכוננו", "Get ready")
        : press
          ? t("לחצו עכשיו", "Press now")
          : t("המתינו", "Wait");
      if (this.get(".stage")?.dataset.slot !== key) {
        this.get(".body").innerHTML =
          `<section class="stage" data-slot="${key}" data-phase="${g.phase}">
          <div class="rail"><span class="prompt">${instruction}</span><span class="counter">${g.index + 1} ${t("מתוך", "of")} ${g.labels.length}</span></div>
          <div class="readout"><strong role="status"><bdi>${escape(current)}</bdi></strong><time dir="ltr"></time></div>
          <div class="upnext">${upcoming ? t("הבא בתור", "Next") + " · <bdi>" + escape(upcoming) + "</bdi>" : t("פעולה אחרונה בסבב", "Last action in this session")}</div></section>
          <div class="progressNote"></div>`;
        this.get(".body").scrollTop = 0;
      }
      if (!this.get('[data-do="stop"]')) {
        this.get(".bottom").innerHTML =
          `<small class="footerNote">${t("הסבב יסתיים אוטומטית", "The session ends automatically")}</small>` +
          (demo ? this.btn("sample", t("דימוי משוב", "Sample report"), "outlined") : "") +
          this.btn("stop", t("סיום מוקדם", "Finish early"), "primary");
      }
      const info = this.get(".progressNote");
      info.textContent = intro
        ? t("אל תלחצו עדיין. ממתינים לתחילת הסבב.", "Wait for the start signal.")
        : slot.keys.length === 0
          ? t("טרם התקבל משוב בשלב הזה", "No report in this step yet")
          : slot.keys.length === 1
            ? t("התקבל משוב", "Report received") + " · " + slot.keys[0]
            : t("התקבלו כמה משובים, נדרשת בדיקה", "Multiple signals received. Review needed.");
      const prompt = this.get(".prompt"),
        timer = this.get("time"),
        sample = this.get('[data-do="sample"]');
      const deadline = performance.now() + remaining;
      clearInterval(this.tick);
      const tick = () => {
        const left = Math.max(0, deadline - performance.now());
        timer.textContent = left ? String(Math.ceil(left / 1000)) : "–";
        if (sample) sample.disabled = !press || !left;
        prompt.textContent = left ? instruction : t("המתינו", "Wait");
        if (!left) clearInterval(this.tick);
      };
      this.tick = setInterval(tick, 100);
      tick();
    }
    guideResults(g) {
      if (!g) return "";
      const { t, escape } = this;
      const states = {
        unique: t("הצעה לפי תזמון", "Possible match"),
        missing: t("אין משוב", "No report"),
        shared: t("כתובת משותפת", "Shared address"),
        multiple: t("כמה כתובות", "Multiple addresses"),
        uncertain: t("ללא שינוי", "Unchanged"),
        incomplete: t("לא הושלם", "Incomplete"),
      };
      const unresolved = g.slots.filter((x) => !x.key);
      return `<section class="outcome">
        <details ${g.slots.length <= 5 ? "open" : ""}><summary>${t("הצעות לשמות", "Name suggestions")} · ${g.slots.length - unresolved.length} ${t("מתוך", "of")} ${g.slots.length}</summary>
        <ol>${g.slots.map((slot, i) => `<li><bdi>${i + 1}. ${escape(slot.name)}</bdi><span class="${slot.key ? "pass" : ""}">${states[slot.status] || states.incomplete}<small dir="ltr">${escape(slot.keys.slice(0, 3).join(", "))}${slot.keys.length > 3 ? " …" : ""}</small></span></li>`).join("")}</ol></details>
        <small class="guide-note">${t("בדקו את השמות לפני השמירה. משוב מאוחר או פעילות אחרת בבית עלולים להטעות.", "Check each suggestion before saving. Late reports or other activity can cause false matches.")} ${g.ignored ? t("אירועי רקע", "Background events") + " · " + g.ignored : ""}</small>
        ${unresolved.length ? `<details><summary>${t("שמות לסבב נוסף", "Names to retry")} (${unresolved.length})</summary><textarea readonly rows="3" dir="auto" aria-label="${t("שמות לבירור", "Unresolved names")}">${escape(unresolved.map((x) => x.name).join("\n"))}</textarea></details>` : ""}
      </section>`;
    }

    directPage(body, foot, chooser) {
      const { t, escape } = this;
      const [device, system] = this.requiredOrigin().split(":");
      body.innerHTML =
        chooser +
        `
        <h3>${t("לימוד כפתורים מהאייפד", "Learn buttons from the iPad")}</h3>
        <div class="readings">${t("פאנל", "Panel")} ${escape(device || "—")} · ${t("מערכת", "System")} ${escape(system || "—")}</div>
        <ol class="direct-setup">
          <li>${t("ב־WebConsole פתחו", "In WebConsole, open")} <bdi dir="ltr">System → Manage System → Diagnostics → Edit</bdi>.</li>
          <li>${t("רשמו את ההגדרות הקודמות. בחרו את הפאנל והמערכת שלמעלה, פורט 0 לכל פורטי האייפד. סמנו רק", "Note the previous settings. Select the panel and system above, using port 0 for all iPad ports. Enable only")} <bdi dir="ltr">Input Channel Changes</bdi> ${t("ולחצו", "and click")} <bdi dir="ltr">Update</bdi>.</li>
          <li>${t("צאו מדף Diagnostics כדי שלא יקרא את הלחיצות במקביל. התחילו כאן והמתינו להודעה ״אפשר ללחוץ עכשיו״.", "Leave the Diagnostics page so it does not read the same events. Start here and wait for “Press buttons now”.")}</li>
        </ol>
        <p>${t("הלחיצות באייפד מפעילות את הבית. בחרו רק פעולות מוכרות ובטוחות. בזמן הלימוד HA קורא את האירועים בלי לשלוח פקודות או לשנות הגדרות בבקר.", "iPad presses operate the home. Use only familiar, safe actions. During learning HA reads events without sending commands or changing controller settings.")}</p>
        <small>${t("הלימוד נמשך עד 20 דקות גם אם תסגרו את החלון. בסיום החזירו את ההגדרות הקודמות בבקר.", "Learning continues for up to 20 minutes even if you close this view. Restore the previous controller settings when finished.")}</small>`;
      foot.innerHTML =
        `<small class="footerNote">${t("בדיקה כל 5 שניות. אירועים קודמים לא ייכללו.", "Checks every 5 seconds. Earlier events are excluded.")}</small>` +
        this.btn("diagnostics", t("התחלת לימוד", "Start capture"), "primary", !device || !system);
    }

    diagnosticsMessage(reason) {
      const { t } = this;
      const messages = {
        timeout: t("חלפו 20 דקות והלימוד הסתיים.", "Learning reached the 20-minute limit."),
        limit: t("הסבב התמלא. המשיכו בסבב חדש.", "Session full. Continue in a new session."),
        web_auth: t(
          "אין גישה ל־Diagnostics. בדקו את הרשאות החשבון בבקר.",
          "Check the controller account’s Diagnostics permissions.",
        ),
        web_tls: t(
          "החיבור המאובטח נכשל. בדקו את כתובת הבקר ואת התעודה.",
          "Secure connection failed. Check the controller address and certificate.",
        ),
        invalid_response: t(
          "תשובת הבקר לא זוהתה. אפשר לנסות הדבקה ידנית.",
          "Unexpected controller response. Try pasting the events instead.",
        ),
        cannot_connect: t(
          "אין חיבור לבקר. בדקו את הכתובת ואת הרשת המקומית.",
          "Cannot reach the controller. Check its address and the local network.",
        ),
        changed: t(
          "החיבור או המיפוי השתנו. בדקו את ההגדרות לפני סבב נוסף.",
          "Connection or mapping changed. Check settings before another session.",
        ),
        no_filter: t(
          "ב־Diagnostics סמנו Input Channel Changes עבור פאנל האייפד ולחצו Update. צאו מהדף לפני ניסיון נוסף.",
          "Enable Input Channel Changes for the iPad in Diagnostics. Click Update and leave that page before retrying.",
        ),
        busy: t(
          "איסוף אחר כבר פעיל. סיימו אותו ונסו שוב.",
          "Another capture is active. Finish it before retrying.",
        ),
      };
      return Object.hasOwn(messages, reason) ? messages[reason] : "";
    }

    directProgress(body, foot) {
      const { data: d, t, escape } = this;
      const { phase, last, polls } = d.diagnostics;
      const seconds = Math.max(0, Math.ceil(d.remaining));
      const waiting = phase === "starting",
        stopping = phase === "stopping";
      const count = d.origins[this.requiredOrigin()]?.rows.length || 0;
      const title = waiting
        ? t("המתינו לפני הלחיצה", "Wait before pressing")
        : stopping
          ? t("מסיימים את האיסוף", "Finishing capture")
          : t("אפשר ללחוץ עכשיו", "Press buttons now");
      const tip = waiting
        ? t(
            "HA קורא את הרשומות הקודמות כדי להשאיר אותן מחוץ לסבב.",
            "HA is reading earlier events to exclude them from this session.",
          )
        : stopping
          ? t(
              "ממתינים לבדיקה האחרונה. אין צורך בלחיצות נוספות.",
              "Waiting for the last check. No further presses are needed.",
            )
          : t(
              "לחצו פעם אחת על כל כפתור מוכר ובטוח באייפד. הלחיצות מפעילות את הבית. המתינו לעדכון המונה אחרי הלחיצה האחרונה.",
              "Press each familiar, safe iPad button once. The presses operate the home. Wait for the count to update after the last press.",
            );
      body.innerHTML = `<section class="diagnostics" data-phase="${escape(phase)}">
        <div class="strip"><div class="rail"><span>${t("לימוד ישיר", "Direct capture")}</span><bdi dir="ltr">${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}</bdi></div>
        <strong role="status">${title}</strong>
        <small>${t("לחיצות", "Presses")} ${d.events} · ${t("כתובות שונות", "Distinct addresses")} ${count} · ${t("בדיקות", "Checks")} ${polls}</small></div>
        <p>${tip}</p>
        ${!d.events && polls >= 4 && !stopping ? `<p class="guide-note">${t("כבר לחצתם והמונה נשאר על אפס? בדקו ש־Input Channel Changes פעיל למספר האייפד ושדף Diagnostics סגור.", "Already pressed a button? Check Input Channel Changes for this iPad and close the Diagnostics page.")}</p>` : ""}
        ${
          last.length
            ? `<small>${t("לחיצות אחרונות", "Recent presses")}</small>${last
                .slice(-3)
                .map((key) => `<div class="log"><code dir="ltr">${escape(key)}</code></div>`)
                .join("")}`
            : ""
        }
        <small>${t("HA בודק כל 5 שניות. השאירו את דף Diagnostics סגור.", "HA checks every 5 seconds. Keep the Diagnostics page closed.")}</small>
      </section>`;
      if (this.get('[data-do="stop"]')?.disabled !== stopping) {
        foot.innerHTML =
          `<small class="footerNote">${t("הלימוד ממשיך גם אם סוגרים את החלון.", "Closing this view keeps learning active.")}</small>` +
          this.btn(
            "stop",
            stopping ? t("מסיימים…", "Finishing…") : t("סיום ובדיקה", "Stop and review"),
            "primary",
            stopping,
          );
      }
    }

    inputPage(body, foot, chooser) {
      const { t } = this;
      const btn = this.btn.bind(this);
      body.innerHTML =
        chooser +
        `
        <h3>${t("לימוד דרך WebConsole", "Learn from WebConsole")}</h3>
        ${
          this.c.webconsole
            ? `<div class="readings">${t("פאנל ומערכת לחיבור הזה", "Panel and system for this connection")} · <bdi dir="ltr">${this.escape(this.requiredOrigin() || "—")}</bdi></div>
        <small>${t("אפשר להדביק שורות קיימות או לבחור קובץ טקסט.", "Paste existing rows or choose a text file.")}</small>`
            : ""
        }
        <p>${t("פתחו את Diagnostics בבקר ובחרו את האייפד. לחצו פעם אחת על כל כפתור מוכר ובטוח בחדר. הלחיצות מפעילות את הבית.", "Open controller Diagnostics and select the iPad. Press each familiar, safe button in the room once. These presses operate the home.")}</p>
        <details class="how"><summary>${t("איפה רואים את הלחיצות?", "Where do I see the presses?")}</summary>
        <ol>
          <li>${t("בכניסה מורשית לבקר פתחו", "Sign in to the controller and open")} <bdi dir="ltr">System → Manage System → Diagnostics → Edit</bdi>.</li>
          <li>${t("רשמו את הבחירות הקיימות. בחרו את מספר המערכת ואת מספר האייפד בפועל. פורט 0 כולל את כל הפורטים באייפד.", "Note the existing settings. Enter the actual system number and iPad device ID. Port 0 covers all ports on that iPad.")}</li>
          <li>${t("סמנו רק Input Channel Changes ולחצו Update. נסו כפתור אחד ובדקו שהופיעה שורת PUSH עם מספר האייפד.", "Select only Input Channel Changes and click Update. Try one button and check for PUSH with the iPad ID.")}</li>
          <li>${t("המתינו לרענון אחרי הלחיצה האחרונה. העתיקו רק את שורות הסבב והחזירו את ההגדרות הקודמות בבקר.", "Wait for a refresh after the last press. Copy only this session’s rows and restore the controller’s previous settings.")}</li>
        </ol></details>
        <label for="paste" class="paste-label">${t("הדביקו כאן את שורות הסבב מ־Incoming Messages", "Paste this session’s Incoming Messages rows")}</label>
        <textarea id="paste" rows="4" class="console" spellcheck="false" autocomplete="off" autocapitalize="off" dir="ltr" placeholder="09/13/2006 16:40:44.717 PUSH[11001:1:7,61]&#10;09/13/2006 16:40:44.815 RELEASE[11001:1:7,61]"></textarea>
        <div class="readings" aria-live="polite" id="input-preview"></div>
        <small>${t("אפשר להדביק כמה מקטעים ברצף עד 512 KiB. הדביקו רק אירועי קלט, בלי פרטי גישה.", "Paste one or more blocks in sequence, up to 512 KiB. Use only input events and exclude credentials.")}</small>
        <input hidden type="file" id="file" accept=".txt,.log,text/plain">
        <div class="controls">${btn("file", t("בחירת קובץ", "Choose file"))}${window.isSecureContext && typeof window.showOpenFilePicker === "function" ? btn("follow", t("מעקב אחר קובץ מתעדכן", "Follow a growing file")) : ""}</div>
        <details><summary>${t("ייבוא מ־NetLinx Studio או Diagnostics", "Using NetLinx Studio or Diagnostics")}</summary>
        <p>${t("פתחו Notifications עבור מערכת ופאנל האייפד בלבד בחיבור מורשה. אפשר להדביק גם שורות מהצורה", "In an authorized session, enable input Notifications for the iPad’s system and device only. You can also paste lines such as")} <bdi dir="ltr">PUSH [11001:1:7] - Channel 61</bdi>.</p>
        <p>${t("אם התוכנה מוסיפה שורות לקובץ, בחרו אותו למעקב לפני הלחיצות. המעקב קורא רק את התוספות כל עוד החלון פתוח. אפשר גם להדביק בסוף.", "If the program appends notifications to a file, follow it before pressing any buttons. Only new lines are used while this view is open. You can also paste at the end.")}</p></details>`;
      foot.innerHTML = `<small class="footerNote">${t("הזיהוי מכין הצעות ללא הפעלת מכשירים.", "Review proposals without sending commands.")}</small>${btn("parse", t("זיהוי לחיצות", "Find inputs"), "primary", true)}`;
      const field = this.get("#paste");
      field.oninput = () => this.previewInputs();
      field.onpaste = (event) => {
        // Pasting successive snapshots at the end must not merge two lines.
        const at = field.selectionStart;
        const block = event.clipboardData?.getData("text/plain");
        if (
          !block ||
          !at ||
          at !== field.value.length ||
          field.value.endsWith("\n") ||
          /^[\r\n]/.test(block)
        )
          return;
        event.preventDefault();
        if (block.length + at + 1 > MAX_BYTES) return this.fileError();
        field.setRangeText("\n" + block, at, at, "end");
        this.previewInputs();
      };
    }
    previewInputs() {
      const { t } = this;
      const preview = this.get("#input-preview");
      const value = this.get("#paste").value;
      const parse = this.get('[data-do="parse"]');
      this.warn();
      preview.textContent = "";
      parse.disabled = true;
      if (!value.trim()) return;
      try {
        const { unique, sources, omitted, mismatched } = inputs(value, this.requiredOrigin());
        if (!unique) {
          if (mismatched) return this.warn(this.wrongOrigin());
          this.warn(
            t(
              "לא זוהתה לחיצה. בדקו שמופיעות שורות PUSH מלאות עם מספר האייפד.",
              "No inputs found. Check for complete PUSH rows with the iPad device ID.",
            ),
          );
          return;
        }
        parse.disabled = false;
        const details = [t("כתובות שונות", "Distinct addresses") + " · " + unique];
        if (sources > 1) details.push(t("מקורות", "Sources") + " · " + sources);
        if (omitted) details.push(t("שורות שדולגו", "Rows skipped") + " · " + omitted);
        preview.textContent = details.join("   /   ");
      } catch {
        this.fileError();
      }
    }

    paint() {
      const { data: d, t, escape } = this;
      const btn = this.btn.bind(this);
      const body = this.get(".body"),
        foot = this.get(".bottom");
      const demo = this.c.mode === "demo",
        amx = this.c.mode === "amx";
      if (!d.active) clearInterval(this.tick);
      if (!d.source) {
        this.method ??= this.c.webconsole ? "direct" : amx ? "studio" : "live";
        const studio = this.method === "studio";
        if (this.c.webconsole) {
          const tabs = `<div class="chooser">${btn("direct", t("לימוד ישיר", "Direct capture"), studio ? "" : "current")}${btn("studio", t("הדבקה או קובץ", "Paste or file"), studio ? "current" : "")}</div>`;
          if (studio) return this.inputPage(body, foot, tabs);
          return this.directPage(body, foot, tabs);
        }
        const chooser = amx
          ? `<div class="chooser">${btn("studio", t("לחיצות מהאייפד", "iPad buttons"), studio ? "current" : "")}${btn("live", t("משוב חי", "Live feedback"), studio ? "" : "current")}</div>`
          : "";
        if (studio) {
          this.inputPage(body, foot, chooser);
        } else {
          body.innerHTML =
            chooser +
            `<h3>${t("סבב אחד לכל החדר", "One pass through the room")}</h3>
          <p>${t("בחרו לימוד לפי שמות כדי לקבל הנחיות לפי רשימת האייפד. בסבב חופשי לחצו על פעולה מוכרת אחת בכל פעם במרווח של כשתי שניות.", "Learn by name follows your iPad checklist. For a free session, use one known action at a time about two seconds apart.")}</p>
          <div class="strip"><strong>${t("חיווי בלבד", "Feedback only")}</strong><small>${t("נקלט רק מה שמגיע לחיבור הזה. משוב אינו מוכיח מה הייתה כתובת הלחיצה. גם פעולות אחרות בבית עשויות להופיע.", "Only reports delivered to this connection appear. A report cannot prove which button was pressed. Other activity may appear.")}</small></div>
          ${demo ? `<p>${t("בהדגמה תוכלו לדמות משוב בלחיצה. אין חיבור לבית.", "Use the sample button to simulate reports. No home connection.")}</p>` : ""}
          ${!d.available ? `<p>${amx ? t("נדרש חיבור פעיל עם מספר פאנל נפרד שהוקצה ל־HA. אפשר לייבא לחיצות גם בלי חיבור.", "Use an active connection with an ID assigned to HA, or import button presses offline.") : t("נדרש חיבור ישיר פעיל לשער DyNet.", "An active direct DyNet connection is required.")}</p>` : ""}`;
          foot.innerHTML = `<small class="footerNote">${t("עד 20 דקות או 4,096 אירועים", "Up to 20 minutes or 4,096 events")}</small>${btn("start", t("סבב חופשי", "Free session"), "outlined", !d.available)}${btn("agenda", t("לימוד לפי שמות", "Learn by name"), "primary", !d.available)}`;
        }
        return;
      }
      let captureNote = "";
      if (d.diagnostics) {
        this.method = "direct";
        if (d.active) return this.directProgress(body, foot);
        const message = this.diagnosticsMessage(d.diagnostics.reason);
        captureNote = `${message ? `<p class="danger" role="alert">${message}</p>` : ""}
          <small class="guide-note">${t("בסיום הלימוד החזירו את הגדרות Diagnostics הקודמות בבקר.", "When done learning, restore the controller’s previous Diagnostics settings.")}</small>`;
        if (!d.events) {
          this.rows = [];
          this.origin = undefined;
          body.innerHTML = `<h3>${t("לא נקלטו לחיצות מהאייפד", "No iPad presses received")}</h3>
            ${message ? "" : `<p>${t("בדקו את מספרי הפאנל והמערכת ואת בחירת Input Channel Changes. צאו מדף Diagnostics לפני ניסיון נוסף.", "Check the panel, system and Input Channel Changes setting. Leave the Diagnostics page before another attempt.")}</p>`}
            ${captureNote}`;
          foot.innerHTML =
            btn("close", t("סגירה", "Close")) +
            btn("discard", t("חזרה לבחירת השיטה", "Back to methods"), "primary");
          return;
        }
      }
      if (d.active && d.guide) return this.showStep();
      if (d.active) {
        const m = Math.floor(d.remaining / 60),
          s = String(d.remaining % 60).padStart(2, "0");
        const count = d.origins.live.count;
        const latest = d.recent.at(-1);
        const headline = latest
          ? `<bdi>${escape(latest[0])}</bdi>${latest.length > 1 ? " +" + (latest.length - 1) : ""}`
          : t("ממתין למשוב הראשון", "Waiting for the first report");
        const track = `<div class="strip"><div class="rail"><span><i class="dot"></i>${t("אוסף משובים", "Collecting feedback")}</span><bdi>${m}:${s}</bdi></div>
        <strong>${headline}</strong>
        <small>${t("אירועים", "Events")} ${d.events} · ${t("כתובות שונות", "Distinct addresses")} ${d.origins.live.rows.length}</small></div>
        <p>${t("המתינו כשתי שניות בין לחיצות. אם המספר לא משתנה, ייתכן שהבקר אינו שולח משוב לפאנל הזה.", "Wait about two seconds between actions. If the count stays the same, this panel may not receive feedback.")}</p>
        ${[...d.recent]
          .reverse()
          .map(
            (group, i) =>
              `<div class="log"><b>${count - i}</b><code dir="ltr">${escape(group.slice(0, 6).join(" · "))}${group.length > 6 ? " …" : ""}</code></div>`,
          )
          .join("")}`;
        if (!this.get(".monitor")) {
          body.innerHTML = '<div class="monitor"></div>';
          foot.innerHTML = `<small class="footerNote">${t("אפשר לסגור ולחזור לסבב. הנתונים זמניים עד לשמירה.", "You can close and return. Results are temporary until saved.")}</small>${demo ? btn("sample", t("דימוי משוב", "Sample report"), "outlined") : ""}${btn("stop", t("סיום ובדיקה", "Stop and review"), "primary")}`;
        }
        this.get(".monitor").innerHTML = track;
        return;
      }
      const origins = Object.keys(d.origins);
      const required = this.requiredOrigin();
      if (required !== undefined) {
        if (!required || d.source !== "studio" || !origins.includes(required)) {
          this.origin = undefined;
          this.rows = [];
          body.innerHTML = `<p class="danger">${escape(this.wrongOrigin())}</p>`;
          foot.innerHTML = btn("discard", t("ניקוי הסבב", "Clear session"), "danger");
          return;
        }
        this.origin = required;
      } else if (origins.length === 1) this.origin = origins[0];
      const selected = d.origins[this.origin];
      const reasons = {
        timeout: t("זמן הלימוד הסתיים.", "Time limit reached."),
        full: t(
          "הסבב התמלא. המשיכו בסבב חדש.",
          "Session limit reached. Continue in a new session.",
        ),
        disconnected: t(
          "החיבור נותק. מוצג מה שנקלט לפני הניתוק.",
          "Disconnected. Showing earlier reports.",
        ),
        changed: t("המיפוי השתנה והלימוד נעצר.", "Mapping changed. Learning stopped."),
      };
      const selector =
        origins.length > 1 && required === undefined
          ? `<label>${t("בחרו פאנל ומערכת מהקובץ", "Choose the source panel and system")}<select class="picker" id="origin">${this.opts([["", t("בחירה…", "Choose…")], ...origins.map((name) => [name, name + " · " + d.origins[name].rows.length + " " + t("כתובות", "addresses")])], this.origin || "")}</select></label>`
          : "";
      this.rows = selected?.rows || [];
      const fresh = this.rows.filter((r) => !r.existing);
      const live = d.source === "live";
      const offers = this.rows.filter((row) => row.can_offer);
      const canStage =
        d.source === "studio" && (offers.length || fresh.some((row) => row.role === "button"));
      const keepList = !!d.guide && !demo;
      const editable = fresh.length || offers.length || keepList;
      const suggestions = new Map(
        (d.guide?.slots || [])
          .filter((slot) => slot.status === "unique" && slot.key)
          .map((slot) => [slot.key, slot.name]),
      );
      const description = live
        ? t(
            "קבוצות סמוכות בזמן עשויות לכלול כמה פעולות. הכתובות יישמרו כחיישנים בלבד.",
            "Nearby reports may include multiple actions. Addresses will be stored as sensors only.",
          )
        : t(
            "בדקו שזה האייפד הנכון. הלחיצות יישמרו כהצעות נעולות. להפעלה נדרשים חיבור תואם ואישור נפרד בהגדרות הרכיב.",
            "Check the source iPad. Presses become locked proposals. Control requires a compatible connection and separate approval in the integration settings.",
          );
      body.innerHTML = `${captureNote || (reasons[d.reason] ? `<p class="danger">${reasons[d.reason]}</p>` : "")}
      ${selector}
      ${!live && selected ? `<div class="readings"><bdi>${t("פאנל", "Panel")} ${escape(this.origin.split(":")[0])} · ${t("מערכת", "System")} ${escape(this.origin.split(":")[1])}</bdi></div>` : ""}
      ${this.guideResults(d.guide)}
      <div class="totals"><strong>${t("אירועים", "Events")} ${selected?.count ?? d.events}</strong>${d.skipped ? t("דולגו", "Skipped") + " " + d.skipped : ""}${selected ? " · " + t("כתובות חדשות", "New addresses") + " " + fresh.length + " · " + t("קיימות", "Existing") + " " + (this.rows.length - fresh.length) : ""}</div>
      <small>${description}</small>
      ${selected && !this.rows.length ? `<p>${t("לא התקבל משוב. אין להסיק מכך שהכפתור לא פועל.", "No reports received. The button may still work.")}</p>` : ""}
      ${
        !fresh.length || d.guide
          ? ""
          : `<details id="naming"><summary>${t("שמות לפי סדר הלחיצות", "Name in order")}</summary><p>${t("שם לכל כתובת חדשה לפי סדר ההופעה הראשון. בדקו את ההתאמה לפני השמירה, במיוחד אם היו כפילויות או משובים יחד.", "One name per new address in first-seen order. Check alignment before saving, especially with repeated or grouped events.")}</p>
      <textarea id="names" rows="4" dir="auto" aria-label="${t("שמות", "Names")}">${escape(
        this.c.expected
          .filter((x) => !x.key)
          .map((x) => x.name)
          .join("\n"),
      )}</textarea>
      ${btn("name", t("התאמת שמות", "Apply names"), "outlined")}</details>
      `
      }
      ${
        canStage
          ? `<div class="device-drafts">
        <label class="mini"><input type="checkbox" id="stage-devices" checked>${t("הכנת טיוטות מכשירים לפי שמות הכפתורים", "Prepare device drafts from button names")}</label>
        <small>${t("תנו שם לכל כפתור, למשל ״סלון · תאורה הדלקה״ ו״סלון · תאורה כיבוי״ או ״מזגן קירור״ ו״מזגן כיבוי״. המכשירים יישארו נעולים.", "Name each button, for example “Living room · Light On” and “Living room · Light Off” or “AC Cool” and “AC Off”. Devices stay disabled.")}</small>
      </div>`
          : ""
      }
      ${fresh.length ? `<p class="mini"><label class="mini"><input id="all" type="checkbox" checked>${t("בחירת כל החדשות", "Select all new")}</label></p>` : ""}
      ${offers.length ? `<p class="summary">${t("זוהו לחיצות בכתובות של חיישנים קיימים. אפשר לסמן אותם כדי להוסיף הצעות לכפתורים נעולים. השמות והחדרים יישמרו. סימוני בדיקה וקישורים קודמים של המיפוי ידרשו בדיקה חוזרת.", "Pushes were detected on existing sensor addresses. Select them to add locked button proposals. Names and rooms are preserved. Recheck related test marks and links.")}</p>` : ""}
      ${keepList ? `<label class="mini checklist"><input type="checkbox" id="checklist" checked>${t("לשמור את כל שמות הסבב ברשימת האייפד, כולל החוסרים", "Keep all names on the iPad checklist, including unresolved actions")}</label>` : ""}
      <div class="sheet">${this.rows
        .map((row, i) => {
          const type =
            row.role === "button"
              ? t("כפתור לא מאושר", "Unapproved button")
              : t("חיווי בלבד", "Read only");
          return `<div class="record">${row.can_offer ? `<input type="checkbox" class="offer" data-index="${i}" aria-label="${t("הוספת הצעה", "Add proposal")} ${escape(row.key)}">` : row.existing ? this.icon("check") : `<input type="checkbox" ${!d.guide || suggestions.has(row.key) ? "checked" : ""} class="choose" data-index="${i}" aria-label="${escape(row.key)}">`}
          <div><bdi dir="ltr">${escape(row.key)}</bdi><small>${row.can_offer ? t("הוספת הצעת כפתור", "Add button proposal") : row.existing ? t("קיים", "Existing") : type} · ×${row.hits} ${row.mixed ? t("· עם משובים נוספים", "· grouped") : ""}</small></div>
          ${row.existing ? `<span class="occupied"><bdi>${escape(row.existing)}</bdi></span>` : `<input type="text" maxlength="75" class="rename" value="${escape(suggestions.get(row.key) || "")}" dir="auto" id="label${i}" aria-label="${t("שם", "Name")} ${escape(row.key)}" placeholder="${escape(row.key)}">`}</div>`;
        })
        .join("")}</div>`;
      foot.innerHTML = `${btn("discard", t("ניקוי הסבב", "Clear session"), "danger")}
        ${editable ? `<small class="footerNote" id="count"></small>${btn("save", t("שמירה לקריאה בלבד", "Save read-only"), "primary")}` : btn("close", t("סגירה", "Close"), "outlined")}`;
      if (editable) {
        this.restore();
        this.updateCount();
      }
    }
    remember() {
      if (!this.origin || !this.data || !this.get(".sheet")) return;
      const draft = this.panel.learnDrafts?.get(this.c.entry_id);
      if (draft?.ticket !== this.data.ticket) return;
      const values = new Map();
      for (const box of this.root.querySelectorAll(".choose,.offer")) {
        const i = box.dataset.index;
        values.set(this.rows[i].key, [box.checked, this.get("#label" + i)?.value, box.className]);
      }
      draft.items.set(this.origin, {
        values,
        names: this.get("#names")?.value,
        checklist: this.get("#checklist")?.checked,
        stage: this.get("#stage-devices")?.checked,
      });
    }
    restore() {
      const draft = this.panel.learnDrafts?.get(this.c.entry_id)?.items.get(this.origin);
      if (!draft) return;
      if (this.get("#names") && draft.names !== undefined) this.get("#names").value = draft.names;
      if (this.get("#checklist") && draft.checklist !== undefined)
        this.get("#checklist").checked = draft.checklist;
      if (this.get("#stage-devices") && draft.stage !== undefined)
        this.get("#stage-devices").checked = draft.stage;
      for (const box of this.root.querySelectorAll(".choose,.offer")) {
        const i = box.dataset.index;
        const saved = draft.values.get(this.rows[i].key);
        if (saved && saved[2] === box.className) {
          box.checked = saved[0];
          if (this.get("#label" + i)) this.get("#label" + i).value = saved[1];
        }
      }
    }

    updateCount() {
      const boxes = [...this.root.querySelectorAll(".choose")];
      const n = boxes.filter((box) => {
        this.get("#label" + box.dataset.index).disabled = !box.checked;
        return box.checked;
      }).length;
      const all = this.get("#all");
      if (all) {
        all.indeterminate = n > 0 && n < boxes.length;
        all.checked = n === boxes.length;
      }
      const added = this.root.querySelectorAll(".offer:checked").length;
      const possible = this.root.querySelectorAll(".offer").length;
      const save = this.get('[data-do="save"]');
      const listOnly = n + added === 0 && !!this.get("#checklist")?.checked;
      save.disabled = (!listOnly && n + added === 0) || n > this.data.free;
      save.textContent = listOnly
        ? this.t("שמירת הרשימה בלבד", "Save checklist only")
        : this.t("שמירה לקריאה בלבד", "Save read-only");
      if (listOnly) {
        this.get("#count").textContent = this.t(
          "שמות בלבד, ללא יצירת חיישנים",
          "Names only. No sensors will be created.",
        );
        return;
      }
      this.get("#count").textContent =
        n > this.data.free
          ? this.t("נותרו מקומות", "Available slots") + " · " + this.data.free
          : this.t("נבחרו", "Selected") +
            " " +
            (n + added) +
            this.t(" מתוך ", " of ") +
            (boxes.length + possible) +
            " · " +
            this.t("השמירה מסיימת את הסבב", "Saving ends this session");
    }
    async beginFollow() {
      const { t } = this;
      try {
        const [handle] = await window.showOpenFilePicker({
          multiple: false,
          types: [{ description: "Notifications", accept: { "text/plain": [".log", ".txt"] } }],
        });
        if (!this.isConnected) return;
        const file = await handle.getFile();
        const first = await this.decode(file);
        if (!this.isConnected) return;
        this.follow = { handle, first, previous: first, raw: "", since: Date.now() };
        this.get(".body").innerHTML =
          `<div class="strip"><div class="rail">${t("ממתין לתוספות לקובץ", "Following new lines")}</div><strong id="progress"></strong></div><p>${t("עברו עכשיו על הכפתורים. רק שורות חדשות ייכללו. השאירו את החלון פתוח ולחצו על סיום לאחר שהקובץ התעדכן.", "Press the buttons now. Only new rows will be included. Keep this window open and finish once the file has updated.")}</p>`;
        this.get(".bottom").innerHTML =
          this.btn("cancel-follow", t("ביטול", "Cancel"), "danger") +
          this.btn("finish", t("סיום ובדיקה", "Stop and review"), "primary");
        this.readChanges(false);
      } catch (e) {
        if (e.name !== "AbortError") this.fileError();
      }
    }
    async readChanges(last) {
      const f = this.follow;
      if (!f) return;
      clearTimeout(this.timer);
      if (f.reading) {
        f.finish ||= last;
        return;
      }
      f.reading = true;
      let stopped = false;
      try {
        const file = await f.handle.getFile();
        const text = await this.decode(file);
        if (this.follow !== f || !this.isConnected) return;
        if (!text.startsWith(f.previous) || text.includes("\0")) throw Error();
        const raw = text.slice(f.first.length);
        inputs(raw, this.requiredOrigin()); // Validate before replacing the last good block.
        f.previous = text;
        f.raw = raw;
      } catch {
        stopped = true;
      }
      f.reading = false;
      if (this.follow !== f || !this.isConnected) return;
      if (stopped || last || f.finish || Date.now() - f.since >= 1200000) {
        this.follow = null;
        this.paint();
        const valid = inputs(f.raw, this.requiredOrigin()).text;
        if (stopped) {
          this.get("#paste").value = valid;
          if (this.root) this.previewInputs();
          this.warn(
            this.t(
              "המעקב נעצר. הקובץ השתנה, עבר את המגבלה או אינו נגיש. בדקו את שורות הקלט שנשמרו.",
              "Stopped. File changed, exceeded the limit or became inaccessible. Check the retained input rows.",
            ),
          );
        } else this.submit(f.raw);
        return;
      }
      const n = inputs(f.raw, this.requiredOrigin()).unique;
      this.get("#progress").textContent = this.t("כתובות שונות", "Distinct addresses") + " · " + n;
      this.timer = setTimeout(() => this.readChanges(false), 1300);
    }
    handle(op) {
      const { t } = this;
      if (op === "close" && !this.follow) {
        if (!this.stale) this.remember();
        this.modal.close();
        return;
      }
      if (this.busy) {
        if (op === "stop" || op === "sample") this.queued = op;
        return;
      }
      this.warn();
      if (op === "cancel-follow" || op === "close") {
        if (
          !window.confirm(
            t(
              "להפסיק את המעקב ולוותר על השורות שנאספו?",
              "Stop following and discard the captured lines?",
            ),
          )
        )
          return;
        this.follow = null;
        clearTimeout(this.timer);
        this.paint();
        return;
      }
      if (op === "diagnostics") {
        if (
          this.c.webconsole &&
          this.method === "direct" &&
          !this.data.source &&
          this.requiredOrigin()
        )
          return this.request("diagnostics");
        return;
      }
      if (op === "direct" || op === "studio" || op === "live") {
        if (
          (op === "direct" && !this.c.webconsole) ||
          (op === "live" && this.c.webconsole) ||
          this.data.source
        )
          return;
        if (op === this.method) return;
        if (
          this.get("#paste")?.value &&
          !window.confirm(
            t(
              "למחוק את הטקסט שהודבק ולעבור לשיטת לימוד אחרת?",
              "Discard the pasted text and switch learning methods?",
            ),
          )
        )
          return;
        this.method = op;
        this.paint();
        return;
      }
      if (op === "agenda") return this.showAgenda();
      if (op === "back") return this.paint();
      if (op === "begin") {
        const labels = this.agendaNames();
        if (
          !labels.length ||
          labels.length > 120 ||
          labels.some((name) => name.length > 75) ||
          new Set(labels.map((name) => name.replace(/\s+/g, " ").toLowerCase())).size !==
            labels.length
        ) {
          this.warn(
            t(
              "בדקו שאין שמות כפולים. אפשר להוסיף עד 120 שמות שונים, עד 75 תווים לשם.",
              "Use 1–120 different names up to 75 characters each.",
            ),
          );
          return;
        }
        return this.request("start", { labels });
      }
      if (op === "parse") return this.submit(this.get("#paste").value);
      if (op === "file") return this.get("#file").click();
      if (op === "follow") return this.beginFollow();
      if (op === "finish") return this.readChanges(true);
      if (
        op === "discard" &&
        this.data.events &&
        !window.confirm(
          t(
            "לנקות את הסבב הזמני? מיפויים שמורים יישארו ללא שינוי.",
            "Clear this temporary session? Saved mappings will be kept.",
          ),
        )
      )
        return;
      if (op === "name") {
        const fields = [...this.root.querySelectorAll(".rename")];
        const names = this.get("#names")
          .value.split(/\r?\n/)
          .map((s) => s.trim())
          .filter(Boolean);
        if (names.length !== fields.length || names.some((s) => s.length > 75)) {
          this.warn(
            t(
              "נדרש שם אחד לכל כתובת חדשה, עד 75 תווים. מספר שמות נדרש",
              "One name per new address, up to 75 characters. Names required",
            ) +
              " · " +
              fields.length,
          );
          return;
        }
        fields.forEach((field, i) => (field.value = names[i]));
        this.get("#naming").open = false;
        return;
      }
      if (op === "save") {
        if (this.c.webconsole && (!this.origin || this.origin !== this.requiredOrigin()))
          return this.warn(this.wrongOrigin());
        const names = {};
        this.root.querySelectorAll(".choose:checked").forEach((box) => {
          const i = box.dataset.index,
            key = this.rows[i].key;
          names[key] = this.get("#label" + i).value.trim() || key;
        });
        const offers = [...this.root.querySelectorAll(".offer:checked")].map(
          (el) => this.rows[el.dataset.index].key,
        );
        return this.request("save", {
          origin: this.origin,
          names,
          offers,
          ...(this.data.source === "studio" && this.get("#stage-devices")?.checked
            ? { stage_devices: true }
            : {}),
          checklist: !!this.get("#checklist")?.checked,
        });
      }
      if (["start", "stop", "discard", "sample"].includes(op)) return this.request(op);
    }
  }
  customElements.define(elementName, Learning);
})();
