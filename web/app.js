/* Support Desk Copilot — dashboard logic.
 * Every action calls the real FastAPI routes (also in mock mode).
 * All ticket / model text is rendered with textContent or textarea.value (never innerHTML).
 */
"use strict";

(() => {
  const LIMITS = {
    subject: [3, 120],
    message: [10, 2000],
    final_reply: [10, 1500],
    review_note: [5, 500],
  };
  const STATUS_LABEL = { new: "new", drafted: "drafted", approved: "approved", needs_review: "needs review" };
  const CATEGORY_LABEL = {
    shipping: "shipping", returns: "returns", refund: "refund",
    address_change: "address_change", damaged_item: "damaged_item", other: "other",
  };

  const $ = (id) => document.getElementById(id);
  const el = {
    status: $("status"), modeBadge: $("mode-badge"), modeText: $("mode-text"),
    form: $("new-ticket-form"), subject: $("subject"), message: $("message"), createBtn: $("create-btn"),
    filter: $("status-filter"), refresh: $("refresh-btn"), queueState: $("queue-state"), queueList: $("queue-list"),
    detail: $("detail"), detailEmpty: $("detail-empty"), detailContent: $("detail-content"),
    dSubject: $("d-subject"), dId: $("d-id"), dRevision: $("d-revision"), dCreated: $("d-created"),
    dUpdated: $("d-updated"), dStatus: $("d-status"), dMessage: $("d-message"),
    generateBtn: $("generate-btn"), generateError: $("generate-error"),
    generateErrorTitle: $("generate-error-title"), generateErrorText: $("generate-error-text"),
    aMeta: $("a-meta"), analysisEmpty: $("analysis-empty"), analysisBody: $("analysis-body"),
    aCategory: $("a-category"), aRecommendation: $("a-recommendation"), aCitations: $("a-citations"),
    aSummary: $("a-summary"), aReason: $("a-reason"),
    reviewSection: $("review-section"), replyBlock: $("reply-block"), finalReply: $("final-reply"),
    approveBtn: $("approve-btn"), manualReason: $("manual-reason"), manualReasonText: $("manual-reason-text"),
    noteDetails: $("note-details"), noteSummary: $("note-summary"), reviewNote: $("review-note"), routeBtn: $("route-btn"),
    conflictBox: $("conflict-box"), conflictText: $("conflict-text"),
    copyConflict: $("copy-conflict-btn"), dismissConflict: $("dismiss-conflict-btn"),
    decisionSection: $("decision-section"), decisionCallout: $("decision-callout"),
    decisionHeading: $("decision-heading"), decisionText: $("decision-text"), decisionTitle: $("decision-title"),
    sourcesSection: $("sources-section"), sources: $("sources"),
  };

  const state = {
    selectedId: null,
    ticket: null,
    busy: false,
    baseline: { final_reply: "", review_note: "" }, // values at last render, for unsaved-edit detection
  };

  // ------------------------------------------------------------------ API
  class ApiError extends Error {
    constructor(status, detail, retryAfter) {
      super(typeof detail === "string" ? detail : "Request failed");
      this.status = status;
      this.detail = detail;
      this.retryAfter = retryAfter;
    }
    get fieldErrors() {
      const out = {};
      if (Array.isArray(this.detail)) {
        for (const e of this.detail) {
          const loc = Array.isArray(e.loc) ? e.loc : [];
          const field = loc.length > 1 ? loc[loc.length - 1] : "form";
          (out[field] ||= []).push(e.msg);
        }
      }
      return out;
    }
  }

  async function api(path, { method = "GET", body } = {}) {
    let res;
    try {
      res = await fetch(path, {
        method,
        headers: body ? { "Content-Type": "application/json", Accept: "application/json" } : { Accept: "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
    } catch {
      throw new ApiError(0, "Cannot reach the server. Check that it is running and try again.");
    }
    let data = null;
    try { data = await res.json(); } catch { /* non-JSON */ }
    if (!res.ok) {
      const detail = data && data.detail !== undefined ? data.detail : `HTTP ${res.status}`;
      throw new ApiError(res.status, detail, res.headers.get("Retry-After"));
    }
    return data;
  }

  // ------------------------------------------------------------- helpers
  function announce(text, kind = "info") {
    el.status.dataset.kind = kind;
    el.status.textContent = text;
  }

  function friendly(err) {
    if (!(err instanceof ApiError)) return "Unexpected error. Please try again.";
    if (err.status === 422) {
      const fe = err.fieldErrors;
      const parts = Object.entries(fe).map(([f, msgs]) => `${f}: ${msgs.join(", ")}`);
      return parts.length ? `Please fix: ${parts.join("; ")}` : "Some fields are invalid.";
    }
    if (err.status === 429) {
      return `${err.message}${err.retryAfter ? ` Retry after ${err.retryAfter} s.` : ""}`;
    }
    return err.message;
  }

  function fmtDate(iso) {
    const d = new Date(iso);
    return isNaN(d) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  }

  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  function fmtRelative(iso) {
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    const sec = Math.round((d.getTime() - Date.now()) / 1000);
    const abs = Math.abs(sec);
    if (abs < 45) return "just now";
    if (abs < 3600) return rtf.format(Math.round(sec / 60), "minute");
    if (abs < 86400) return rtf.format(Math.round(sec / 3600), "hour");
    return rtf.format(Math.round(sec / 86400), "day");
  }

  function setPill(node, status) {
    node.className = `pill pill-${status}`;
    node.textContent = STATUS_LABEL[status] || status;
  }

  function setCounter(input, field) {
    const counter = $(`${input.id}-count`);
    if (counter) counter.textContent = `${input.value.trim().length}/${LIMITS[field][1]}`;
  }

  function setFieldError(field, message) {
    const input = $(field.replace("_", "-"));
    const box = $(`${field.replace("_", "-")}-error`);
    if (box) box.textContent = message || "";
    if (input) {
      if (message) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
    }
  }

  function checkLength(field, value) {
    const [min, max] = LIMITS[field];
    const len = value.trim().length;
    const label = field.replace("_", " ");
    if (len === 0) return `${label[0].toUpperCase()}${label.slice(1)} is required.`;
    if (len < min || len > max) return `Must be ${min}–${max} characters (currently ${len}).`;
    return "";
  }

  function setBusy(btn, busy, busyLabel) {
    btn.disabled = busy;
    btn.setAttribute("aria-busy", String(busy));
    const label = btn.querySelector(".btn-label");
    let spin = btn.querySelector(".spinner");
    if (busy) {
      if (!spin) { spin = document.createElement("span"); spin.className = "spinner"; spin.setAttribute("aria-hidden", "true"); btn.prepend(spin); }
      if (label && busyLabel) { btn.dataset.label = label.textContent; label.textContent = busyLabel; }
    } else {
      if (spin) spin.remove();
      if (label && btn.dataset.label) label.textContent = btn.dataset.label;
    }
  }

  function isDirty() {
    if (!state.ticket || state.ticket.status !== "drafted") return false;
    return (
      (!el.replyBlock.hidden && el.finalReply.value !== state.baseline.final_reply) ||
      el.reviewNote.value !== state.baseline.review_note
    );
  }

  function unsavedText() {
    const parts = [];
    if (!el.replyBlock.hidden && el.finalReply.value !== state.baseline.final_reply && el.finalReply.value.trim()) {
      parts.push(el.finalReply.value);
    }
    if (el.reviewNote.value !== state.baseline.review_note && el.reviewNote.value.trim()) {
      parts.push(`Reviewer note: ${el.reviewNote.value}`);
    }
    return parts.join("\n\n");
  }

  function confirmDiscard() {
    return !isDirty() || window.confirm("You have unsaved edits on this ticket. Discard them?");
  }

  // ---------------------------------------------------------------- health
  async function loadHealth() {
    try {
      const h = await api("/api/health");
      el.modeBadge.dataset.mode = h.mode;
      el.modeText.textContent = `Mode: ${h.mode}`;
    } catch {
      el.modeBadge.dataset.mode = "offline";
      el.modeText.textContent = "Mode: offline";
    }
  }

  // ----------------------------------------------------------------- queue
  async function loadQueue({ quiet = false } = {}) {
    if (!quiet) {
      el.queueState.hidden = false;
      el.queueState.className = "queue-state";
      el.queueState.textContent = "Loading tickets…";
    }
    el.queueList.setAttribute("aria-busy", "true");
    const filter = el.filter.value;
    try {
      const data = await api(`/api/tickets${filter ? `?status=${encodeURIComponent(filter)}` : ""}`);
      renderQueue(data.items, filter);
    } catch (err) {
      el.queueList.replaceChildren();
      el.queueState.hidden = false;
      el.queueState.className = "queue-state error";
      el.queueState.textContent = `Could not load tickets. ${friendly(err)}`;
      announce(`Could not load tickets. ${friendly(err)}`, "error");
    } finally {
      el.queueList.removeAttribute("aria-busy");
    }
  }

  function renderQueue(items, filter) {
    el.queueList.replaceChildren();
    if (!items.length) {
      el.queueState.hidden = false;
      el.queueState.className = "queue-state";
      el.queueState.textContent = filter
        ? `No tickets with status “${STATUS_LABEL[filter]}”.`
        : "No tickets yet. Create the first one above.";
      return;
    }
    el.queueState.hidden = true;
    for (const t of items) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "queue-item";
      btn.dataset.id = String(t.id);
      if (t.id === state.selectedId) btn.setAttribute("aria-current", "true");

      const subj = document.createElement("span");
      subj.className = "queue-subject";
      const idSpan = document.createElement("span");
      idSpan.className = "queue-id";
      idSpan.textContent = `#${t.id}`;
      subj.append(idSpan, document.createTextNode(t.subject));

      const pill = document.createElement("span");
      setPill(pill, t.status);

      const time = document.createElement("span");
      time.className = "queue-time";
      time.textContent = `Updated ${fmtRelative(t.updated_at)}`;
      time.title = fmtDate(t.updated_at);

      btn.append(subj, pill, time);
      btn.setAttribute("aria-label", `Ticket ${t.id}: ${t.subject}, status ${STATUS_LABEL[t.status]}`);
      btn.addEventListener("click", () => selectTicket(t.id));
      li.append(btn);
      el.queueList.append(li);
    }
  }

  function markSelectedInQueue() {
    for (const b of el.queueList.querySelectorAll(".queue-item")) {
      if (Number(b.dataset.id) === state.selectedId) b.setAttribute("aria-current", "true");
      else b.removeAttribute("aria-current");
    }
  }

  // ---------------------------------------------------------------- ticket
  async function selectTicket(id, { force = false, focus = true } = {}) {
    if (!force && id !== state.selectedId && !confirmDiscard()) return;
    announce(`Loading ticket #${id}…`);
    try {
      const t = await api(`/api/tickets/${id}`);
      state.selectedId = t.id;
      history.replaceState(null, "", `#ticket-${t.id}`);
      renderTicket(t);
      markSelectedInQueue();
      announce(`Ticket #${t.id} loaded.`);
      if (focus) el.detail.focus({ preventScroll: true });
    } catch (err) {
      if (err.status === 404) {
        clearSelection();
        announce(`Ticket #${id} no longer exists. Returned to the queue.`, "error");
        loadQueue({ quiet: true });
      } else {
        announce(`Could not load ticket #${id}. ${friendly(err)}`, "error");
      }
    }
  }

  function clearSelection() {
    state.selectedId = null;
    state.ticket = null;
    history.replaceState(null, "", location.pathname);
    el.detailContent.hidden = true;
    el.detailEmpty.hidden = false;
    markSelectedInQueue();
  }

  function renderTicket(t, { keepConflict = false } = {}) {
    state.ticket = t;
    el.detailEmpty.hidden = true;
    el.detailContent.hidden = false;

    el.dSubject.textContent = t.subject;
    el.dId.textContent = `Ticket #${t.id}`;
    el.dRevision.textContent = `Revision ${t.revision}`;
    el.dCreated.textContent = `Created ${fmtDate(t.created_at)}`;
    el.dUpdated.textContent = `Updated ${fmtDate(t.updated_at)}`;
    setPill(el.dStatus, t.status);
    el.dMessage.textContent = t.message;
    el.generateError.hidden = true;
    if (!keepConflict) el.conflictBox.hidden = true;

    const canGenerate = t.status === "new" || t.status === "drafted";
    el.generateBtn.hidden = !canGenerate;
    el.generateBtn.querySelector(".btn-label").textContent = t.analysis ? "Regenerate" : "Generate draft";
    el.generateBtn.className = `btn ${t.analysis ? "btn-secondary" : "btn-primary"}`;
    setBusy(el.generateBtn, false);
    delete el.generateBtn.dataset.label;

    // analysis
    const a = t.analysis;
    el.analysisEmpty.hidden = Boolean(a);
    el.analysisBody.hidden = !a;
    el.aMeta.hidden = !a;
    if (a) {
      el.aMeta.textContent = a.provider === "none"
        ? "no provider call"
        : `${a.provider}${a.latency_ms != null ? ` · ${a.latency_ms} ms` : ""}`;
      el.aCategory.textContent = CATEGORY_LABEL[a.category] || a.category;
      el.aCategory.className = a.category === "other" ? "tag tag-warn" : "tag";
      el.aRecommendation.textContent = a.recommendation === "draft" ? "Draft reply" : "Manual review";
      el.aCitations.replaceChildren();
      if (a.citation_ids.length) {
        for (const c of a.citation_ids) {
          const tag = document.createElement("span");
          tag.className = "tag";
          tag.textContent = c;
          el.aCitations.append(tag, document.createTextNode(" "));
        }
      } else {
        el.aCitations.textContent = "None";
      }
      el.aSummary.textContent = a.summary;
      el.aReason.textContent = a.reason;
    }

    // review (drafted only)
    const reviewing = t.status === "drafted" && a;
    el.reviewSection.hidden = !reviewing;
    clearReviewErrors();
    if (reviewing) {
      const isDraft = a.recommendation === "draft";
      el.replyBlock.hidden = !isDraft;
      el.manualReason.hidden = isDraft;
      el.finalReply.value = isDraft ? a.draft_reply : "";
      el.reviewNote.value = "";
      el.manualReasonText.textContent = a.reason;
      el.noteDetails.open = !isDraft;
      el.noteDetails.classList.toggle("solo", !isDraft);
      el.noteSummary.textContent = isDraft ? "Route to manual review instead" : "Add a reviewer note and route";
      state.baseline = { final_reply: el.finalReply.value, review_note: "" };
      setCounter(el.finalReply, "final_reply");
      setCounter(el.reviewNote, "review_note");
    } else {
      state.baseline = { final_reply: "", review_note: "" };
    }

    // terminal decision
    const terminal = t.status === "approved" || t.status === "needs_review";
    el.decisionSection.hidden = !terminal;
    if (terminal) {
      const approved = t.status === "approved";
      el.decisionTitle.textContent = approved ? "Approved reply (read-only)" : "Routed to manual review (read-only)";
      el.decisionCallout.className = `callout ${approved ? "callout-ok" : "callout-warn"}`;
      el.decisionHeading.textContent = approved
        ? `Approved · ${fmtDate(t.updated_at)}`
        : `Needs review · ${fmtDate(t.updated_at)}`;
      el.decisionText.textContent = approved ? t.final_reply : `Reviewer note: ${t.review_note}`;
    }

    // sources (from the server snapshot)
    el.sources.replaceChildren();
    const ev = a ? a.evidence : [];
    el.sourcesSection.hidden = !ev.length;
    for (const p of ev) {
      const det = document.createElement("details");
      det.className = "source-card";
      const sum = document.createElement("summary");
      const tag = document.createElement("span");
      tag.className = "tag";
      tag.textContent = p.id;
      const title = document.createElement("span");
      title.className = "source-title";
      title.textContent = p.title;
      const score = document.createElement("span");
      score.className = "source-score";
      score.textContent = `${p.category} · score ${Number(p.score).toFixed(2)}`;
      sum.append(tag, title, score);
      const body = document.createElement("p");
      body.className = "source-text";
      body.textContent = p.text;
      det.append(sum, body);
      el.sources.append(det);
    }
    if (ev.length === 1) el.sources.firstElementChild.open = true;
  }

  function clearReviewErrors() {
    setFieldError("final_reply", "");
    setFieldError("review_note", "");
  }

  // -------------------------------------------------------------- actions
  async function createTicket(event) {
    event.preventDefault();
    const subject = el.subject.value.trim();
    const message = el.message.value.trim();
    const errs = { subject: checkLength("subject", subject), message: checkLength("message", message) };
    setFieldError("subject", errs.subject);
    setFieldError("message", errs.message);
    if (errs.subject || errs.message) {
      announce("Please fix the highlighted fields.", "error");
      (errs.subject ? el.subject : el.message).focus();
      return;
    }
    if (!confirmDiscard()) return;

    el.createBtn.disabled = true;
    announce("Creating ticket…");
    try {
      const t = await api("/api/tickets", { method: "POST", body: { subject, message } });
      el.form.reset();
      setCounter(el.subject, "subject");
      setCounter(el.message, "message");
      state.selectedId = t.id;
      history.replaceState(null, "", `#ticket-${t.id}`);
      renderTicket(t);
      if (el.filter.value && el.filter.value !== "new") el.filter.value = "";
      await loadQueue({ quiet: true });
      announce(`Ticket #${t.id} created. Generate a draft when ready.`, "success");
      el.generateBtn.focus();
    } catch (err) {
      if (err.status === 422) {
        const fe = err.fieldErrors;
        setFieldError("subject", (fe.subject || []).join(" "));
        setFieldError("message", (fe.message || []).join(" "));
      }
      announce(`Could not create the ticket. ${friendly(err)}`, "error");
    } finally {
      el.createBtn.disabled = false;
    }
  }

  async function generate() {
    const t = state.ticket;
    if (!t || state.busy) return; // prevents duplicate clicks
    if (isDirty() && !window.confirm("Regenerating replaces your unsaved edits. Continue?")) return;
    state.busy = true;
    setBusy(el.generateBtn, true, "Generating…");
    el.generateError.hidden = true;
    announce(`Retrieving policies and generating a draft for ticket #${t.id}…`);
    try {
      const updated = await api(`/api/tickets/${t.id}/generate`, { method: "POST", body: { revision: t.revision } });
      renderTicket(updated);
      const a = updated.analysis;
      announce(
        a.recommendation === "draft"
          ? `Draft ready for ticket #${t.id} (${a.category}, cites ${a.citation_ids.join(", ")}). Review and approve.`
          : `Ticket #${t.id} needs manual review: ${a.reason}`,
        "success",
      );
      loadQueue({ quiet: true });
    } catch (err) {
      await handleWriteError(err, "Generation failed");
    } finally {
      state.busy = false;
      setBusy(el.generateBtn, false);
    }
  }

  async function submitReview(decision) {
    const t = state.ticket;
    if (!t || state.busy) return;
    clearReviewErrors();
    const body = { revision: t.revision, decision };
    if (decision === "approve") {
      const msg = checkLength("final_reply", el.finalReply.value);
      if (msg) { setFieldError("final_reply", msg); el.finalReply.focus(); announce("Please fix the reply text.", "error"); return; }
      body.final_reply = el.finalReply.value.trim();
    } else {
      const msg = checkLength("review_note", el.reviewNote.value);
      if (msg) { el.noteDetails.open = true; setFieldError("review_note", msg); el.reviewNote.focus(); announce("Please add a reviewer note.", "error"); return; }
      body.review_note = el.reviewNote.value.trim();
    }

    state.busy = true;
    const btn = decision === "approve" ? el.approveBtn : el.routeBtn;
    el.approveBtn.disabled = el.routeBtn.disabled = el.generateBtn.disabled = true;
    btn.setAttribute("aria-busy", "true");
    announce(decision === "approve" ? "Saving approved reply…" : "Routing to manual review…");
    try {
      const updated = await api(`/api/tickets/${t.id}/review`, { method: "POST", body });
      renderTicket(updated);
      announce(
        decision === "approve" ? `Ticket #${t.id} approved and saved.` : `Ticket #${t.id} routed to manual review.`,
        "success",
      );
      loadQueue({ quiet: true });
    } catch (err) {
      if (err.status === 422) {
        const fe = err.fieldErrors;
        if (fe.final_reply) setFieldError("final_reply", fe.final_reply.join(" "));
        if (fe.review_note) setFieldError("review_note", fe.review_note.join(" "));
        announce(friendly(err), "error");
      } else {
        await handleWriteError(err, "Review not saved");
      }
    } finally {
      state.busy = false;
      btn.removeAttribute("aria-busy");
      el.approveBtn.disabled = el.routeBtn.disabled = el.generateBtn.disabled = false;
    }
  }

  async function handleWriteError(err, title) {
    const t = state.ticket;
    if (err.status === 404) {
      clearSelection();
      announce(`Ticket #${t.id} was not found. Returned to the queue.`, "error");
      await loadQueue({ quiet: true });
      return;
    }
    if (err.status === 409) {
      const keep = unsavedText();
      announce(`${err.message} Reloading the latest version…`, "error");
      try {
        const fresh = await api(`/api/tickets/${t.id}`);
        renderTicket(fresh, { keepConflict: Boolean(keep) });
        if (keep) {
          el.conflictText.value = keep;
          el.conflictBox.hidden = false;
          if (fresh.status !== "drafted") {
            // Review section is hidden for read-only tickets: show the preserved text in the decision area.
            el.reviewSection.hidden = false;
            el.replyBlock.hidden = true;
            el.manualReason.hidden = true;
            el.noteDetails.hidden = true;
          }
        }
        announce(`Ticket #${t.id} changed elsewhere and was reloaded (revision ${fresh.revision}).`, "error");
      } catch (e2) {
        announce(`Could not reload the ticket. ${friendly(e2)}`, "error");
      }
      loadQueue({ quiet: true });
      return;
    }
    // 429 / 502 / 503 / network: keep the ticket and the last valid state, allow retry.
    el.generateErrorTitle.textContent = title;
    el.generateErrorText.textContent = `${friendly(err)} Your ticket and its last valid state were kept — you can retry.`;
    el.generateError.hidden = false;
    announce(`${title}: ${friendly(err)}`, "error");
  }

  // --------------------------------------------------------------- wiring
  function wire() {
    el.form.addEventListener("submit", createTicket);
    for (const [input, field] of [[el.subject, "subject"], [el.message, "message"]]) {
      input.addEventListener("input", () => {
        setCounter(input, field);
        if (input.getAttribute("aria-invalid")) setFieldError(field, checkLength(field, input.value));
      });
    }
    el.finalReply.addEventListener("input", () => {
      setCounter(el.finalReply, "final_reply");
      if (el.finalReply.getAttribute("aria-invalid")) setFieldError("final_reply", checkLength("final_reply", el.finalReply.value));
    });
    el.reviewNote.addEventListener("input", () => {
      setCounter(el.reviewNote, "review_note");
      if (el.reviewNote.getAttribute("aria-invalid")) setFieldError("review_note", checkLength("review_note", el.reviewNote.value));
    });

    el.filter.addEventListener("change", () => loadQueue());
    el.refresh.addEventListener("click", () => loadQueue());
    el.generateBtn.addEventListener("click", generate);
    el.approveBtn.addEventListener("click", () => submitReview("approve"));
    el.routeBtn.addEventListener("click", () => submitReview("manual_review"));

    el.copyConflict.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(el.conflictText.value);
        announce("Unsaved text copied to the clipboard.", "success");
      } catch {
        el.conflictText.select();
        announce("Select the text and press Ctrl+C to copy it.");
      }
    });
    el.dismissConflict.addEventListener("click", () => {
      el.conflictBox.hidden = true;
      el.noteDetails.hidden = false;
      if (state.ticket) renderTicket(state.ticket);
    });

    window.addEventListener("beforeunload", (e) => {
      if (isDirty()) { e.preventDefault(); e.returnValue = ""; }
    });
  }

  async function init() {
    wire();
    setCounter(el.subject, "subject");
    setCounter(el.message, "message");
    loadHealth();
    await loadQueue();
    const m = /^#ticket-(\d+)$/.exec(location.hash);
    if (m) await selectTicket(Number(m[1]), { force: true, focus: false });
    else announce("Ready.");
  }

  document.addEventListener("DOMContentLoaded", init);
})();
