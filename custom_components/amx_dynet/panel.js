// Local admin view. The HA backend owns all mapping data and authorization.
(() => {
  const el = "amx-dynet-review";
  if (customElements.get(el)) return;
  const escape = (value) =>
    String(value ?? "").replace(
      /[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
    );
  const paths = {
    menu: "M3 6h18M3 12h18M3 18h18",
    home: "M3 10 12 3l9 7v10H3z M13 8l-4 5h6l-4 5",
    power: "M12 2v9M6 5a9 9 0 1 0 12 0",
    cover: "M4 3h16v18M4 3v18M4 7h16M4 11h16M4 15h16M12 15v4",
    fan: "M12 10 C8 4 13 1 17 4 C20 7 15 9 14 12 C21 10 23 16 19 19 C16 21 14 15 12 14 C10 21 4 20 4 15 C4 12 8 12 10 12 C3 10 4 4 8 4 M12 10a2 2 0 1 0 0 4a2 2 0 1 0 0-4",
    climate:
      "M12 2v20M4 7l16 10M4 17 20 7M9 4l3 3 3-3M9 20l3-3 3 3M4 10l4-1-1-4M20 14l-4 1 1 4M4 14l4 1-1 4M20 10l-4-1 1-4",
    media_player: "M3 4h18v13H3z M8 21h8 M10 8l5 3-5 3z",
    signal: "M2 12h5l3-8 4 16 3-8h5",
    button: "M9 10V6a2 2 0 0 1 4 0v6l5 1q2 0 2 2l-2 6h-8l-6-7q1-2 3-1l2 1V9",
    light: "M8 16c0-3-3-4-3-8a7 7 0 0 1 14 0c0 4-3 5-3 8zM9 20h6M11 23h2",
    check: "M4 12l5 5L20 6",
    flag: "M5 21V4c5-4 10 4 15 0v10c-5 4-10-4-15 0",
    down: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    close: "m6 6 12 12M6 18 18 6",
    add: "M12 4v16M4 12h16",
    search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
    settings: "M3 7h6m4 0h8M3 17h9m4 0h5M9 5h4v4H9zm3 10h4v4h-4z",
    link: "M10 7l2-2a5 5 0 0 1 7 7l-2 2M14 17l-2 2a5 5 0 0 1-7-7l2-2M8 16l8-8",
    refresh: "M20 11a8 8 0 1 0-2 7M20 4v7h-7",
    info: "M12 11v5M12 7v.2M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0",
  };
  const icon = (name) =>
    '<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path d="' +
    (paths[name] || paths.signal) +
    '" /></svg>';
  const opts = (choices, selected) =>
    choices
      .map(
        ([id, label]) =>
          '<option value="' +
          escape(id) +
          '" ' +
          (selected === id ? "selected" : "") +
          ">" +
          escape(label) +
          "</option>",
      )
      .join("");
  const button = (cmd, glyph, title, label = "", attrs = "") =>
    '<button type="button" data-cmd="' +
    cmd +
    '" title="' +
    escape(title) +
    '" aria-label="' +
    escape(title) +
    '" ' +
    attrs +
    ">" +
    icon(glyph) +
    label +
    "</button>";
  const css = `
  :host{display:block;height:100%;overflow:auto;--ink:#173447;--sea:#00746c;--red:#ac394a;--paper:#fff;--fine:#dce5e9;--muted:#56707f;--surface:#f1f5f8;--tint:#def4ed;--rose:#fce8ec;color:var(--ink);background:var(--surface);font:15px/1.45 var(--ha-font-family-body,"Noto Sans Hebrew"),Arial,sans-serif;font-variant-numeric:tabular-nums}
  *{box-sizing:border-box}svg{fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
  button,a,select,input,textarea{font:inherit;color:inherit;min-width:0}
  button,a,select{cursor:pointer;text-decoration:none}
  button,a{background:none;border:0;border-radius:8px;padding:9px;display:inline-flex;align-items:center;justify-content:center;gap:7px;font-weight:600;min-height:40px}
  button:hover,a:hover{background:var(--surface)}
  button:disabled{opacity:.39;cursor:default}button:focus-visible,a:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible{outline:3px solid #2bb7b2;outline-offset:1px}
  .wrap{max-width:1140px;margin:0 auto;padding:24px clamp(14px,3.8vw,45px) 60px}
  .bar,.row,.tools,.line,.links,.hero,.tabs,.account{display:flex;align-items:center;gap:10px}
  .bar{border-bottom:1px solid var(--fine);background:var(--paper);padding:7px clamp(10px,2vw,26px);min-height:58px}
  .bar b{font-size:16px;letter-spacing:.2px}.space{flex:1}
  .bar select{max-width:min(32vw,310px);text-overflow:ellipsis}.lang{font-weight:500;font-size:13px}
  h1,h2,p{margin:0}h1{font-size:clamp(24px,3vw,32px);letter-spacing:-.55px;line-height:1.25}h2{font-size:21px}
  .line{justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:18px}
  .links{gap:6px}.primary,button.primary:hover{background:var(--sea);color:#fff;padding-inline:15px}.primary:hover{filter:brightness(1.1)}
  .learn{color:var(--sea);background:var(--tint);white-space:nowrap}.learn:hover{background:var(--tint);filter:brightness(.96)}
  .hero{justify-content:space-between;gap:28px;padding:20px 24px;border-radius:15px;background:#112f44;color:#fff;overflow:hidden}
  .hero strong{font-size:25px;letter-spacing:-.3px}.hero small{color:#c2d8e1}.stats{flex:1;min-width:0}
  .lamps{display:flex;gap:4px;margin-block:9px 13px}
  .lamps i{flex:1;max-width:32px;border-radius:3px;height:12px;background:#426075}
  .lamps i.ok,.dot.ok{background:#58d6b1}.lamps i.issue,.dot.issue{background:#ff8791}.lamps i.planned,.dot.planned{background:#f2bd68}
  .legend{display:flex;align-items:center;flex-wrap:wrap;gap:5px 18px;color:#dfedf2;font-size:13px}
  .legend span,.account{display:flex;align-items:center;gap:6px}.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#849faf}
  .account{color:var(--muted);font-size:14px;margin-top:5px;flex-wrap:wrap}.account .ready{background:var(--sea)}
  .account a{padding:0 4px;min-height:0;color:var(--sea)}
  .list{margin-top:20px;background:var(--paper);border:1px solid var(--fine);border-radius:14px;overflow:hidden}
  .tabs{border-bottom:1px solid var(--fine);padding:0 15px;gap:16px;overflow:auto;scrollbar-width:thin}
  .tabs button{white-space:nowrap;padding:15px 6px 13px;border-radius:0;border-bottom:3px solid transparent;color:var(--muted)}
  .tabs button.active{color:var(--sea);border-color:var(--sea)}
  .qty{padding:0 7px;font-size:13px;border-radius:5px;background:var(--surface)}.active .qty{background:var(--tint)}
  .tools{padding:15px 18px}.tools label{position:relative;flex:1;min-width:120px}
  .tools label svg{position:absolute;inset-inline-start:11px;top:11px;color:var(--muted)}
  input,textarea,select{background:var(--paper);border:1px solid var(--fine);border-radius:9px;padding:9px 11px;min-height:42px}
  input,textarea{width:100%}.tools input{padding-inline-start:39px}select{max-width:36%}
  .row{min-height:70px;border-top:1px solid var(--fine);padding:11px 19px;gap:14px}
  .row:hover{background:color-mix(in srgb,var(--surface) 48%,var(--paper))}.row:hover .name{color:var(--sea)}
  .glyph{display:grid;place-content:center;border-radius:11px;background:var(--surface);color:var(--muted);width:40px;height:40px;flex:none}
  .who{flex:1;min-width:100px;overflow-wrap:anywhere}.name{font-weight:650;cursor:pointer;padding:0;min-height:0;display:block;text-align:start;max-width:100%}.name:hover{background:none}
  small,.sub{display:block;color:var(--muted);font-size:13px}
  .feedback{width:18%;color:var(--muted);font-size:14px}.badge{font-size:13px;font-weight:600;color:var(--muted);min-width:94px}
  .badge.ok{color:var(--sea)}.badge.issue{color:var(--red)}
  .stamp{display:flex;align-items:center;gap:6px}.stamp button{color:var(--muted);border:1px solid var(--fine);background:var(--paper)}
  .stamp .ok,.ok .glyph{background:var(--tint);color:var(--sea);border-color:transparent}
  .stamp .issue,.issue .glyph{background:var(--rose);color:var(--red);border-color:transparent}
  .links-note{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:3px 12px;font-size:14px;padding:0 16px;color:var(--sea);background:var(--tint)}
  .links-note:empty{display:none}.links-note button{padding:7px 2px}.links-note span{padding-block:7px}
  .matches{max-height:38vh;overflow-y:auto;padding-inline:3px;overflow-wrap:anywhere}.matches div{padding:8px 0;border-top:1px solid var(--fine)}
  dialog h2{overflow-wrap:anywhere} .empty{padding:32px 18px;text-align:center;color:var(--muted);border-top:1px solid var(--fine)}.empty p{margin:10px auto 14px;max-width:50ch}
  .hint{font-size:13px;color:var(--muted);padding:0 20px 13px;line-height:1.6}
  footer{display:flex;gap:12px;justify-content:space-between;align-items:center;color:var(--muted);font-size:13px;margin-top:12px}
  dialog{color:var(--ink);border:none;border-radius:15px;background:var(--paper);padding:24px;width:min(430px,94%);max-height:90%;box-shadow:0 10px 50px #0d26373b}
  dialog::backdrop{background:#102f4388}dialog p{margin:9px 0 15px;color:var(--muted)}dialog input,dialog select{width:100%;max-width:none}dialog .links{margin-top:16px;justify-content:end}
  .toast{position:fixed;z-index:2;bottom:24px;inset-inline:12%;width:fit-content;max-width:75%;margin:auto;padding:12px 20px;border-radius:12px;background:#112f44;color:white;box-shadow:0 4px 20px #001c3533}
  [hidden]{display:none!important}
  @media(max-width:700px){
    .bar{gap:2px}.bar b{font-size:14px}.bar .mark{display:none}.bar select{max-width:35vw;padding:5px;min-height:38px;font-size:13px}
    .wrap{padding:16px 10px 40px}.line{margin:0 3px 14px;align-items:center}.links{gap:0}.line .links button{padding:8px}.line .links span{display:none}
    .hero{gap:10px;display:block;padding:14px 16px}.hero strong{font-size:20px}.hero small{display:inline;padding-inline-start:7px}.lamps{margin:10px 0;gap:3px}.lamps i{height:9px}.legend{gap:4px 11px;font-size:12px}
    .list{margin-top:14px}.tabs{padding:0 8px;gap:8px}.tabs button{font-size:13px;padding:12px 3px 10px;gap:4px}.qty{font-size:12px;padding:1px 5px}
    .tools{padding:10px;gap:7px;flex-wrap:wrap}.tools label{flex:1 0 100%}.tools select{max-width:100%;flex:1;font-size:14px}
    .row{gap:7px 10px;padding:12px;display:grid;grid-template-columns:auto 1fr auto;align-items:center}
    .glyph{width:32px;height:32px}.who{min-width:0}.feedback{width:auto;grid-row:2;grid-column:2;font-size:12px}
    .badge{grid-area:2/3;font-size:12px;text-align:center;min-width:auto}.row .stamp{grid-area:1/3}.row .stamp button{min-height:38px;padding:8px}.hint{padding:0 12px 10px}.sub{font-size:12px}
    .account{font-size:12px}footer{font-size:12px}
  }
  @media(max-width:460px){.bar b:has(~ select){display:none}.bar select{max-width:46vw}.bar .space{display:none}.bar select{flex:1}}
  @media(max-width:380px){.bar b{font-size:12px}.bar select{max-width:43vw}.tabs{gap:4px}.tabs button{font-size:12px}.line{gap:4px}}
  :host([dark]){--ink:#e2eff6;--paper:#1a3040;--fine:#344f60;--muted:#aac0cf;--surface:#122736;--sea:#5bd5b4;--red:#ff9aa2;--tint:#23493f;--rose:#4f323e}
  :host([dark]) .primary{background:#00746c}
  `;

  const settings = "/config/integrations/integration/amx_dynet";
  const type = "amx_dynet/review";
  const modes = { demo: "Demo", dynet: "DyNet", amx: "AMX", listen: "DyNet · HA" };
  const statuses = {
    ready: ["מחובר", "Connected"],
    connecting: ["מתחבר", "Connecting"],
    listening: ["בהאזנה", "Listening"],
    registering: ["ברישום", "Registering"],
    waiting: ["ממתין למשוב", "Awaiting feedback"],
    needs_panel: ["חסר מספר פאנל", "Panel number needed"],
    unsupported: ["חיבור לא נתמך", "Unsupported"],
    invalid_frame: ["הודעה לא תקינה", "Invalid frame"],
    wrong_panel: ["כתובת שגויה", "Wrong address"],
    rejected: ["הודעה נדחתה", "Message rejected"],
    disconnected: ["מנותק", "Disconnected"],
    no_greeting: ["אין תגובה", "No greeting"],
    release_unconfirmed: ["שחרור לא אושר, בדקו את המכשיר", "Release unconfirmed, check device"],
    unconfirmed: ["הרישום לא אושר", "Unconfirmed registration"],
    diagnostics_only: ["לימוד בלבד", "Learning only"],
    offline: ["הכנה ללא חיבור", "Offline planning"],
  };
  class Review extends HTMLElement {
    constructor() {
      super();
      this.root = this.attachShadow({ mode: "open" });
      this.root.innerHTML = `<style>${css}</style><main></main><dialog></dialog><div hidden class="toast" role="status"></div>`;
      this.main = this.root.querySelector("main");
      this.modal = this.root.querySelector("dialog");
      this.reset("map");
      this.root.addEventListener("click", (event) => this.handle(event.target.closest("button")));
      this.root.addEventListener("change", ({ target }) => {
        if (target.id === "entry") {
          const id = target.value;
          target.value = this.current.entry_id;
          this.load(id, true);
        } else if (target.id === "room" || target.id === "filter") {
          this[target.id] = target.value;
          this.list();
        }
      });
      this.root.addEventListener("input", ({ target }) => {
        if (target.id === "search") {
          this.search = target.value;
          this.list();
        }
      });
    }
    reset(tab) {
      this.tab = tab;
      this.filter = this.search = this.room = "";
    }
    t(he, en) {
      return this.en ? en : he;
    }
    set hass(value) {
      this._hass = value;
      this.en ??= !/^(he|iw)\b/i.test(value.language || "he");
      this.toggleAttribute("dark", !!value.themes?.darkMode);
      if (this.isConnected && !this.entries && !this.error) this.load();
    }
    connectedCallback() {
      if (this._hass) this.load();
      this.timer = setInterval(() => {
        if (
          !document.hidden &&
          !this.root.activeElement?.matches("input,select") &&
          !this.modal.open &&
          !this.walkOpen &&
          !this.busy
        )
          this.load();
      }, 5000);
    }
    disconnectedCallback() {
      clearInterval(this.timer);
      clearTimeout(this.toastTimer);
    }
    toast(text) {
      const toast = this.root.querySelector(".toast");
      toast.textContent = text;
      toast.hidden = false;
      clearTimeout(this.toastTimer);
      this.toastTimer = setTimeout(() => (toast.hidden = true), 4000);
    }
    async load(id = this.current?.entry_id, force = false) {
      if (this.busy || this.modal.open) return;
      this.busy = true;
      try {
        const data = await this._hass.callWS({ type, ...(id ? { entry_id: id } : {}) });
        if (this.modal.open) return;
        const signature = JSON.stringify(data);
        if (this.signature === signature && !force && !this.error) return;
        if (this.current?.entry_id !== data.current?.entry_id) this.reset("map");
        this.error = false;
        this.entries = data.entries;
        this.current = data.current;
        this.render();
        this.signature = signature;
      } catch (e) {
        this.error = true;
        this.main.innerHTML = `<div class="empty"><p>${this.t("לא ניתן לטעון את הנתונים. בדקו הרשאות וחיבור ל־HA.", "Could not load this view. Check admin access and the HA connection.")}</p>${button("refresh", "refresh", "Refresh", this.t("נסו שוב", "Try again"))}</div>`;
      } finally {
        this.busy = false;
      }
    }
    async openLearning() {
      if (this.walkOpen) return;
      this.walkOpen = true;
      try {
        if (!customElements.get("amx-dynet-learning")) await import("/amx_dynet_panel/walk.js?v=0.9.0");
        const learner = document.createElement("amx-dynet-learning");
        this.root.append(learner);
        await learner.open(this, { css, icon, escape, opts });
      } catch {
        this.toast(
          this.t(
            "טעינת מסך הלימוד נכשלה. רעננו את הדף.",
            "Learning view failed to load. Refresh this page.",
          ),
        );
      } finally {
        this.walkOpen = false;
        if (this.isConnected) await this.load(this.current?.entry_id, true);
      }
    }
    async save(edit) {
      if (this.busy) return;
      this.busy = true;
      const { entry_id, revision } = this.current;
      try {
        await this._hass.callWS({ type, entry_id, revision, edit });
        this.modal.close();
        if (edit.action === "add" || edit.action === "match") this.reset("expected");
        this.toast(this.t("השינוי נשמר", "Saved"));
      } catch (err) {
        if (err.code === "stale") this.modal.close();
        else if (this.modal.open) {
          this.modal.querySelector("small").textContent = this.t(
            "בדקו שמות, אורך וכמות. אין לכלול פרטי גישה.",
            "Check names, length and count. Exclude sensitive data.",
          );
          return;
        }
        this.toast(
          this.t(
            "השינוי לא נשמר. בדקו את הנתונים העדכניים.",
            "Change not saved. Check the refreshed data.",
          ),
        );
      } finally {
        this.busy = false;
      }
      await this.load(entry_id, true);
    }
    labels() {
      const t = this.t.bind(this);
      return {
        pending: t("טרם נבדק", "Untested"),
        issue: t("לטיפול", "Issue"),
        ok: t("תקין", "Passed"),
        control: t("שליטה", "Control"),
        feedback: t("חיווי בלבד", "Read only"),
        planned: t("ממתין לאישור", "Needs approval"),
        linked: t("מקושר", "Linked"),
        missing: t("חסר קישור", "Unlinked"),
        suggested: t("הצעה", "Suggested"),
        observed: t("ללא מיפוי", "Unmapped"),
        unseen: t("ללא משוב", "No feedback"),
      };
    }
    render() {
      const t = this.t.bind(this);
      const c = this.current;
      this.dir = this.en ? "ltr" : "rtl";
      this.lang = this.en ? "en" : "he";
      const admin = t("ניהול החיבור", "Manage connection");
      this.main.innerHTML = `<header class="bar">
        ${button("menu", "menu", t("תפריט", "Menu"))}<b dir="ltr">AMX &amp; DyNet</b>
        <div class="space"></div>
        ${
          this.entries.length > 1
            ? `<select id="entry" aria-label="${t("חיבור", "Connection")}">${opts(
                this.entries.map((e) => [e.id, e.title]),
                c?.entry_id,
              )}</select>`
            : ""
        }
        <button type="button" class="lang" data-cmd="lang">${t("EN", "עב")}</button>
        ${button("refresh", "refresh", t("רענון הרשימה", "Refresh list"))}
        <a href="${settings}" title="${admin}" aria-label="${admin}">${icon("settings")}</a></header>`;
      if (!c) {
        this.main.innerHTML += `<div class="empty"><a href="${settings}">${t("הוספת חיבור", "Add a connection")}</a></div>`;
        return;
      }
      const map = c.rows
        .filter((r) => r.scope !== "observed")
        .sort((a, b) => Number(b.key.startsWith("@")) - Number(a.key.startsWith("@")));
      const index = new Map(map.map((r) => [r.key, r]));
      const expected = c.expected.map((x) => {
        const target = index.get(x.key);
        return {
          ...x,
          target,
          room: target?.room || "",
          kind: target?.kind || "link",
          mark: !target ? "missing" : x.suggested ? "suggested" : "linked",
        };
      });
      this.tabs = { map, expected, observed: c.rows.filter((r) => r.scope === "observed") };
      const tabNames = {
        map: t("מיפויים", "Mappings"),
        expected: t("רשימת האייפד", "iPad list"),
        observed: t("ללא מיפוי", "Unmapped"),
      };
      const l = this.labels();
      const byMark = ["ok", "issue", "pending"].map((mark) => [
        mark,
        map.filter((r) => r.mark === mark).length,
      ]);
      const lamps = byMark
        .filter(([, n]) => n)
        .map(([mark, n]) => `<i class="${mark}" style="flex:${n};max-width:none"></i>`)
        .join("");
      const status =
        c.mode === "demo"
          ? t("הדגמה · ללא חיבור לבית", "Demo · no home connection")
          : modes[c.mode] + " · " + (statuses[c.status] ? t(...statuses[c.status]) : escape(c.status));
      const add = t("הוספה מהאייפד", "Add iPad list"),
        csv = t("הורדת דוח", "Save report");
      const rooms = [...new Set(this.tabs[this.tab].map((r) => r.room).filter(Boolean))].sort();
      if (!rooms.includes(this.room)) this.room = "";
      const filters =
        this.tab === "map"
          ? ["pending", "issue", "ok", "planned", "control", "feedback", "unseen"]
          : ["missing", "suggested", "linked"];
      const search = t("חיפוש שם או כתובת", "Find a name or address");
      const hints = {
        map: t(
          "לחיצה על שם פותחת פרטים. סמנו תקין רק אחרי בדיקה בבית. לחיצה חוזרת מבטלת את הסימון.",
          "Open a name for details. Mark passed only after a physical test. Press again to clear.",
        ),
        expected: t(
          "הוסיפו שמות מהאייפד. התאמה לפי שם דורשת אישור קישור, והיא אינה בדיקת פעולה.",
          "Add names from the iPad. Confirm suggested matches separately from testing each function.",
        ),
        observed: t(
          "משובים אחרונים שטרם מופו. אפשר לשמור כל אחד כחיישן לקריאה בלבד.",
          "Recent unmapped feedback. Each signal can be saved as a read-only sensor.",
        ),
      };
      this.main.innerHTML += `<div class="wrap">
        <div class="line"><div><h1>${t("בדיקת הבית", "Home check")}</h1><div class="account"><i class="dot ${c.status === "ready" ? "ready" : ""}"></i>${status}</div></div>
        <div class="links">${["amx", "dynet", "demo"].includes(c.mode) ? button("learn", "signal", t("לימוד רציף", "Learn"), t("לימוד רציף", "Learn"), 'class="learn"') : ""}${button("csv", "down", csv, "<span>" + csv + "</span>")}${button("add", "add", add, "<span>" + add + "</span>", 'class="primary"')}</div></div>
        <section class="hero"><div><strong>${byMark[0][1]} ${t("מתוך", "of")} ${map.length}</strong><small>${t("מיפויים שסומנו כתקינים", "Mappings marked passed")}</small></div>
        <div class="stats"><div class="lamps" aria-hidden="true">${lamps || "<i></i>"}</div><div class="legend">${byMark.map(([mark, n]) => `<span><i class="dot ${mark}"></i>${n} ${l[mark]}</span>`).join("")}</div></div></section>
        <section class="list">
          <div class="tabs">${Object.entries(this.tabs)
            .map(
              ([id, rows]) =>
                `<button type="button" data-cmd="tab" data-tab="${id}" aria-pressed="${id === this.tab}" class="${id === this.tab ? "active" : ""}">${tabNames[id]} <span class="qty">${rows.length}</span></button>`,
            )
            .join("")}</div>
          <div class="links-note"></div><div class="tools"><label>${icon("search")}<input id="search" type="search" value="${escape(this.search)}" placeholder="${search}" aria-label="${search}"></label>
          ${rooms.length ? `<select id="room" aria-label="${t("חדר", "Room")}">${opts([["", t("כל החדרים", "All rooms")], ...rooms.map((r) => [r, r])], this.room)}</select>` : ""}
          ${this.tab !== "observed" ? `<select id="filter" aria-label="${t("מצב", "Status")}">${opts([["", t("כל המצבים", "All statuses")], ...filters.map((k) => [k, l[k]])], this.filter)}</select>` : ""}</div>
          <p class="hint">${hints[this.tab]}</p><div id="rows"></div>
        </section>
        <footer><span>${t("הדוח מכסה רק את הרשימות כאן.", "The report covers only these lists.")} ${c.unhandled ? t("הודעות שלא פוענחו", "Unhandled messages") + " · " + c.unhandled : ""}</span>
        <a href="${settings}">${icon("settings")}${admin}</a></footer></div>`;
      this.list();
    }

    list() {
      const t = this.t.bind(this),
        l = this.labels();
      const term = this.search.trim().toLowerCase();
      const matches = (r) =>
        (!this.room || r.room === this.room) &&
        (!this.filter ||
          r.mark === this.filter ||
          r.scope === this.filter ||
          (this.filter === "unseen" && !r.seen)) &&
        [r.name, r.room, r.key, r.target?.name, r.entity, ...(r.signals || [])]
          .join(" ")
          .toLowerCase()
          .includes(term);
      this.visible = this.tabs[this.tab].filter(matches);
      const missing = this.tabs.expected.filter((x) => x.mark === "missing").length;
      const suggested = this.tabs.expected.filter((x) => x.suggested).length;
      const note = this.main.querySelector(".links-note");
      const counts =
        t("ברשימת האייפד", "iPad list") +
        " · " +
        missing +
        " " +
        t("ללא קישור", "unlinked") +
        " · " +
        suggested +
        " " +
        t(suggested === 1 ? "הצעה" : "הצעות", suggested === 1 ? "suggestion" : "suggestions");
      note.innerHTML = "";
      if (this.tab === "map" && (missing || suggested)) {
        note.innerHTML = `<button data-cmd="tab" data-tab="expected" type="button">${icon("link")}${counts}</button>`;
      } else if (this.tab === "expected" && this.tabs.expected.length) {
        const n = this.visible.filter((x) => x.suggested).length;
        const label = t("קישור הצעות", "Link suggestions") + " (" + n + ")";
        note.innerHTML = `<span>${counts}</span>${n ? button("match", "link", label, label) : ""}`;
      }
      const markup = this.visible
        .map((r, index) => {
          const glyph =
            { switch: "power", dimmer: "light", temp: "climate", temp10: "climate" }[r.kind] || r.kind;
          const expected = this.tab === "expected",
            observed = this.tab === "observed";
          const detail = expected
            ? r.target?.name || ""
            : r.key.startsWith("@")
              ? r.signals.length + " " + t("כתובות", "addresses")
              : r.key;
          const sub = [r.room, observed ? "" : l[r.scope], detail]
            .filter(Boolean)
            .map((s) => "<bdi>" + escape(s) + "</bdi>")
            .join(" · ");
          const feedback = expected
            ? r.target
              ? l[r.target.scope]
              : ""
            : r.seen
              ? t("משובים", "Reports") + " · " + r.seen
              : l.unseen;
          let actions;
          if (expected) {
            actions =
              button("open", "link", t("בחירת מיפוי", "Choose mapping")) +
              button("remove", "close", t("הסרה מהרשימה", "Remove from list"));
          } else if (observed) {
            actions = ["amx", "dynet"].includes(this.current.mode)
              ? button("open", "add", t("הוספת חיישן", "Add sensor"))
              : button("open", "info", t("פרטים", "Details"));
          } else {
            const disabled = !r.can_verify && r.mark !== "ok";
            actions = ["ok", "issue"]
              .map((mark) =>
                button(
                  mark,
                  mark === "ok" ? "check" : "flag",
                  disabled && mark === "ok"
                    ? t(
                        "נדרשת שליטה זמינה או חיווי מאומת",
                        "Requires available control or confirmed feedback",
                      )
                    : l[mark] + " · " + r.name,
                  "",
                  `class="${r.mark === mark ? mark : ""}" aria-pressed="${r.mark === mark}" ${disabled && mark === "ok" ? "disabled" : ""}`,
                ),
              )
              .join("");
          }
          return `<div class="row ${r.mark}" data-index="${index}">
          <span class="glyph">${icon(glyph)}</span>
          <div class="who"><button type="button" class="name" data-cmd="open"><bdi>${escape(r.name)}</bdi></button><small>${observed ? "" : sub}</small></div>
          <span class="feedback">${feedback}</span>
          <span class="badge ${r.mark === "linked" ? "ok" : r.mark === "missing" ? "issue" : r.mark}">${observed ? "" : l[r.mark]}</span>
          <div class="stamp">${actions}</div></div>`;
        })
        .join("");
      const empty = this.tabs[this.tab].length
        ? t("אין תוצאות מתאימות", "No matching results")
        : this.tab === "map"
          ? t(
              "עדיין אין מיפויים. פתחו את ניהול החיבור לייבוא קובץ או להוספה ידנית.",
              "No mappings yet. Open connection settings to import or add one.",
            )
          : this.tab === "expected"
            ? t(
                "הוסיפו את שמות הפעולות שמופיעות באייפד כדי לאתר חוסרים.",
                "Add the actions you see on the iPad to check for gaps.",
              )
            : t(
                "אין כרגע משוב ללא מיפוי. פעולות שאינן מחזירות משוב לא יופיעו כאן.",
                "No recent unmapped signals. Actions without feedback will not appear here.",
              );
      this.main.querySelector("#rows").innerHTML =
        markup ||
        `<div class="empty">${icon("info")}<p>${empty}</p>${this.tab === "expected" ? button("add", "add", t("הוספה", "Add"), t("הוספה", "Add")) : ""}</div>`;
    }
    handle(btn) {
      if (!btn || btn.disabled) return;
      const cmd = btn.dataset.cmd;
      const t = this.t.bind(this);
      if (cmd === "menu") return this.emit("hass-toggle-menu", {});
      if (cmd === "cancel") return this.modal.close();
      if (this.busy) return;
      if (cmd === "refresh") return this.load(this.current?.entry_id, true);
      if (cmd === "lang") {
        this.en = !this.en;
        this.root.querySelector(".toast").hidden = true;
        this.render();
        return;
      }
      if (cmd === "tab") {
        this.reset(btn.dataset.tab);
        this.render();
        return;
      }
      if (cmd === "learn") return this.openLearning();
      if (cmd === "csv") return this.report();
      const r = this.visible?.[btn.closest(".row")?.dataset.index];
      if (cmd === "ok" || cmd === "issue")
        return this.save({ action: "mark", key: r.key, mark: r.mark === cmd ? "pending" : cmd });
      if (cmd === "match") {
        const selected = this.visible.filter((item) => item.suggested);
        const matches = selected
          .map(
            (row) =>
              `<div><bdi>${escape(row.name)}</bdi><small>${[row.room, row.target.name, row.key]
                .filter(Boolean)
                .map((x) => "<bdi>" + escape(x) + "</bdi>")
                .join(" · ")}</small></div>`,
          )
          .join("");
        return this.ask(
          t("אישור קישורים", "Review matches"),
          t(
            "בדקו את ההתאמות. פעולה זו מקשרת שמות בלבד ואינה מאשרת שליטה או מסמנת בדיקות כתקינות.",
            "Review these names. Linking does not enable controls or mark tests as passed.",
          ),
          `<div class="matches">${matches}</div>`,
          () => ({ action: "match", labels: selected.map((x) => x.name) }),
          t("קישור", "Link") + " (" + selected.length + ")",
        );
      }
      if (cmd === "add") {
        return this.ask(
          t("פעולות מהאייפד", "iPad actions"),
          t(
            "הקלידו או הדביקו שם אחד בכל שורה, עד 512 שמות. אין להוסיף פרטי גישה.",
            "Enter or paste one action per line, up to 512 names. Exclude access details.",
          ),
          `<textarea required rows="6" id="value" placeholder="${t("סלון · תריס&#10;מזגן", "Living room · Blinds&#10;AC")}"></textarea>`,
          (value) => ({
            action: "add",
            labels: value
              .split(/\r?\n/)
              .map((s) => s.trim())
              .filter(Boolean),
          }),
        );
      }
      if (cmd === "remove") {
        return this.ask(
          r.name,
          t("להסיר מרשימת האייפד? המיפויים יישמרו.", "Remove from the iPad list? Mappings are kept."),
          "",
          () => ({ action: "remove", name: r.name }),
          t("הסרה", "Remove"),
        );
      }
      if (cmd !== "open") return;
      if (this.tab === "expected") {
        const items = this.tabs.map.map((m) => [
          m.key,
          [m.room, m.name, m.key].filter(Boolean).join(" · "),
        ]);
        return this.ask(
          r.name,
          t(
            "בחרו את הפעולה המתאימה. הקישור לא מפעיל את המכשיר.",
            "Choose the corresponding function. Linking does not operate the device.",
          ),
          `<select id="value">${opts([["", t("ללא קישור", "Unlinked")], ...items], r.key)}</select>`,
          (key) => ({ action: "link", name: r.name, key }),
        );
      }
      if (r.scope === "observed" && ["amx", "dynet"].includes(this.current.mode)) {
        return this.ask(
          r.name,
          t(
            "תנו שם לחיישן לקריאה בלבד. למתן הרשאת שליטה פתחו את ניהול החיבור.",
            "Name the new read-only sensor. Controls require approval in connection settings.",
          ),
          `<input id="value" maxlength="75" required value="${escape(r.name)}">`,
          (name) => ({ action: "adopt", key: r.key, name }),
        );
      }
      if (r.entity) return this.emit("hass-more-info", { entityId: r.entity });
      this.ask(r.name, r.signals.join(" · "), "");
    }
    emit(name, detail) {
      this.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true }));
    }
    ask(title, note, input, edit, label = this.t("שמירה", "Save")) {
      const cancel = edit ? this.t("ביטול", "Cancel") : this.t("סגירה", "Close");
      this.modal.innerHTML = `<form><h2 id="dialog-title">${escape(title)}</h2><p id="note">${escape(note)}</p>${input}<small role="alert"></small>
        <div class="links"><button type="button" data-cmd="cancel">${cancel}</button>
        ${edit ? `<button type="submit" class="primary">${label}</button>` : ""}</div></form>`;
      this.modal.setAttribute("aria-labelledby", "dialog-title");
      const value = this.modal.querySelector("#value");
      value?.setAttribute("aria-labelledby", "dialog-title note");
      this.modal.querySelector("form").onsubmit = (event) => {
        event.preventDefault();
        if (edit) this.save(edit(value?.value));
      };
      this.modal.showModal();
      value?.focus();
    }
    report() {
      const rows = [
        [
          "mode",
          "list",
          "name",
          "room",
          "address",
          "scope",
          "reports",
          "manual_test",
          "match",
          "linked_name",
          "entity_id",
        ],
      ];
      for (const [tab, items] of Object.entries(this.tabs)) {
        for (const item of items) {
          const r = tab === "expected" ? item.target : item;
          rows.push([
            this.current.mode,
            tab,
            item.name,
            item.room,
            r?.signals.join(" | "),
            r?.scope,
            r?.seen,
            r && r.scope !== "observed" ? r.mark : "",
            tab === "expected" ? item.mark : "",
            item.target?.name,
            r?.entity,
          ]);
        }
      }
      const cell = (value) => {
        const s = String(value ?? "");
        return '"' + (/^\s*[=+@-]/.test(s) ? "'" : "") + s.replace(/"/g, '""') + '"';
      };
      const payload = "\ufeff" + rows.map((row) => row.map(cell).join(",")).join("\r\n");
      const a = document.createElement("a");
      a.download =
        "amx-dynet-" + this.current.mode + "-" + new Date().toISOString().slice(0, 10) + ".csv";
      a.href = URL.createObjectURL(new Blob([payload], { type: "text/csv;charset=utf-8" }));
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    }
  }
  customElements.define(el, Review);
})();
