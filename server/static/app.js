"use strict";
const $ = (s) => document.querySelector(s);
const api = "/api/v1",
  base = "/bank";
const money = (c) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(
    c / 100,
  );
const safe = (s) =>
  String(s).replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const title = (j) => ({ spend: "Spend", grow: "Grow", give: "Give" })[j];
const when = (d) =>
  new Date(d).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
const symbol = (j) =>
  '<span class="symbol ' +
  j +
  '">' +
  { spend: "$", grow: "↗", give: "♥" }[j] +
  "</span>";
const pixels = {
  fox: [
    ".kk........kk.",
    ".kok......kok.",
    ".kooooooooook.",
    ".kooooooooook.",
    "kooooooooooook",
    "kwwokooookowwk",
    ".kwwwwkkwwwwk.",
    "..kwwwwwwwwk..",
    "..krrrrrrrrk..",
    ".koorwwwwoook.",
    ".koorwwwwoook.",
    "..kkk....kkk..",
  ],
  frog: [
    "..kkk....kkk..",
    ".kgggk..kgggk.",
    "kggwggkkggwggk",
    "kggkkggggkkggk",
    "kggggggggggggk",
    "kgppggkkggppgk",
    ".kggggggggggk.",
    "..krrrrrrrrk..",
    ".kggrwwwwgggk.",
    "kgggrwwwwggggk",
    "kkkk......kkkk",
  ],
  dragon: [
    "..kk....kk....",
    "..kgk..kgk..k.",
    ".kggggggggkkgk",
    "kggggggggggggk",
    "kggwkggggwkggk",
    "kgggggggggggk.",
    ".kwwkwwkwwwk..",
    "..kwwwwwwwk...",
    "..krrrrrrrk...",
    ".kgggrwwgggk..",
    "kkgggrwwgggkk.",
    "..kkk...kkk...",
  ],
};
function pet(species) {
  const rows = pixels[species] || pixels.fox,
    colors = {
      k: "#112e2c",
      w: "#fff9e8",
      g: species === "dragon" ? "#a8b7ff" : "#dbf69f",
      p: "#ffa8ac",
      r: "#e65643",
      o: "#ff923d",
    };
  return (
    '<svg aria-hidden="true" class="pet" viewBox="0 0 14 ' +
    rows.length +
    '" shape-rendering="crispEdges">' +
    rows
      .map((row, y) =>
        [...row]
          .map((ch, x) =>
            ch === "."
              ? ""
              : '<rect x="' +
                x +
                '" y="' +
                y +
                '" width="1" height="1" fill="' +
                colors[ch] +
                '"/>',
          )
          .join(""),
      )
      .join("") +
    "</svg>"
  );
}
function winter(i, tall = false) {
  const h = tall ? 190 : 86;
  let s =
    '<svg class="world" viewBox="0 0 230 ' +
    h +
    '" preserveAspectRatio="none" aria-hidden="true"><rect width="230" height="' +
    h +
    '" fill="' +
    (i ? "#254562" : "#10493f") +
    '"/>';
  for (let n = 1; n <= 55; n++)
    s +=
      '<circle cx="' +
      ((n * 47) % 231) +
      '" cy="' +
      ((n * n * 17) % h) +
      '" r="' +
      (n % 4 ? 0.57 : 1.1) +
      '" fill="white" opacity="' +
      (n % 3 ? 0.29 : 0.7) +
      '"/>';
  for (const [x, y] of [
    [168, 33],
    [194, 44],
    [220, 52],
    [140, 25],
    [120, 19],
    [6, 25],
    [26, 19],
  ]) {
    const a = tall ? y * 1.8 : y;
    s +=
      '<path transform="translate(' +
      x +
      " " +
      (h - a) +
      ") scale(" +
      a / 45 +
      ')" fill="' +
      (i ? "#426787" : "#347265") +
      '" d="M0 0L-9 17H-5L-13 30H-7L-16 44H16L7 30H13L5 17H9Z"/>';
  }
  return (
    s +
    '<path fill="#badad8" d="M0 ' +
    (h - 8) +
    " Q65 " +
    (h + 8) +
    " 138 " +
    (h - 13) +
    " T240 " +
    (h - 19) +
    "V" +
    h +
    'H0Z"/><path fill="#f1f8f6" d="M0 ' +
    (h - 6) +
    " Q100 " +
    (h + 3) +
    " 170 " +
    (h - 9) +
    " T240 " +
    (h - 14) +
    "V" +
    h +
    'H0Z"/></svg>'
  );
}
$("#scene").innerHTML = winter(0, true) + pet("fox") + pet("frog");
let invitationToken,
  session,
  family,
  details = {},
  authFlow,
  noticeTimer;
const dialog = $("#panel"),
  inside = $("#inside");
function notice(msg) {
  $("#notice").hidden = false;
  $("#notice").textContent = msg;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => ($("#notice").hidden = true), 4800);
}
function modal(html) {
  inside.innerHTML = html;
  $("#feedback").textContent = "";
  if (!dialog.open) dialog.showModal();
}
function fail(e) {
  if (dialog.open) $("#feedback").textContent = e.message;
  else if (!$("#gate").hidden) $("#error").textContent = e.message;
  else notice(e.message);
}
async function call(url, body, method = body ? "POST" : "GET") {
  const headers = {};
  if (body) {
    headers["Content-Type"] = "application/json";
    headers["Idempotency-Key"] = crypto.randomUUID();
    if (session) headers["X-CSRF-Token"] = session.csrf;
  }
  const r = await fetch(base + url, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (r.status === 204) return;
  const result = await r.json();
  if (!r.ok) {
    if (r.status === 401 && session) location.reload();
    let e = new Error(result.detail || "Unable to contact the Pi.");
    e.code = result.code;
    throw e;
  }
  return result;
}
const bytes = (s) =>
  Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) =>
    c.charCodeAt(0),
  );
const string = (b) =>
  btoa(String.fromCharCode(...new Uint8Array(b)))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replace(/=+$/, "");
const native = location.pathname.endsWith("/authorize");
async function prepare(invitation = "") {
  invitationToken = invitation;
  $("#error").textContent = "";
  try {
    authFlow = await call("/passkey/options", {
      app: native
        ? Object.fromEntries(new URLSearchParams(location.search))
        : null,
      invitation,
    });
    const register = authFlow.op === "create";
    $("#intro").textContent = register
      ? "Set up a parent passkey to open this household on your trusted devices."
      : "Use your parent passkey to " +
        (native
          ? "connect the iPhone app."
          : "open the family accounts on your Pi.");
    $("#login").textContent = register
      ? "Create parent passkey"
      : "Sign in with passkey";
    $("#login").hidden = $("#login").disabled = false;
    $("#join").hidden = true;
  } catch (e) {
    $("#intro").textContent = e.message;
    $("#login").hidden = true;
    $("#join").hidden = e.code !== "invitation";
  }
}
$("#join").onsubmit = (ev) => {
  ev.preventDefault();
  prepare(ev.target.invite.value.trim());
};
$("#login").onclick = async () => {
  $("#login").disabled = true;
  try {
    const o = structuredClone(authFlow.options);
    o.challenge = bytes(o.challenge);
    if (o.user) o.user.id = bytes(o.user.id);
    for (const k of ["allowCredentials", "excludeCredentials"])
      for (const i of o[k] || []) i.id = bytes(i.id);
    const c = await navigator.credentials[authFlow.op]({ publicKey: o });
    const response = {};
    for (const k of [
      "clientDataJSON",
      "attestationObject",
      "authenticatorData",
      "signature",
      "userHandle",
    ])
      if (c.response[k]) response[k] = string(c.response[k]);
    if (c.response.getTransports)
      response.transports = c.response.getTransports();
    const done = await call("/passkey/finish", {
      flow: authFlow.flow,
      credential: { id: c.id, rawId: string(c.rawId), type: c.type, response },
    });
    if (native && done.redirect) {
      location.replace(done.redirect);
      return;
    }
    if (invitationToken) {
      session = await call("/session");
      await call(api + "/invitations/accept", { token: invitationToken });
      invitationToken = "";
    }
    await load();
  } catch (e) {
    await prepare();
    fail(e);
  }
};
function rule(a) {
  if (a.nextWithdrawalAt) return "Available " + when(a.nextWithdrawalAt);
  if (a.donationsOnly) return "For donations";
  return a.windowSeconds
    ? "Once every " + a.windowSeconds / 86400 + " days"
    : "Anytime";
}
async function load() {
  session = await call("/session");
  const next = await call(api + "/family");
  const extra = await Promise.all(
    next.children.map((c) => call(api + "/children/" + c.childId + "/details")),
  );
  family = next;
  family.children.forEach((c, i) => (details[c.childId] = extra[i]));
  $("#gate").hidden = true;
  for (const el of ["#book", "#settings", "#out"]) $(el).hidden = false;
  $("#context").textContent =
    "Family ledger · Synced " +
    new Date().toLocaleTimeString("en-US", {
      hour: "numeric",
      minute: "2-digit",
    });
  $("#children").innerHTML = family.children
    .map((c, i) => {
      const d = details[c.childId],
        p = d.profile,
        q = c.unresolved;
      return `<article><div class="land">${winter(i)}<h2>${safe(c.displayName)}</h2><strong>${money(c.accounts.reduce((s, a) => s + a.balanceCents, 0))}</strong>${pet(p.species)}</div>
     <div class="accounts">${c.accounts.map((a) => `<div class="account">${symbol(a.account)}<div><h3>${title(a.account)}</h3><small>${a.annualBps / 100}% yearly · ${rule(a)}</small></div><b>${money(a.balanceCents)}</b></div>`).join("")}
     ${p.external ? `<div class="row"><small>External · ${safe(p.external.asOf)}</small>${money(p.external.balanceCents)}</div>` : ""}
     <div class="actions">${
       q
         ? `<button data-id="${i}" data-act="resolve" class="primary">${q.state === "requested" ? "Waiting for card" : "Check receipt"}</button>`
         : `<button data-id="${i}" data-act="deposit" class="primary">Deposit</button><button data-id="${i}" data-act="withdraw">Withdraw</button>`
     }</div>
     <div class="paired"><span>${d.cardId ? "Card paired" : "No card yet · cash entries only"}</span><button data-id="${i}" data-act="edit">Manage account</button></div>
     </div></article>`;
    })
    .join("");
  const entries = family.children.flatMap((c) =>
    details[c.childId].history.map((r) => ({ ...r, child: c.displayName })),
  );
  const kinds = { opening: "Opening balance", deposit: "Deposit", withdraw: "Withdrawal", reversal: "Reversal" };
  $("#activity").innerHTML = entries
    .filter((r) => r.kind !== "interest")
    .sort((a, b) => b.at.localeCompare(a.at))
    .slice(0, 16)
    .map(
      (r) =>
        `<div class="row">${symbol(r.account)}<div><strong>${safe(r.child)} · ${title(r.account)}</strong>
    <small>${kinds[r.kind] || safe(r.kind)} · ${safe(r.day)}</small>${r.kind !== "opening" && r.reason ? '<small class="memo">' + safe(r.reason) + "</small>" : ""}</div><b>${r.cents > 0 && r.cents < 1 ? "+" + r.cents.toFixed(3) + "¢" : money(r.cents)}</b></div>`,
    )
    .join("");
}
function field(label, name, val = "", type = "text", attrs = "") {
  return `<label>${label}<input type="${type}" name="${name}" value="${safe(val)}" ${attrs}></label>`;
}
const cents = (v) => {
  if (!/^\d{1,7}(\.\d{1,2})?$/.test(v))
    throw Error("Use dollars and up to two decimals.");
  return Math.round(Number(v) * 100);
};
function formSave(fn) {
  const form = inside.querySelector("form");
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const btn = form.querySelector('button[type="submit"]');
    if (btn.disabled) return;
    btn.disabled = true;
    try {
      if ((await fn(Object.fromEntries(new FormData(form)))) === false) {
        btn.disabled = false;
        return;
      }
      dialog.close();
      await load();
    } catch (e) {
      fail(e);
      btn.disabled = false;
    }
  };
}
function quote(c, direction) {
  const paired = details[c.childId].cardId;
  const deposit = direction === "deposit";
  modal(`<h2>${direction === "deposit" ? "Deposit" : "Withdraw"} · ${safe(c.displayName)}</h2><form>
 <label>Account<select name="account">${c.accounts.map((a) => `<option value="${a.account}">${title(a.account)} · ${money(a.balanceCents)}</option>`).join("")}</select></label>
 ${field("Amount in dollars", "amount", deposit ? "" : "5.00", "text", 'inputmode="decimal" required placeholder="0.00"')}<p id="preview"></p><p id="rule"></p>
 ${field(deposit ? "Note (optional)" : "What was it for? (optional)", "note", "", "text", 'maxlength="160"')}
 ${deposit
   ? '<p>Confirm only after you receive the cash. This updates the balance immediately.</p><button type="submit" class="primary">Confirm deposit</button>'
   : '<p>Record after you hand over the cash. No card needed. This updates the balance immediately.</p><div class="actions"><button type="submit" class="primary">Record cash withdrawal</button>' +
     (paired ? '<button type="button" id="tocard">Send to card instead</button>' : "") + "</div>"}</form>`);
  const f = inside.querySelector("form");
  f.oninput = () => {
    const a = c.accounts.find((a) => a.account === f.account.value);
    const valid = direction === "deposit" || !a.nextWithdrawalAt;
    let amount;
    try {
      amount = cents(f.amount.value);
    } catch {
      amount = 0;
    }
    const after =
      a.balanceCents + (direction === "withdraw" ? -amount : amount);
    $("#preview").textContent =
      amount < 1 || amount > 999999
        ? "Enter $0.01 to $9,999.99"
        : after < 0
          ? "Insufficient funds"
          : money(a.balanceCents) + " → " + money(after);
    $("#rule").textContent = rule(a);
    for (const b of f.querySelectorAll("button"))
      b.disabled = !(valid && amount >= 1 && amount <= 999999 && after >= 0);
  };
  f.oninput();
  f.onsubmit = (e) => e.preventDefault();
  formSave(async (v) => {
    const amount = cents(v.amount);
    const ask = deposit
      ? `I received ${money(amount)} for ${c.displayName} · ${title(v.account)}. Record this deposit?`
      : `I gave ${c.displayName} ${money(amount)} from ${title(v.account)}. Record this withdrawal?`;
    if (!confirm(ask)) return false;
    try {
      const receipt = await call(api + (deposit ? "/deposits" : "/withdrawals"), {
        childId: c.childId,
        account: v.account,
        amountCents: amount,
        revision: c.revision,
        [deposit ? "cashReceived" : "cashGiven"]: true,
        note: v.note.trim(),
      });
      notice(`${deposit ? "Deposited" : "Took out"} ${money(amount)} · ${title(v.account)} balance ${money(receipt.afterCents)}`);
    } catch (e) {
      if (!e.code || e.code === "stale") {
        dialog.close();
        notice("Check recent activity before you try again.");
        await load();
        return false;
      }
      throw e;
    }
  });
  if (!deposit && paired)
    $("#tocard").onclick = async () => {
      try {
        await call(api + "/requests", {
          childId: c.childId,
          account: f.account.value,
          amountCents: cents(f.amount.value),
          direction,
        });
        dialog.close();
        await load();
      } catch (e) {
        fail(e);
      }
    };
}
function receipt(c) {
  const q = c.unresolved,
    mine = q.initiatorId === family.actorId,
    pending = q.state === "requested";
  modal(`<h2>${pending ? "Waiting for card" : "Review receipt"}</h2>
 <p>${safe(c.displayName)} · ${title(q.account)} · ${q.direction} ${money(q.amountCents)}</p><p id="preview">${money(q.beforeCents)} → ${money(q.afterCents)}</p>
 <p>${pending ? "Confirm on the assigned card. Expires " + when(q.expiresAt) : mine ? "Check whether the handoff already happened before acknowledging it. Skip actual cash." : "The initiating parent handles this exchange."}</p>
 <div class="actions"><button id="reload">Check status</button>${mine ? `<button id="finish" class="primary">${pending ? "Cancel request" : "Acknowledge"}</button>` : ""}</div>
 ${!pending && family.role === "owner" ? "<form><h3>Reverse a missed handoff</h3>" + field("Reason no cash was exchanged", "reason", "", "text", 'required maxlength="250"') + '<button class="danger" type="submit">Reverse entry</button></form>' : ""}`);
  const path = api + "/requests/" + q.requestId + "/";
  $("#reload").onclick = () => {
    dialog.close();
    load().catch(fail);
  };
  if (mine)
    $("#finish").onclick = async () => {
      try {
        await call(path + (pending ? "cancel" : "exchange"), {});
        dialog.close();
        await load();
      } catch (e) {
        fail(e);
      }
    };
  if (inside.querySelector("form")) formSave((v) => call(path + "reverse", v));
}
function edit(c) {
  const d = details[c.childId],
    p = d.profile,
    owner = family.role === "owner",
    path = api + "/children/" + c.childId;
  const next = d.nextRules[0] || d.rules;
  modal(`<h2>${safe(c.displayName)}’s settings</h2><form><h3>Card companion</h3>
 <div class="grid"><label>Pet<select name="species">${["fox", "frog", "dragon"].map((t) => `<option ${p.species === t ? "selected" : ""}>${t}</option>`).join("")}</select></label>
 ${field("Nickname", "nickname", p.nickname, "text", 'maxlength="16"')}</div>
 <div class="grid">${field("Color", "color", p.color, "text", 'required maxlength="24"')}${field("Accessory", "accessory", p.accessory, "text", 'required maxlength="24"')}</div>
 <h3>External balance</h3><small>Optional. Excluded from family totals and interest.</small><div class="grid">${field("Dollars", "ext", p.external ? (p.external.balanceCents / 100).toFixed(2) : "")}${field("As of", "asOf", p.external?.asOf || "", "date")}</div>
 <button type="submit" class="primary">Save profile</button></form>
 ${owner ? `<h3>Interest and withdrawals</h3><p>${d.nextRules.length ? "Scheduled for " + safe(next.effectiveDate) : "Changes take effect on a future date."}</p><button id="policy">Edit rules</button>` : ""}
 <h3>M5StickS3</h3>${d.cardId ? '<button id="lost" class="danger">Report lost card</button>' : "<p>Waiting for a paired device.</p>"}`);
  formSave((v) =>
    call(
      path + "/profile",
      {
        nickname: v.nickname,
        color: v.color,
        species: v.species,
        accessory: v.accessory,
        external: v.ext ? { asOf: v.asOf, balanceCents: cents(v.ext) } : null,
      },
      "PUT",
    ),
  );
  if (!d.cardId && owner) {
    inside.insertAdjacentHTML(
      "beforeend",
      '<button id="pair">Pair a card via USB</button>',
    );
    $("#pair").onclick = () => pairCard(c);
  }
  if (d.cardId)
    $("#lost").onclick = async () => {
      if (!confirm("Revoke this card immediately and cancel pending requests?"))
        return;
      try {
        await call(api + "/cards/" + d.cardId + "/revoke", {
          reason: "Reported lost by parent",
        });
        dialog.close();
        await load();
      } catch (e) {
        fail(e);
      }
    };
  if (owner)
    $("#policy").onclick = () => {
      modal(`<h2>${safe(c.displayName)}’s rules</h2><form>
    <p>Annual rates compound daily. Date follows ${safe(next.timeZone)}.</p>
    ${field("Start date", "effectiveDate", d.nextRules[0]?.effectiveDate || "", "date", "required")}
    ${next.accounts.map((a) => `<h3>${title(a.account)}</h3><div class="grid">${field("Annual %", a.account, a.annualBps / 100, "number", 'min="0" max="100" step=".01" required')}${field("Days between withdrawals", a.account + "Days", a.windowSeconds / 86400, "number", 'min="0" max="365" required')}</div>`).join("")}
    <label>Giving withdrawals<select name="giveRule"><option value="yes">Donations only</option><option value="no">Any purpose</option></select></label>
    <button type="submit" class="primary">Schedule rules</button></form>`);
      inside.querySelector("select").value = next.accounts.find(
        (a) => a.account === "give",
      ).donationsOnly
        ? "yes"
        : "no";
      formSave((v) =>
        call(
          path + "/rules",
          {
            ...next,
            effectiveDate: v.effectiveDate,
            accounts: next.accounts.map((a) => ({
              ...a,
              annualBps: Math.round(Number(v[a.account]) * 100),
              windowSeconds: Number(v[a.account + "Days"]) * 86400,
              donationsOnly:
                a.account === "give" ? v.giveRule === "yes" : a.donationsOnly,
            })),
          },
          "PUT",
        ),
      );
    };
}
$("#children").onclick = (e) => {
  const btn = e.target.closest("[data-id]");
  if (!btn) return;
  const c = family.children[Number(btn.dataset.id)],
    act = btn.dataset.act;
  if (act === "edit") edit(c);
  else if (act === "resolve") receipt(c);
  else quote(c, act);
};
$("#settings").onclick = async () => {
  try {
    const list = (await call(api + "/sessions")).sessions;
    modal(`<h2>Family settings</h2><h3>Signed-in devices</h3>${list.map((s, i) => `<div class="paired">${s.kind === "web" ? "Browser" : "iPhone"} · ${when(s.createdAt)} ${s.current ? "This device" : '<button data-end="' + i + '">Revoke</button>'}</div>`).join("")}
  ${family.role === "owner" ? "<h3>Invite the second parent</h3><p>Use their Tailscale login email. Share the single-use code privately. It expires in ten minutes.</p><form>" + field("Email", "email", "", "email", "required") + '<button class="primary" type="submit">Create code</button></form>' : ""}`);
    for (const el of inside.querySelectorAll("[data-end]"))
      el.onclick = async () => {
        try {
          await call(
            api + "/sessions/" + list[el.dataset.end].sessionId,
            {},
            "DELETE",
          );
          dialog.close();
          notice("Session revoked.");
        } catch (e) {
          fail(e);
        }
      };
    const form = inside.querySelector("form");
    if (form)
      form.onsubmit = async (e) => {
        e.preventDefault();
        try {
          let grant = await call(api + "/invitations", {
            email: form.email.value,
          });
          modal(
            "<h2>Invitation code</h2><p>Share privately. Open Penny Flurry on the invited parent’s tailnet account.</p><textarea readonly>" +
              safe(grant.token) +
              "</textarea>",
          );
        } catch (e) {
          fail(e);
        }
      };
  } catch (e) {
    fail(e);
  }
};
$("#out").onclick = async () => {
  try {
    await call(api + "/sessions/" + session.sessionId, {}, "DELETE");
    location.reload();
  } catch (e) {
    fail(e);
  }
};
$("#sync").onclick = () => load().catch(fail);
$(".close").onclick = () => dialog.close();
if (native) prepare();
else load().catch(() => prepare());
setInterval(() => {
  if (session && Date.now() >= Date.parse(session.expiresAt)) location.reload();
  else if (
    session &&
    !document.hidden &&
    !dialog.open &&
    family?.children.some((c) => c.unresolved)
  )
    load().catch(fail);
}, 4000);

// The serial port carries only public enrollment material and signed envelopes.
// The parent session and the stick's private signing key stay at their respective ends.
let stick, reader, waitingFor, relayTimer;
const usb = $("#stick");
usb.hidden = !navigator.serial || native;
async function writeStick(line) {
  const writer = stick.writable.getWriter();
  try {
    await writer.write(new TextEncoder().encode(line + "\n"));
  } finally {
    writer.releaseLock();
  }
}
async function stickLine(line) {
  if (line.startsWith("Q ")) {
    const frame = bytes(line.slice(2));
    if (!frame.length || frame.length > 4096) return;
    const reply = await fetch(base + api + "/card/exchange", {
      method: "POST",
      headers: {
        "Content-Type": "application/cose",
        "X-CSRF-Token": session.csrf,
      },
      body: frame,
      redirect: "error",
      cache: "no-store",
    });
    if (reply.status === 401) return location.reload();
    if (!reply.ok || reply.headers.get("Content-Type") !== "application/cose")
      throw Error("Card sync failed. Check the pairing and current receipt.");
    const raw = new Uint8Array(await reply.arrayBuffer());
    if (!raw.length || raw.length > 4096)
      throw Error("Unexpected card response.");
    await writeStick("R " + string(raw));
    return;
  }
  if (!dialog.open || !waitingFor || !inside.contains(waitingFor)) return;
  const [kind, value, fingerprint] = line.split(" ");
  if (
    kind === "KEY" &&
    waitingFor.name === "pub" &&
    /^[0-9a-f]{64}$/.test(fingerprint)
  ) {
    waitingFor.value = value;
    waitingFor.form.elements.fingerprint.value = fingerprint;
    waitingFor = null;
  } else if (kind === "PROOF" && waitingFor.name === "signature") {
    waitingFor.value = value;
    waitingFor = null;
  }
}
usb.onclick = async () => {
  if (reader) {
    await writeStick("END").catch(() => {});
    await reader.cancel();
    return;
  }
  usb.disabled = true;
  let port;
  try {
    port = await navigator.serial.requestPort({
      filters: [{ usbVendorId: 0x303a }],
    });
    await port.open({ baudRate: 115200, bufferSize: 16384 });
    stick = port;
    reader = port.readable.getReader();
    await writeStick("USB");
    // The stick drops relay mode whenever it briefly thinks the host is gone,
    // so keep re-arming it while the port is open.
    relayTimer = setInterval(() => {
      if (stick) writeStick("USB").catch(() => {});
    }, 3000);
    usb.textContent = "Disconnect USB stick";
    usb.disabled = false;
    let buffer = "";
    const decoder = new TextDecoder();
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      if (buffer.length > 5500) throw Error("Invalid USB data.");
      for (const line of lines) {
        if (line.length <= 5500) await stickLine(line.trim()).catch(fail);
      }
    }
  } catch (e) {
    if (e.name !== "NotFoundError")
      fail(
        Error(
          "Could not read the stick. Close other serial connections and reconnect.",
        ),
      );
  } finally {
    clearInterval(relayTimer);
    if (reader) reader.releaseLock();
    reader = stick = waitingFor = relayTimer = null;
    if (port) await port.close().catch(() => {});
    usb.textContent = "Connect USB stick";
    usb.disabled = false;
  }
};

function pairCard(c) {
  const start = api + "/cards/enrollments";
  modal(`<h2>Pair a card for ${safe(c.displayName)}</h2>
 <p>Unlock the stick, read its public key and compare the entire fingerprint with the stick before continuing. Keep private keys on the device.</p>
 ${stick ? '<button id="readkey">Read from stick</button>' : "<p>Use Connect USB stick first, or paste the KEY reply from a serial terminal.</p>"}
 <form><label>Card public key (base64 DER)<textarea name="pub" required></textarea></label>
 ${field("SHA-256 fingerprint", "fingerprint", "", "text", "required")}
 <button type="submit" class="primary">Verify fingerprint</button></form>`);
  const form = inside.querySelector("form");
  if (stick)
    $("#readkey").onclick = () => {
      waitingFor = form.elements.pub;
      writeStick("KEY").catch(fail);
    };
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const btn = form.querySelector("button");
    btn.disabled = true;
    try {
      const result = await call(start, {
        childId: c.childId,
        publicKey: form.pub.value.trim(),
        fingerprint: form.fingerprint.value.toLowerCase().replace(/[:\s]/g, ""),
      });
      const hash = new Uint8Array(
        await crypto.subtle.digest("SHA-256", bytes(session.serverKey)),
      );
      const fingerprint = Array.from(hash, (b) =>
        b.toString(16).padStart(2, "0"),
      ).join("");
      modal(`<h2>Verify ${safe(c.displayName)}’s card</h2>
   <p>Compare this Pi fingerprint with the stick before pressing A. B cancels.</p>
   <label>Pi fingerprint<textarea readonly>${fingerprint}</textarea></label>
   ${stick ? '<button id="sendgrant">Send to stick</button>' : ""}
   <label>Pi public key<textarea readonly>${safe(session.serverKey)}</textarea></label>
   <label>Challenge · expires ${when(result.expiresAt)}<textarea readonly>${safe(result.token)}</textarea></label>
   <form><label>Card signature (base64url)<textarea name="signature" required></textarea></label>
   <button class="primary" type="submit">Finish pairing</button></form>`);
      if ($("#sendgrant"))
        $("#sendgrant").onclick = () => {
          waitingFor = inside.querySelector("textarea[name=signature]");
          writeStick("PAIR " + session.serverKey + " " + result.token).catch(
            fail,
          );
        };
      formSave((v) =>
        call(start + "/prove", {
          token: result.token + "." + v.signature.trim(),
        }),
      );
    } catch (e) {
      fail(e);
      btn.disabled = false;
    }
  };
}
