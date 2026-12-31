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
  function inputs(raw) {
    if (raw.length > MAX_BYTES || new TextEncoder().encode(raw).length > MAX_BYTES || raw.includes("\0"))
      throw Error("size");
    const lines = [];
    let omitted = 0;
    for (let line of raw.split(/\r\n?|\n/)) {
      line = line.trim().replaceAll("\t", " ");
      if (!line) continue;
      if (line.length > 512) {
        omitted++;
        continue;
      }
      line = line.replace(prefix, "");
      const b = button.exec(line),
        v = level.exec(line);
      if (b)
        lines.push(
          `${/^p/i.test(b[1]) ? "PUSH" : "RELEASE"} [${b[2]}:${b[3]}:${b[4]}] - Channel ${b[5]}`,
        );
      else if (v) lines.push(`Level From [${v[1]}:${v[2]}:${v[3]}] - Level ${v[4]}`);
      else omitted++;
    }
    return { text: lines.join("\n"), omitted };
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
        } else if (target.matches(".choose")) this.updateCount();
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
          this.panel.reset("map");
          this.panel.toast(t("נשמרו לקריאה בלבד", "Saved read-only") + " · " + reply.saved);
          this.modal.close();
          return;
        }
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
        if (reply.active) this.timer = setTimeout(() => this.request("status"), 1100);
      } catch (error) {
        if (error.code === "stale") {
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
        } else if (error.code === "no_events") {
          this.warn(
            t(
              "לא נמצאו לחיצות או ערכי קלט נתמכים. בדקו את סוג האירוע ואת גודל הקובץ.",
              "No supported input events. Check the format and file size.",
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
        if (next && this.data?.active && this.modal.open) this.request(next);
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
    submit(raw) {
      try {
        const { text, omitted } = inputs(raw);
        if (!text) {
          this.warn(
            this.t(
              "לא זוהו שורות קלט מתאימות ב־Notifications. בדקו את הדוגמה.",
              "No supported Notifications input lines. Check the example.",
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
    paint() {
      const { data: d, t, escape } = this;
      const btn = this.btn.bind(this);
      const body = this.get(".body"),
        foot = this.get(".bottom");
      const demo = this.c.mode === "demo",
        amx = this.c.mode === "amx";
      if (!d.source) {
        this.method ??= amx ? "studio" : "live";
        const studio = this.method === "studio";
        let chooser = amx
          ? `<div class="chooser">${btn("studio", "NetLinx Studio", studio ? "current" : "")}${btn("live", t("משוב חי", "Live feedback"), studio ? "" : "current")}</div>`
          : "";
        if (studio) {
          body.innerHTML =
            chooser +
            `<h3>${t("לימוד כפתורים מהאייפד", "Learn iPad buttons")}</h3>
          <p>${t("ב־Studio פתחו Notifications עבור הפאנל של האייפד. עברו פעם אחת על הכפתורים המוכרים והבטוחים לבדיקה. בסיום הדביקו כאן את שורות הקלט או בחרו קובץ טקסט.", "In Studio, open Notifications for the iPad panel. Press each known, safe control once. Then paste the input rows below or choose a text file.")}</p>
          <textarea id="paste" rows="4" class="console" spellcheck="false" aria-label="Notifications" placeholder="PUSH [11001:1:7] - Channel 61&#10;RELEASE [11001:1:7] - Channel 61"></textarea>
          <small>${t("השתמשו רק בפלט מורשה של הכפתורים והערכים, בלי סיסמאות. עד 512 KiB.", "Use authorized button and level notifications only. Exclude credentials. Limit 512 KiB.")}</small>
          <input hidden type="file" id="file" accept=".txt,.log,text/plain">
          <div class="controls">${btn("file", t("בחירת קובץ", "Choose file"))}${window.isSecureContext && typeof window.showOpenFilePicker === "function" ? btn("follow", t("מעקב אחר קובץ מתעדכן", "Follow a growing file")) : ""}</div>
          <details><summary>${t("מה צריך ב־Studio?", "What to select in Studio")}</summary>
          <p>${t("בחיבור מורשה ל־NetLinx Studio בחרו ב־Diagnostics את אפשרויות ההתראות. בחרו את Device ID של האייפד ואת מספר המערכת בפועל. הפעילו התראות קלט לפאנל הזה בלבד. הכתובות בדוגמה להמחשה בלבד.", "In an authorized NetLinx Studio connection, open Diagnostics and the notification options. Select the iPad Device ID and actual system number. Enable input notifications for this panel only. Example addresses are illustrative.")}</p>
          <p>${t("אם הגרסה כותבת ברצף לקובץ טקסט אפשר לבחור אותו לפני הלחיצות. המעקב קורא רק תוספות חדשות כל עוד החלון פתוח. אם אין תמיכה במעקב, הדביקו את הרשימה בסוף.", "If Studio appends notifications to a text file, select it before pressing buttons. Only new additions are considered while this window stays open. Otherwise paste the list at the end.")}</p></details>`;
          foot.innerHTML = `<small class="footerNote">${t("אפשר לייבא גם בהכנה ללא בקר.", "Also available for offline plans.")}</small>${btn("parse", t("זיהוי לחיצות", "Find inputs"), "primary")}`;
        } else {
          body.innerHTML =
            chooser +
            `<h3>${t("סבב אחד לכל החדר", "One pass through the room")}</h3>
          <p>${t("התחילו ולחצו על פעולה מוכרת אחת בכל פעם. חכו כשתי שניות בין לחיצות. בסיום תוכלו לשמור את המשובים יחד כחיישנים.", "Start and use one known action at a time, about two seconds apart. At the end, save the reports together as sensors.")}</p>
          <div class="strip"><strong>${t("חיווי בלבד", "Feedback only")}</strong><small>${t("נקלט רק מה שמגיע לחיבור הזה. משוב אינו מוכיח מה הייתה כתובת הלחיצה. גם פעולות אחרות בבית עשויות להופיע.", "Only reports delivered to this connection appear. A report cannot prove which button was pressed. Other activity may appear.")}</small></div>
          ${demo ? `<p>${t("בהדגמה תוכלו לדמות משוב בלחיצה. אין חיבור לבית.", "Use the sample button to simulate reports. No home connection.")}</p>` : ""}
          ${!d.available ? `<p>${amx ? t("נדרש חיבור פעיל עם מספר פאנל נפרד שהוקצה ל־HA. אפשר לייבא מ־Studio גם בלי חיבור.", "Use an active connection with an ID assigned to HA, or import Studio events offline.") : t("נדרש חיבור ישיר פעיל לשער DyNet.", "An active direct DyNet connection is required.")}</p>` : ""}`;
          foot.innerHTML = `<small class="footerNote">${t("עד 20 דקות או 4,096 אירועים", "Up to 20 minutes or 4,096 events")}</small>${btn("start", t("התחלת לימוד", "Start learning"), "primary", !d.available)}`;
        }
        return;
      }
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
      if (origins.length === 1) this.origin = origins[0];
      const selected = d.origins[this.origin];
      const reasons = {
        timeout: t("זמן הלימוד הסתיים.", "Time limit reached."),
        full: t("הסבב התמלא. המשיכו בסבב חדש.", "Session limit reached. Continue in a new session."),
        disconnected: t(
          "החיבור נותק. מוצג מה שנקלט לפני הניתוק.",
          "Disconnected. Showing earlier reports.",
        ),
        changed: t("המיפוי השתנה והלימוד נעצר.", "Mapping changed. Learning stopped."),
      };
      const selector =
        origins.length > 1
          ? `<label>${t("בחרו פאנל ומערכת מהקובץ", "Choose the source panel and system")}<select class="picker" id="origin">${this.opts([["", t("בחירה…", "Choose…")], ...origins.map((name) => [name, name + " · " + d.origins[name].rows.length + " " + t("כתובות", "addresses")])], this.origin || "")}</select></label>`
          : "";
      this.rows = selected?.rows || [];
      const fresh = this.rows.filter((r) => !r.existing);
      const live = d.source === "live";
      const description = live
        ? t(
            "קבוצות סמוכות בזמן עשויות לכלול כמה פעולות. הכתובות יישמרו כחיישנים בלבד.",
            "Nearby reports may include multiple actions. Addresses will be stored as sensors only.",
          )
        : t(
            "מספר הפאנל מסנן את הרשימה בלבד. לחיצות יישמרו כהצעות נעולות וערכים כחיישנים. יש לוודא שהתוכנית ממפה גם את הפאנל של HA.",
            "The source ID only filters the list. Pushes become disabled button proposals, levels become sensors. Verify the HA panel mapping separately.",
          );
      body.innerHTML = `${reasons[d.reason] ? `<p class="danger">${reasons[d.reason]}</p>` : ""}
      ${selector}
      <div class="totals"><strong>${t("אירועים", "Events")} ${d.events}</strong>${d.skipped ? t("דולגו", "Skipped") + " " + d.skipped : ""}${selected ? " · " + t("כתובות חדשות", "New addresses") + " " + fresh.length + " · " + t("קיימות", "Existing") + " " + (this.rows.length - fresh.length) : ""}</div>
      <small>${description}</small>
      ${selected && !this.rows.length ? `<p>${t("לא התקבל משוב. אין להסיק מכך שהכפתור לא פועל.", "No reports received. The button may still work.")}</p>` : ""}
      ${
        !fresh.length
          ? ""
          : `<details id="naming"><summary>${t("שמות לפי סדר הלחיצות", "Name in order")}</summary><p>${t("שם לכל כתובת חדשה לפי סדר ההופעה הראשון. בדקו את ההתאמה לפני השמירה, במיוחד אם היו כפילויות או משובים יחד.", "One name per new address in first-seen order. Check alignment before saving, especially with repeated or grouped events.")}</p>
      <textarea id="names" rows="4" dir="auto" aria-label="${t("שמות", "Names")}">${escape(
        this.c.expected
          .filter((x) => !x.key)
          .map((x) => x.name)
          .join("\n"),
      )}</textarea>
      ${btn("name", t("התאמת שמות", "Apply names"), "outlined")}</details>
      <p class="mini"><label class="mini"><input id="all" type="checkbox" checked>${t("בחירת כל החדשות", "Select all new")}</label></p>`
      }
      <div class="sheet">${this.rows
        .map((row, i) => {
          const type =
            row.role === "button"
              ? t("כפתור לא מאושר", "Unapproved button")
              : t("חיווי בלבד", "Read only");
          return `<div class="record">${row.existing ? this.icon("check") : `<input type="checkbox" checked class="choose" data-index="${i}" aria-label="${escape(row.key)}">`}
          <div><bdi dir="ltr">${escape(row.key)}</bdi><small>${row.existing ? t("קיים", "Existing") : type} · ×${row.hits} ${row.mixed ? t("· עם משובים נוספים", "· grouped") : ""}</small></div>
          ${row.existing ? `<span class="occupied"><bdi>${escape(row.existing)}</bdi></span>` : `<input type="text" maxlength="75" class="rename" dir="auto" id="label${i}" aria-label="${t("שם", "Name")} ${escape(row.key)}" placeholder="${escape(row.key)}">`}</div>`;
        })
        .join("")}</div>`;
      foot.innerHTML = `${btn("discard", t("ניקוי הסבב", "Clear session"), "danger")}
        ${fresh.length ? `<small class="footerNote" id="count"></small>${btn("save", t("שמירה לקריאה בלבד", "Save read-only"), "primary")}` : btn("close", t("סגירה", "Close"), "outlined")}`;
      if (fresh.length) {
        this.restore();
        this.updateCount();
      }
    }
    remember() {
      if (!this.origin || !this.data || !this.get("#names")) return;
      const draft = this.panel.learnDrafts?.get(this.c.entry_id);
      if (draft?.ticket !== this.data.ticket) return;
      const values = new Map();
      for (const box of this.root.querySelectorAll(".choose")) {
        const i = box.dataset.index;
        values.set(this.rows[i].key, [box.checked, this.get("#label" + i).value]);
      }
      draft.items.set(this.origin, { values, names: this.get("#names").value });
    }
    restore() {
      const draft = this.panel.learnDrafts?.get(this.c.entry_id)?.items.get(this.origin);
      if (!draft) return;
      this.get("#names").value = draft.names;
      for (const box of this.root.querySelectorAll(".choose")) {
        const i = box.dataset.index;
        const saved = draft.values.get(this.rows[i].key);
        if (saved) [box.checked, this.get("#label" + i).value] = saved;
      }
    }

    updateCount() {
      const boxes = [...this.root.querySelectorAll(".choose")];
      const n = boxes.filter((box) => {
        this.get("#label" + box.dataset.index).disabled = !box.checked;
        return box.checked;
      }).length;
      const all = this.get("#all");
      all.indeterminate = n > 0 && n < boxes.length;
      all.checked = n === boxes.length;
      this.get('[data-do="save"]').disabled = n === 0 || n > this.data.free;
      this.get("#count").textContent =
        n > this.data.free
          ? this.t("נותרו מקומות", "Available slots") + " · " + this.data.free
          : this.t("נבחרו", "Selected") +
            " " +
            n +
            this.t(" מתוך ", " of ") +
            boxes.length +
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
        f.previous = text;
        f.raw = text.slice(f.first.length);
      } catch {
        stopped = true;
      }
      f.reading = false;
      if (this.follow !== f || !this.isConnected) return;
      if (stopped || last || f.finish || Date.now() - f.since >= 1200000) {
        this.follow = null;
        this.paint();
        const valid = inputs(f.raw).text;
        if (stopped) {
          this.get("#paste").value = valid;
          this.warn(
            this.t(
              "המעקב נעצר. הקובץ השתנה, עבר את המגבלה או אינו נגיש. בדקו את שורות הקלט שנשמרו.",
              "Stopped. File changed, exceeded the limit or became inaccessible. Check the retained input rows.",
            ),
          );
        } else this.submit(f.raw);
        return;
      }
      const n = inputs(f.raw)
        .text.split("\n")
        .filter((s) => s && !s.startsWith("RELEASE")).length;
      this.get("#progress").textContent = this.t("שורות קלט חדשות", "New input rows") + " · " + n;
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
      if (op === "studio" || op === "live") {
        if (op === this.method) return;
        if (
          this.get("#paste")?.value &&
          !window.confirm(
            t(
              "למחוק את הטקסט שהודבק ולעבור למשוב חי?",
              "Clear pasted text and switch to live feedback?",
            ),
          )
        )
          return;
        this.method = op;
        this.paint();
        return;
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
        const names = {};
        this.root.querySelectorAll(".choose:checked").forEach((box) => {
          const i = box.dataset.index,
            key = this.rows[i].key;
          names[key] = this.get("#label" + i).value.trim() || key;
        });
        return this.request("save", { origin: this.origin, names });
      }
      if (["start", "stop", "discard", "sample"].includes(op)) return this.request(op);
    }
  }
  customElements.define(elementName, Learning);
})();
