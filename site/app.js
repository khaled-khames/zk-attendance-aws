/* ZKTeco cloud attendance dashboard — no framework, no build step.
 * Auth: Amazon Cognito (USER_PASSWORD_AUTH from the browser, public client, no secret).
 * Data: API Gateway HTTP API with a Cognito JWT authorizer. */
(() => {
  "use strict";
  const CFG = window.APP_CONFIG || {};
  const app = document.getElementById("app");
  const DAYS = [0, 1, 2, 3, 4, 5, 6]; // Python weekday: Mon=0 .. Sun=6

  // ------------------------------------------------------------------ i18n
  const T = {
    ar: {
      dir: "rtl", other: "English",
      title: "حضور",
      tagline: "ربط مجاني لأجهزة البصمة ZKTeco بالسحابة",
      pitch: "يرسل الجهاز كل بصمة لحظيًا إلى السحابة، دون برنامج BioTime، ودون حاسوب في المكتب، ودون عنوان IP ثابت.",
      bullets: ["بروتوكول ADMS الأصلي لأجهزة ZKTeco، ويعمل مع الأجهزة القديمة عبر HTTP", "قوالب البصمة لا تغادر الجهاز، التزامًا بنظام حماية البيانات الشخصية", "حساب الحضور والتأخير والغياب تلقائيًا كل ليلة", "إضافة الموظفين وحذفهم وإعادة تشغيل الجهاز عن بُعد"],
      built: "بُني على AWS دون خوادم: Lambda وDynamoDB وCloudFront وCognito، وبالبنية ككود عبر Terraform.",
      signin: "تسجيل الدخول", signinSub: "ادخل إلى لوحة شركتك.",
      demoTitle: "جرّب النسخة التجريبية", demoText: "شركة وهمية فيها 22 موظفًا وثلاثة أجهزة محاكاة ترسل بصمات على مدار الساعة.",
      demoBtn: "الدخول إلى النسخة التجريبية",
      email: "البريد الإلكتروني", password: "كلمة المرور", company: "اسم الشركة", code: "رمز التحقق",
      noAccount: "ليس لديك حساب؟", createAccount: "أنشئ حسابًا مجانيًا", haveAccount: "لديك حساب؟",
      signup: "إنشاء حساب", signupSub: "تحصل شركتك على مساحة مستقلة لا يراها غيرها.",
      confirm: "تأكيد البريد", confirmSub: "أرسلنا رمز تحقق إلى بريدك.",
      pwHint: "8 أحرف على الأقل، وتتضمن حرفًا كبيرًا وصغيرًا ورقمًا.",
      overview: "اليوم", attendance: "الحضور", employees: "الموظفون", devices: "الأجهزة",
      signout: "تسجيل الخروج", demoBanner: "أنت في النسخة التجريبية: البيانات وهمية، وتصل بصمات جديدة كل خمس دقائق.",
      present: "حاضر", late: "متأخر", absent: "غائب", missing_checkout: "بلا بصمة خروج", off: "إجازة",
      not_yet: "لم يحضر بعد", upcoming: "لم تبدأ ورديته", worked_day_off: "عمل في إجازته", no_shift: "بلا وردية",
      devicesOnline: "أجهزة متصلة", recent: "آخر البصمات", noPunches: "لا توجد بصمات اليوم بعد.",
      checkIn: "دخول", checkOut: "خروج", via: { fingerprint: "بصمة", face: "وجه", card: "بطاقة", password: "رمز" },
      employee: "الموظف", shift: "الوردية", in: "الدخول", out: "الخروج", lateM: "تأخير", early: "انصراف مبكر",
      overtime: "إضافي", worked: "ساعات العمل", status: "الحالة", all: "الكل", exportCsv: "تصدير CSV",
      live: "يُحسب لحظيًا", final: "مُعتمد ليلًا", minutes: "د",
      pin: "الرقم", daysOff: "أيام الإجازة", device: "الجهاز", edit: "تعديل", save: "حفظ", cancel: "إلغاء",
      start: "بداية الوردية", end: "نهاية الوردية", grace: "سماحية التأخير (دقائق)",
      addToDevice: "إضافة إلى جهاز", removeFromDevice: "حذف من جهاز", chooseDevice: "اختر الجهاز",
      dayNames: ["الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
      online: "متصل", offline: "غير متصل", lastSeen: "آخر اتصال", never: "لم يتصل بعد",
      reboot: "إعادة تشغيل", check: "مزامنة", history: "آخر الأوامر", noCmds: "لم تُرسل أوامر بعد.",
      claimTitle: "ربط جهاز جديد", sn: "الرقم التسلسلي (SN)", deviceName: "اسم الجهاز", claim: "ربط الجهاز",
      howto: "طريقة الربط", howtoSteps: ["في الجهاز افتح: COMM ← Cloud Server Setting (أو ADMS).", "عنوان الخادم: ", "المنفذ 80، وأوقف HTTPS في الأجهزة القديمة.", "بعد دقيقة اكتب الرقم التسلسلي هنا واضغط «ربط الجهاز»."],
      sent: "أُرسل الأمر، وسينفذه الجهاز في اتصاله القادم.", saved: "حُفظ.", claimed: "رُبط الجهاز.",
      cmdStatus: { PENDING: "بانتظار الجهاز", SENT: "أُرسل", DONE: "نُفذ", FAILED: "فشل" },
      errors: { device_never_connected: "لم يتصل هذا الجهاز بالخادم بعد. اضبط عنوان الخادم في الجهاز أولًا.", device_owned_by_another_company: "هذا الجهاز مربوط بشركة أخرى.", demo_read_only: "ربط الأجهزة غير متاح في النسخة التجريبية.", invalid_sn: "الرقم التسلسلي غير صحيح.", NotAuthorizedException: "البريد أو كلمة المرور غير صحيحة.", UsernameExistsException: "هذا البريد مسجل مسبقًا.", InvalidPasswordException: "كلمة المرور لا تستوفي الشروط.", CodeMismatchException: "رمز التحقق غير صحيح.", UserNotConfirmedException: "لم يُؤكد البريد بعد.", generic: "حدث خطأ، حاول مرة أخرى." },
      firstRun: "لا توجد أجهزة بعد. اربط أول جهاز من صفحة الأجهزة.",
    },
    en: {
      dir: "ltr", other: "العربية",
      title: "Hudoor",
      tagline: "Free cloud integration for ZKTeco attendance devices",
      pitch: "Every punch reaches the cloud in real time: no BioTime licence, no office PC, no static IP.",
      bullets: ["ZKTeco's own ADMS protocol, including old HTTP-only devices", "Fingerprint templates never leave the device (Saudi PDPL)", "Lateness, absence and overtime calculated every night", "Add or remove employees and reboot devices remotely"],
      built: "Serverless on AWS: Lambda, DynamoDB, CloudFront and Cognito, all infrastructure as code with Terraform.",
      signin: "Sign in", signinSub: "Open your company's dashboard.",
      demoTitle: "Try the live demo", demoText: "A fictional company with 22 employees and three simulated devices punching around the clock.",
      demoBtn: "Open the demo",
      email: "Email", password: "Password", company: "Company name", code: "Verification code",
      noAccount: "No account?", createAccount: "Create a free account", haveAccount: "Have an account?",
      signup: "Create account", signupSub: "Your company gets its own isolated space.",
      confirm: "Confirm email", confirmSub: "We sent a code to your email.",
      pwHint: "At least 8 characters with upper case, lower case and a number.",
      overview: "Today", attendance: "Attendance", employees: "Employees", devices: "Devices",
      signout: "Sign out", demoBanner: "You're in the demo: the data is fictional and new punches arrive every five minutes.",
      present: "Present", late: "Late", absent: "Absent", missing_checkout: "No check-out", off: "Day off",
      not_yet: "Not in yet", upcoming: "Shift not started", worked_day_off: "Worked day off", no_shift: "No shift",
      devicesOnline: "Devices online", recent: "Latest punches", noPunches: "No punches yet today.",
      checkIn: "In", checkOut: "Out", via: { fingerprint: "finger", face: "face", card: "card", password: "PIN" },
      employee: "Employee", shift: "Shift", in: "In", out: "Out", lateM: "Late", early: "Left early",
      overtime: "Overtime", worked: "Worked", status: "Status", all: "All", exportCsv: "Export CSV",
      live: "Live", final: "Finalised overnight", minutes: "m",
      pin: "No.", daysOff: "Days off", device: "Device", edit: "Edit", save: "Save", cancel: "Cancel",
      start: "Shift start", end: "Shift end", grace: "Grace period (minutes)",
      addToDevice: "Add to device", removeFromDevice: "Remove from device", chooseDevice: "Choose device",
      dayNames: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
      online: "Online", offline: "Offline", lastSeen: "Last seen", never: "Never connected",
      reboot: "Reboot", check: "Sync", history: "Recent commands", noCmds: "No commands sent yet.",
      claimTitle: "Connect a new device", sn: "Serial number (SN)", deviceName: "Device name", claim: "Connect device",
      howto: "How to connect", howtoSteps: ["On the device open COMM → Cloud Server Setting (or ADMS).", "Server address: ", "Port 80, HTTPS off on older devices.", "After a minute, enter the serial number here and press Connect."],
      sent: "Command queued; the device runs it on its next poll.", saved: "Saved.", claimed: "Device connected.",
      cmdStatus: { PENDING: "Waiting", SENT: "Sent", DONE: "Done", FAILED: "Failed" },
      errors: { device_never_connected: "This device hasn't contacted the server yet. Set the server address on the device first.", device_owned_by_another_company: "This device belongs to another company.", demo_read_only: "Connecting devices is disabled in the demo.", invalid_sn: "Invalid serial number.", NotAuthorizedException: "Wrong email or password.", UsernameExistsException: "That email is already registered.", InvalidPasswordException: "Password doesn't meet the rules.", CodeMismatchException: "Wrong code.", UserNotConfirmedException: "Email not confirmed yet.", generic: "Something went wrong. Try again." },
      firstRun: "No devices yet. Connect your first one from the Devices page.",
    },
  };
  const store = {
    get(k) { try { return sessionStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { sessionStorage.setItem(k, v); } catch { /* private mode */ } },
    del(k) { try { sessionStorage.removeItem(k); } catch { /* ignore */ } },
    lang() { try { return localStorage.getItem("lang") || "ar"; } catch { return "ar"; } },
    setLang(l) { try { localStorage.setItem("lang", l); } catch { /* ignore */ } },
  };
  let lang = store.lang();
  let t = T[lang];
  const state = { tokens: null, me: null, timer: null, empty: null };

  function setLang(l) {
    lang = l; t = T[l]; store.setLang(l);
    document.documentElement.lang = l; document.documentElement.dir = t.dir;
    route();
  }

  // ------------------------------------------------------------------ helpers
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const h = (html) => { const d = document.createElement("template"); d.innerHTML = html.trim(); return d.content; };
  const fmtMin = (m) => (m ? (m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}` : `${m}${t.minutes}`) : "—");
  const initials = (n, pin) => (n || pin || "?").trim().split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  const today = () => new Date(Date.now() + 3 * 3600e3).toISOString().slice(0, 10); // Asia/Riyadh
  const chip = (s) => `<span class="chip s-${esc(s)}"><span class="dot" style="background:currentColor"></span>${esc(t[s] || s)}</span>`;
  function rel(iso) {
    if (!iso) return t.never;
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    const f = new Intl.RelativeTimeFormat(lang, { numeric: "auto" });
    if (s < 60) return f.format(-Math.round(s), "second");
    if (s < 3600) return f.format(-Math.round(s / 60), "minute");
    if (s < 86400) return f.format(-Math.round(s / 3600), "hour");
    return f.format(-Math.round(s / 86400), "day");
  }
  function toast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg; el.hidden = false;
    clearTimeout(el._t); el._t = setTimeout(() => { el.hidden = true; }, 3500);
  }
  const errText = (code) => t.errors[code] || t.errors.generic;

  // ------------------------------------------------------------------ Cognito
  async function cognito(target, body) {
    const r = await fetch(`https://cognito-idp.${CFG.region}.amazonaws.com/`, {
      method: "POST",
      headers: { "Content-Type": "application/x-amz-json-1.1", "X-Amz-Target": `AWSCognitoIdentityProviderService.${target}` },
      body: JSON.stringify({ ClientId: CFG.clientId, ...body }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error((data.__type || "generic").split("#").pop()); throw e; }
    return data;
  }
  async function signIn(email, password) {
    const d = await cognito("InitiateAuth", { AuthFlow: "USER_PASSWORD_AUTH", AuthParameters: { USERNAME: email, PASSWORD: password } });
    saveTokens(d.AuthenticationResult);
  }
  function saveTokens(a) {
    state.tokens = { id: a.IdToken, refresh: a.RefreshToken || state.tokens?.refresh, exp: Date.now() + (a.ExpiresIn - 60) * 1000 };
    store.set("tokens", JSON.stringify(state.tokens));
  }
  async function idToken() {
    if (!state.tokens) return null;
    if (Date.now() < state.tokens.exp) return state.tokens.id;
    try {
      const d = await cognito("InitiateAuth", { AuthFlow: "REFRESH_TOKEN_AUTH", AuthParameters: { REFRESH_TOKEN: state.tokens.refresh } });
      saveTokens(d.AuthenticationResult); return state.tokens.id;
    } catch { signOut(); return null; }
  }
  function signOut() {
    state.tokens = null; state.me = null; store.del("tokens");
    clearInterval(state.timer); location.hash = "#/login"; route();
  }

  // ------------------------------------------------------------------ API
  async function api(path, opts = {}) {
    const tok = await idToken();
    if (!tok) throw new Error("auth");
    const r = await fetch(`${CFG.apiUrl}${path}`, {
      method: opts.method || "GET",
      headers: { Authorization: `Bearer ${tok}`, ...(opts.body ? { "Content-Type": "application/json" } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    if (r.status === 401) { signOut(); throw new Error("auth"); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "generic");
    return data;
  }

  // ------------------------------------------------------------------ auth screens
  function authLayout(inner) {
    return `<div class="auth">
      <aside class="auth-aside">
        <div>
          <div class="brand" style="padding:0 0 28px;color:#fff"><span class="brand-mark">✓</span><span>${esc(t.title)}<small style="color:#8fb8b1">ZKTeco · ADMS · AWS</small></span></div>
          <h1>${esc(t.tagline)}</h1>
          <p>${esc(t.pitch)}</p>
          <ul>${t.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
        </div>
        <small>${esc(t.built)} · <a href="https://github.com/khaled-khames/zk-attendance-aws" style="color:#5eead4">GitHub</a></small>
      </aside>
      <main class="auth-main"><div class="auth-card">
        <div style="display:flex;justify-content:flex-end;margin-bottom:24px"><button class="link" data-lang>${esc(t.other)}</button></div>
        ${inner}
      </div></main></div>`;
  }
  function bindLang(root) { root.querySelectorAll("[data-lang]").forEach((b) => b.addEventListener("click", () => setLang(lang === "ar" ? "en" : "ar"))); }

  function renderLogin() {
    app.innerHTML = authLayout(`
      <h2>${esc(t.signin)}</h2><p class="sub">${esc(t.signinSub)}</p>
      <div class="demo-box"><strong>${esc(t.demoTitle)}</strong><p>${esc(t.demoText)}</p>
        <button class="btn primary block" id="demo">${esc(t.demoBtn)}</button></div>
      <form id="f" novalidate>
        <div class="field"><label for="em">${esc(t.email)}</label><input id="em" type="email" autocomplete="username" required></div>
        <div class="field"><label for="pw">${esc(t.password)}</label><input id="pw" type="password" autocomplete="current-password" required></div>
        <div class="err" id="err"></div>
        <button class="btn block" type="submit">${esc(t.signin)}</button>
      </form>
      <p style="margin-top:18px;color:var(--ink-2)">${esc(t.noAccount)} <button class="link" id="go-signup">${esc(t.createAccount)}</button></p>`);
    bindLang(app);
    const err = app.querySelector("#err");
    const go = async (email, pw, btn) => {
      btn.disabled = true; err.textContent = "";
      try { await signIn(email, pw); location.hash = "#/overview"; route(); }
      catch (e) {
        if (e.message === "UserNotConfirmedException") { store.set("pending", email); location.hash = "#/confirm"; route(); return; }
        err.textContent = errText(e.message);
      } finally { btn.disabled = false; }
    };
    app.querySelector("#demo").addEventListener("click", (e) => go(CFG.demoUser, CFG.demoPassword, e.currentTarget));
    app.querySelector("#f").addEventListener("submit", (e) => { e.preventDefault(); go(app.querySelector("#em").value.trim(), app.querySelector("#pw").value, e.submitter); });
    app.querySelector("#go-signup").addEventListener("click", () => { location.hash = "#/signup"; route(); });
  }

  function renderSignup() {
    app.innerHTML = authLayout(`
      <h2>${esc(t.signup)}</h2><p class="sub">${esc(t.signupSub)}</p>
      <form id="f" novalidate>
        <div class="field"><label for="co">${esc(t.company)}</label><input id="co" required maxlength="80"></div>
        <div class="field"><label for="em">${esc(t.email)}</label><input id="em" type="email" autocomplete="username" required></div>
        <div class="field"><label for="pw">${esc(t.password)}</label><input id="pw" type="password" autocomplete="new-password" required><small style="color:var(--ink-3)">${esc(t.pwHint)}</small></div>
        <div class="err" id="err"></div>
        <button class="btn primary block" type="submit">${esc(t.signup)}</button>
      </form>
      <p style="margin-top:18px;color:var(--ink-2)">${esc(t.haveAccount)} <button class="link" id="go-login">${esc(t.signin)}</button></p>`);
    bindLang(app);
    app.querySelector("#go-login").addEventListener("click", () => { location.hash = "#/login"; route(); });
    app.querySelector("#f").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = e.submitter; btn.disabled = true;
      const email = app.querySelector("#em").value.trim(), pw = app.querySelector("#pw").value;
      try {
        await cognito("SignUp", { Username: email, Password: pw, UserAttributes: [{ Name: "email", Value: email }, { Name: "custom:company", Value: app.querySelector("#co").value.trim() }] });
        store.set("pending", email); store.set("pendingPw", pw); location.hash = "#/confirm"; route();
      } catch (er) { app.querySelector("#err").textContent = errText(er.message); }
      finally { btn.disabled = false; }
    });
  }

  function renderConfirm() {
    const email = store.get("pending") || "";
    app.innerHTML = authLayout(`
      <h2>${esc(t.confirm)}</h2><p class="sub">${esc(t.confirmSub)} <span class="mono">${esc(email)}</span></p>
      <form id="f"><div class="field"><label for="cd">${esc(t.code)}</label><input id="cd" inputmode="numeric" autocomplete="one-time-code" required></div>
      <div class="err" id="err"></div><button class="btn primary block" type="submit">${esc(t.confirm)}</button></form>`);
    bindLang(app);
    app.querySelector("#f").addEventListener("submit", async (e) => {
      e.preventDefault(); const btn = e.submitter; btn.disabled = true;
      try {
        await cognito("ConfirmSignUp", { Username: email, ConfirmationCode: app.querySelector("#cd").value.trim() });
        const pw = store.get("pendingPw"); store.del("pendingPw"); store.del("pending");
        if (pw) { await signIn(email, pw); location.hash = "#/devices"; } else { location.hash = "#/login"; }
        route();
      } catch (er) { app.querySelector("#err").textContent = errText(er.message); }
      finally { btn.disabled = false; }
    });
  }

  // ------------------------------------------------------------------ shell
  const ICONS = {
    overview: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    attendance: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>',
    employees: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.9.8 3.1 2.6 3.5 5.2"/></svg>',
    devices: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="5" y="2.5" width="14" height="19" rx="2.5"/><path d="M9 7.5h6M12 17.5h.01"/><circle cx="12" cy="12.5" r="2.2"/></svg>',
  };
  function shell(page, content) {
    const nav = ["overview", "attendance", "employees", "devices"].map((p) =>
      `<a href="#/${p}" ${p === page ? 'aria-current="page"' : ""}>${ICONS[p]}<span>${esc(t[p])}</span></a>`).join("");
    app.innerHTML = `<div class="shell">
      <aside class="side">
        <div class="brand"><span class="brand-mark">✓</span><span>${esc(state.me?.company || t.title)}<small>${esc(t.title)} · ZKTeco Cloud</small></span></div>
        <nav class="nav">${nav}</nav>
        <div class="side-foot"><span class="who">${esc(state.me?.email || "")}</span>
          <button class="link" data-lang style="text-align:start">${esc(t.other)}</button>
          <button class="link" id="out" style="text-align:start">${esc(t.signout)}</button></div>
      </aside>
      <main class="main" id="main">${state.me?.demo ? `<div class="banner">${esc(t.demoBanner)}</div>` : ""}<div id="page"><p class="skeleton">…</p></div></main>
    </div>`;
    bindLang(app);
    app.querySelector("#out").addEventListener("click", signOut);
    const el = app.querySelector("#page");
    if (content) el.replaceChildren(content);
    return el;
  }

  // ------------------------------------------------------------------ pages
  async function pageOverview(el) {
    const d = await api("/api/overview");
    const c = d.summary.counts || {};
    const on = d.devices.filter((x) => x.online).length;
    const tile = (k, color) => `<div class="tile"><div class="label"><span class="dot" style="background:${color}"></span>${esc(t[k])}</div><div class="value num">${c[k] || 0}</div></div>`;
    const via = (v) => t.via[v] || v || "";
    el.innerHTML = `
      <div class="page-head"><div><h1>${esc(t.overview)}</h1><p class="sub num">${esc(d.day)}</p></div></div>
      ${d.devices.length ? "" : `<div class="banner">${esc(t.firstRun)}</div>`}
      <div class="tiles">
        ${tile("present", "var(--ok)")}${tile("late", "var(--warn)")}${tile("not_yet", "var(--info)")}${tile("absent", "var(--bad)")}
        <div class="tile"><div class="label">${esc(t.devicesOnline)}</div><div class="value num">${on}/${d.devices.length}</div></div>
      </div>
      <div class="grid-2">
        <section class="card"><div class="card-head"><h2>${esc(t.recent)}</h2><span class="chip s-present"><span class="dot" style="background:currentColor"></span>${esc(t.live)}</span></div>
          <div class="card-body">${d.recent.length ? `<ul class="feed">${d.recent.map((p) => `
            <li><span class="avatar">${esc(initials(p.name, p.pin))}</span>
              <span><strong>${esc(p.name || "#" + p.pin)}</strong><div class="meta">${esc(+p.state === 1 ? t.checkOut : t.checkIn)} · ${esc(via(p.verify))} · <span class="mono">${esc(p.device)}</span></div></span>
              <span class="num">${esc(p.time.slice(11, 16))}</span></li>`).join("")}</ul>` : `<div class="empty">${esc(t.noPunches)}</div>`}</div></section>
        <section class="card"><div class="card-head"><h2>${esc(t.devices)}</h2><a class="link" href="#/devices">→</a></div>
          <div class="card-body"><ul class="feed">${d.devices.map((x) => `
            <li><span class="dot" style="background:${x.online ? "var(--ok)" : "#c3cbc7"}"></span>
              <span><strong>${esc(x.name)}</strong><div class="meta mono">${esc(x.sn)}</div></span>
              <span class="meta">${esc(rel(x.last_seen))}</span></li>`).join("")}</ul></div></section>
      </div>`;
  }

  async function pageAttendance(el, params) {
    const day = params.get("date") || today();
    const d = await api(`/api/attendance?date=${encodeURIComponent(day)}`);
    const emps = (await api("/api/employees")).employees;
    const shiftOf = Object.fromEntries(emps.map((e) => [e.pin, e.shift_start ? `${e.shift_start}–${e.shift_end}` : "—"]));
    const statuses = Object.keys(d.summary.counts || {});
    let filter = params.get("s") || "all";
    const shift = (n) => { const x = new Date(day + "T12:00:00Z"); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
    const rows = () => d.rows.filter((r) => filter === "all" || r.status === filter);
    const draw = () => {
      el.querySelector("tbody").innerHTML = rows().map((r) => `<tr>
        <td><strong>${esc(r.name || "—")}</strong> <span class="muted mono">#${esc(r.pin)}</span></td>
        <td class="num muted">${esc(shiftOf[r.pin] || "—")}</td>
        <td class="num">${esc(r.check_in || "—")}</td><td class="num">${esc(r.check_out || "—")}</td>
        <td class="num">${esc(fmtMin(r.late_minutes))}</td><td class="num">${esc(fmtMin(r.early_leave_minutes))}</td>
        <td class="num">${esc(fmtMin(r.overtime_minutes))}</td><td class="num">${esc(fmtMin(r.worked_minutes))}</td>
        <td>${chip(r.status)}</td></tr>`).join("") || `<tr><td colspan="9" class="empty">—</td></tr>`;
      el.querySelectorAll(".filters button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.s === filter)));
    };
    el.innerHTML = `
      <div class="page-head"><div><h1>${esc(t.attendance)}</h1><p class="sub">${esc(d.live ? t.live : t.final)}</p></div>
        <div class="date-nav">
          <button class="btn sm" data-d="${shift(-1)}" aria-label="prev">${lang === "ar" ? "→" : "←"}</button>
          <input type="date" value="${esc(day)}" max="${today()}" aria-label="date">
          <button class="btn sm" data-d="${shift(1)}" ${day >= today() ? "disabled" : ""} aria-label="next">${lang === "ar" ? "←" : "→"}</button>
          <button class="btn sm" id="csv">${esc(t.exportCsv)}</button></div></div>
      <section class="card">
        <div class="filters"><button data-s="all">${esc(t.all)} <span class="num">${d.rows.length}</span></button>${statuses.map((s) => `<button data-s="${esc(s)}">${esc(t[s] || s)} <span class="num">${d.summary.counts[s]}</span></button>`).join("")}</div>
        <div class="table-wrap"><table><thead><tr><th>${esc(t.employee)}</th><th>${esc(t.shift)}</th><th>${esc(t.in)}</th><th>${esc(t.out)}</th><th>${esc(t.lateM)}</th><th>${esc(t.early)}</th><th>${esc(t.overtime)}</th><th>${esc(t.worked)}</th><th>${esc(t.status)}</th></tr></thead><tbody></tbody></table></div>
      </section>`;
    draw();
    el.querySelectorAll("[data-d]").forEach((b) => b.addEventListener("click", () => { location.hash = `#/attendance?date=${b.dataset.d}`; }));
    el.querySelector("input[type=date]").addEventListener("change", (e) => { if (e.target.value) location.hash = `#/attendance?date=${e.target.value}`; });
    el.querySelectorAll(".filters button").forEach((b) => b.addEventListener("click", () => { filter = b.dataset.s; draw(); }));
    el.querySelector("#csv").addEventListener("click", () => {
      const head = ["pin", "name", "shift", "check_in", "check_out", "late_minutes", "early_leave_minutes", "overtime_minutes", "worked_minutes", "status"];
      const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
      const csv = [head.join(","), ...rows().map((r) => [r.pin, r.name, shiftOf[r.pin], r.check_in, r.check_out, r.late_minutes || 0, r.early_leave_minutes || 0, r.overtime_minutes || 0, r.worked_minutes || 0, r.status].map(q).join(","))].join("\n");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" }));
      a.download = `attendance-${day}.csv`; a.click(); URL.revokeObjectURL(a.href);
    });
  }

  async function pageEmployees(el) {
    const [{ employees }, { devices }] = await Promise.all([api("/api/employees"), api("/api/devices")]);
    const off = (e) => (e.days_off || []).map((i) => t.dayNames[i]).join("، ") || "—";
    el.innerHTML = `
      <div class="page-head"><div><h1>${esc(t.employees)}</h1><p class="sub num">${employees.length}</p></div></div>
      <section class="card"><div class="table-wrap"><table><thead><tr><th>${esc(t.pin)}</th><th>${esc(t.employee)}</th><th>${esc(t.shift)}</th><th>${esc(t.daysOff)}</th><th>${esc(t.device)}</th><th></th></tr></thead>
      <tbody>${employees.map((e) => `<tr><td class="num">${esc(e.pin)}</td><td><strong>${esc(e.name || "—")}</strong></td>
        <td class="num">${e.shift_start ? esc(`${e.shift_start}–${e.shift_end}`) : "—"}</td><td>${esc(off(e))}</td>
        <td class="mono muted">${esc(e.seen_on || "—")}</td><td><button class="btn sm" data-pin="${esc(e.pin)}">${esc(t.edit)}</button></td></tr>`).join("")}</tbody></table></div></section>`;
    el.querySelectorAll("[data-pin]").forEach((b) => b.addEventListener("click", () => editEmployee(employees.find((e) => e.pin === b.dataset.pin), devices)));
  }

  function editEmployee(e, devices) {
    const dlg = document.createElement("dialog");
    dlg.innerHTML = `<form method="dialog">
      <h2>${esc(e.name || "#" + e.pin)} <span class="muted mono" style="font-size:14px">#${esc(e.pin)}</span></h2>
      <div class="field"><label>${esc(t.employee)}</label><input name="name" value="${esc(e.name || "")}" maxlength="60"></div>
      <div class="row"><div class="field"><label>${esc(t.start)}</label><input name="start" type="time" value="${esc(e.shift_start || "")}"></div>
        <div class="field"><label>${esc(t.end)}</label><input name="end" type="time" value="${esc(e.shift_end || "")}"></div></div>
      <div class="field"><label>${esc(t.daysOff)}</label><div class="days">${DAYS.map((i) => `<label><input type="checkbox" name="off" value="${i}" ${(e.days_off || []).includes(i) ? "checked" : ""}>${esc(t.dayNames[i])}</label>`).join("")}</div></div>
      <div class="field"><label>${esc(t.grace)}</label><input name="grace" type="number" min="0" max="120" value="${esc(e.grace_minutes ?? 10)}"></div>
      <div class="field"><label>${esc(t.chooseDevice)}</label><select name="dev">${devices.map((d) => `<option value="${esc(d.sn)}">${esc(d.name)} (${esc(d.sn)})</option>`).join("")}</select></div>
      <div class="dialog-actions"><div class="grp"><button class="btn sm" value="add">${esc(t.addToDevice)}</button><button class="btn sm danger" value="del">${esc(t.removeFromDevice)}</button></div>
        <div class="grp"><button class="btn sm" value="cancel">${esc(t.cancel)}</button><button class="btn sm primary" value="save">${esc(t.save)}</button></div></div>
    </form>`;
    document.body.append(dlg);
    dlg.addEventListener("close", async () => {
      const f = dlg.querySelector("form"); const v = dlg.returnValue; dlg.remove();
      try {
        if (v === "save") {
          const body = { name: f.name.value.trim(), days_off: [...f.querySelectorAll("[name=off]:checked")].map((x) => +x.value), grace_minutes: +f.grace.value || 0 };
          if (f.start.value && f.end.value) { body.shift_start = f.start.value; body.shift_end = f.end.value; }
          await api(`/api/employees/${encodeURIComponent(e.pin)}`, { method: "PUT", body }); toast(t.saved); route();
        } else if ((v === "add" || v === "del") && f.dev.value) {
          await api(`/api/devices/${encodeURIComponent(f.dev.value)}/commands`, { method: "POST", body: v === "add" ? { type: "add_user", pin: e.pin, name: f.name.value.trim() } : { type: "delete_user", pin: e.pin } });
          toast(t.sent);
        }
      } catch (er) { toast(errText(er.message)); }
    });
    dlg.showModal();
  }

  async function pageDevices(el) {
    const { devices } = await api("/api/devices");
    const cmds = await Promise.all(devices.map((d) => api(`/api/devices/${encodeURIComponent(d.sn)}/commands`).then((r) => r.commands).catch(() => [])));
    el.innerHTML = `
      <div class="page-head"><div><h1>${esc(t.devices)}</h1></div></div>
      <div class="howto"><strong>${esc(t.howto)}</strong><ol>
        <li>${esc(t.howtoSteps[0])}</li><li>${esc(t.howtoSteps[1])}<code class="mono">${esc(CFG.deviceServer)}</code></li>
        <li>${esc(t.howtoSteps[2])}</li><li>${esc(t.howtoSteps[3])}</li></ol>
        <form class="inline-form" id="claim" style="margin-top:14px" novalidate>
          <div class="field"><label for="sn">${esc(t.sn)}</label><input id="sn" class="mono" required maxlength="32" style="width:200px"></div>
          <div class="field"><label for="dn">${esc(t.deviceName)}</label><input id="dn" maxlength="60" style="width:200px"></div>
          <button class="btn primary" type="submit" ${state.me?.demo ? "disabled" : ""}>${esc(t.claim)}</button>
        </form><div class="err" id="err"></div></div>
      <div class="devices">${devices.map((d, i) => `<section class="card device">
        <div class="device-top"><div><h3>${esc(d.name)}</h3><div class="sn mono">${esc(d.sn)}</div></div>
          <span class="${d.online ? "online" : "offline"}" style="font-size:13px;display:flex;gap:6px;align-items:center"><span class="dot" style="background:currentColor"></span>${esc(d.online ? t.online : t.offline)}</span></div>
        <div class="meta" style="font-size:13px;color:var(--ink-3)">${esc(t.lastSeen)}: ${esc(rel(d.last_seen))}</div>
        <div class="device-actions"><button class="btn sm" data-cmd="check" data-sn="${esc(d.sn)}">${esc(t.check)}</button><button class="btn sm" data-cmd="reboot" data-sn="${esc(d.sn)}">${esc(t.reboot)}</button></div>
        <div class="cmds"><strong style="font-size:12.5px;color:var(--ink-2)">${esc(t.history)}</strong>${cmds[i].slice(0, 5).map((c) => `<div><code class="mono">${esc(c.command)}</code><span>${esc(t.cmdStatus[c.status] || c.status)}</span></div>`).join("") || `<span class="muted">${esc(t.noCmds)}</span>`}</div>
      </section>`).join("")}</div>`;
    el.querySelectorAll("[data-cmd]").forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true;
      try { await api(`/api/devices/${encodeURIComponent(b.dataset.sn)}/commands`, { method: "POST", body: { type: b.dataset.cmd } }); toast(t.sent); route(); }
      catch (er) { toast(errText(er.message)); b.disabled = false; }
    }));
    el.querySelector("#claim").addEventListener("submit", async (e) => {
      e.preventDefault(); const err = el.querySelector("#err"); err.textContent = "";
      try { await api("/api/devices", { method: "POST", body: { sn: el.querySelector("#sn").value.trim(), name: el.querySelector("#dn").value.trim() } }); toast(t.claimed); route(); }
      catch (er) { err.textContent = errText(er.message); }
    });
  }

  // ------------------------------------------------------------------ router
  const PAGES = { overview: pageOverview, attendance: pageAttendance, employees: pageEmployees, devices: pageDevices };
  async function route() {
    document.documentElement.lang = lang; document.documentElement.dir = t.dir;
    clearInterval(state.timer);
    const [path, query] = (location.hash.slice(2) || "overview").split("?");
    if (!state.tokens) { try { state.tokens = JSON.parse(store.get("tokens")); } catch { state.tokens = null; } }
    if (path === "signup") return renderSignup();
    if (path === "confirm") return renderConfirm();
    if (!state.tokens || path === "login") return state.tokens && path === "login" ? (location.hash = "#/overview") : renderLogin();
    try {
      if (!state.me) state.me = await api("/api/me");
      const page = PAGES[path] ? path : "overview";
      const el = shell(page);
      await PAGES[page](el, new URLSearchParams(query || ""));
      if (page === "overview") state.timer = setInterval(() => PAGES.overview(el).catch(() => {}), 30000);
    } catch (e) {
      if (e.message !== "auth") { const el = document.getElementById("page"); if (el) el.innerHTML = `<div class="empty">${esc(errText(e.message))}</div>`; }
    }
  }
  window.addEventListener("hashchange", route);
  route();
})();
