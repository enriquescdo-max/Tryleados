import { useEffect, useState } from "react";
import { apiFetch } from "../api";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

function messageFrom(data, fallback) {
  if (!data) return fallback;
  if (typeof data.detail === "string") return data.detail;
  if (data.detail && data.detail.todo) return data.detail.todo;
  return fallback;
}

export default function Addons() {
  const [addons, setAddons] = useState([]);
  const [drafts, setDrafts] = useState([]);
  const [note, setNote] = useState("Nothing is sent from this page. Approving a draft does not text or call anyone.");
  const [error, setError] = useState("");
  const [meeting, setMeeting] = useState({ leadId: "", when: "", notes: "" });
  const [doc, setDoc] = useState({ title: "", body: "" });
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState(null);
  const [reactivation, setReactivation] = useState(null);
  const [boundLeadId, setBoundLeadId] = useState("");
  const [boundResult, setBoundResult] = useState(null);

  const byName = Object.fromEntries(addons.map((item) => [item.name, item]));

  async function load() {
    const [addonRes, draftRes] = await Promise.all([
      apiFetch(`${API}/api/addons`),
      apiFetch(`${API}/api/addons/drafts`),
    ]);
    if (addonRes.ok) {
      const data = await addonRes.json();
      setAddons(data.addons || []);
    }
    if (draftRes.ok) {
      const data = await draftRes.json();
      setDrafts(data.drafts || []);
    }
    if (!addonRes.ok || !draftRes.ok) setError("Could not load add-ons.");
    else setError("");
  }

  useEffect(() => {
    load();
  }, []);

  async function toggle(item) {
    const res = await apiFetch(`${API}/api/addons/${item.name}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: !item.enabled }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not change that add-on."));
      return;
    }
    setError("");
    setNote(`${data.label} is ${data.enabled ? "on" : "off"}. Nothing was sent.`);
    load();
  }

  async function approve(id) {
    const res = await apiFetch(`${API}/api/addons/drafts/${id}/approve`, { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not approve."));
      return;
    }
    setNote("Approved. Nothing was sent.");
    load();
  }

  async function discard(id) {
    const res = await apiFetch(`${API}/api/addons/drafts/${id}/discard`, { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not discard."));
      return;
    }
    setNote("Discarded. Nothing was sent.");
    load();
  }

  async function logMeeting(e) {
    e.preventDefault();
    const when = meeting.when ? new Date(meeting.when).toISOString() : "";
    const res = await apiFetch(`${API}/api/addons/meetings`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lead_id: meeting.leadId, scheduled_at: when, notes: meeting.notes }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not log the meeting."));
      return;
    }
    const skipped = data.draft_skipped ? ` No reminder draft (${data.draft_skipped}).` : " Reminder draft is in the queue.";
    setNote(`Meeting logged.${skipped} Nothing was sent.`);
    setError("");
    load();
  }

  async function markNoShow(meetingId) {
    const res = await apiFetch(`${API}/api/addons/meetings/${meetingId}/no-show`, { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not mark the no-show."));
      return;
    }
    setNote(data.draft_skipped
      ? `Marked no-show. No follow-up draft (${data.draft_skipped}). Nothing was sent.`
      : "Marked no-show. Follow-up draft is in the queue. Nothing was sent.");
    load();
  }

  async function uploadDoc(e) {
    e.preventDefault();
    const res = await apiFetch(`${API}/api/addons/brain/documents`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(doc),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not save the document."));
      return;
    }
    setDoc({ title: "", body: "" });
    setNote("Document saved for staff Q&A. It is not sent to anyone.");
    setError("");
  }

  async function onFile(e) {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const name = file.name.toLowerCase();
    if (!name.endsWith(".txt") && !name.endsWith(".md")) {
      setError("Upload a .txt or .md file, or paste the text. Other formats are not parsed.");
      return;
    }
    const text = await file.text();
    setDoc({ title: file.name, body: text });
    setError("");
  }

  async function ask(e) {
    e.preventDefault();
    const res = await apiFetch(`${API}/api/addons/brain/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not ask."));
      return;
    }
    setAnswer(data);
    setError("");
  }

  async function runReactivation() {
    const res = await apiFetch(`${API}/api/addons/reactivation/run`, { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not run reactivation."));
      return;
    }
    setReactivation(data);
    setNote(`Queued ${data.created?.length || 0} win-back draft(s). Nothing was sent.`);
    setError("");
    load();
  }

  async function recordBound(e) {
    e.preventDefault();
    const res = await apiFetch(`${API}/api/addons/reviews/record-bound`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lead_id: boundLeadId }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(messageFrom(data, "Could not record the bind."));
      return;
    }
    setBoundResult(data);
    setNote("Recorded that you bound the policy. The system did not bind coverage, and nothing was sent.");
    setError("");
    load();
  }

  return (
    <div className="min-h-screen bg-[#F8F8F6] px-6 py-8">
      <h1 className="text-3xl text-[#1A1A1A] mb-2" style={{ fontFamily: "'Playfair Display', serif" }}>
        Add-ons
      </h1>
      <p className="text-sm text-[#6B6B6B] mb-6 max-w-2xl">
        Each add-on is off until you turn it on. Client messages are drafts. Approving one does not send it.
        The system does not bind coverage.
      </p>
      {error && <p className="text-sm text-[#E24B4A] mb-4 max-w-2xl">{error}</p>}
      {note && <p className="text-sm text-[#1A1A1A] mb-6 max-w-2xl">{note}</p>}

      <section className="grid gap-3 max-w-3xl mb-10">
        {addons.map((item) => (
          <div key={item.name} className="bg-white border border-gray-100 rounded-[10px] p-4 flex items-start justify-between gap-4">
            <div>
              <div className="font-medium text-[#1A1A1A]">{item.label}</div>
              <p className="text-sm text-[#6B6B6B] mt-1">{item.blurb}</p>
              <p className="text-xs text-[#6B6B6B] mt-2">Flag: {item.env}. Default off.</p>
            </div>
            <button
              type="button"
              aria-pressed={item.enabled}
              aria-label={`Toggle ${item.label}`}
              onClick={() => toggle(item)}
              className={`shrink-0 px-3 py-2 text-sm rounded-[10px] ${item.enabled ? "bg-[#00A86B] text-white" : "border border-gray-200 text-[#1A1A1A]"}`}
            >
              {item.enabled ? "On" : "Off"}
            </button>
          </div>
        ))}
      </section>

      <section className="max-w-3xl mb-10">
        <h2 className="text-xl text-[#1A1A1A] mb-3" style={{ fontFamily: "'Playfair Display', serif" }}>Approval queue</h2>
        {drafts.length === 0 ? (
          <p className="text-sm text-[#6B6B6B]">No drafts waiting.</p>
        ) : (
          <ul className="space-y-3">
            {drafts.map((draft) => (
              <li key={draft.id} className="bg-white border border-gray-100 rounded-[10px] p-4">
                <div className="text-xs uppercase tracking-wide text-[#6B6B6B] mb-2">{draft.kind || "followup"} · not sent</div>
                <p className="text-sm text-[#1A1A1A] whitespace-pre-wrap">{draft.body}</p>
                <div className="flex gap-2 mt-3">
                  <button type="button" onClick={() => approve(draft.id)} className="px-3 py-2 text-sm rounded-[10px] bg-[#00A86B] text-white">
                    Approve
                  </button>
                  <button type="button" onClick={() => discard(draft.id)} className="px-3 py-2 text-sm rounded-[10px] border border-gray-200">
                    Discard
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="max-w-3xl mb-10">
        <h2 className="text-xl text-[#1A1A1A] mb-2" style={{ fontFamily: "'Playfair Display', serif" }}>Meetings and no-shows</h2>
        <form onSubmit={logMeeting} className="bg-white border border-gray-100 rounded-[10px] p-4 grid gap-3">
          <input
            aria-label="Meeting lead id"
            value={meeting.leadId}
            onChange={(e) => setMeeting({ ...meeting, leadId: e.target.value })}
            placeholder="Lead id"
            className="border border-gray-200 rounded-[10px] px-3 py-2 text-sm"
          />
          <input
            aria-label="Meeting time"
            type="datetime-local"
            value={meeting.when}
            onChange={(e) => setMeeting({ ...meeting, when: e.target.value })}
            className="border border-gray-200 rounded-[10px] px-3 py-2 text-sm"
          />
          <input
            aria-label="Meeting notes"
            value={meeting.notes}
            onChange={(e) => setMeeting({ ...meeting, notes: e.target.value })}
            placeholder="Notes, optional"
            className="border border-gray-200 rounded-[10px] px-3 py-2 text-sm"
          />
          <button type="submit" disabled={!byName.meetings?.enabled} className="px-3 py-2 text-sm rounded-[10px] bg-[#1A1A1A] text-white disabled:opacity-40">
            Log meeting and draft a reminder
          </button>
        </form>
        <NoShowControl enabled={byName.meetings?.enabled} onMark={markNoShow} />
      </section>

      <section className="max-w-3xl mb-10">
        <h2 className="text-xl text-[#1A1A1A] mb-2" style={{ fontFamily: "'Playfair Display', serif" }}>Company brain</h2>
        <p className="text-sm text-[#6B6B6B] mb-3">Staff only. Answers come from uploaded text. If the docs do not say it, the answer is “not found.”</p>
        <form onSubmit={uploadDoc} className="bg-white border border-gray-100 rounded-[10px] p-4 grid gap-3 mb-3">
          <input aria-label="Document title" value={doc.title} onChange={(e) => setDoc({ ...doc, title: e.target.value })} placeholder="Document title" className="border border-gray-200 rounded-[10px] px-3 py-2 text-sm" />
          <textarea aria-label="Document text" value={doc.body} onChange={(e) => setDoc({ ...doc, body: e.target.value })} placeholder="Paste the document text" rows={5} className="border border-gray-200 rounded-[10px] px-3 py-2 text-sm" />
          <input aria-label="Upload text file" type="file" accept=".txt,.md,text/plain" onChange={onFile} className="text-sm" />
          <button type="submit" disabled={!byName.company_brain?.enabled} className="px-3 py-2 text-sm rounded-[10px] bg-[#1A1A1A] text-white disabled:opacity-40">Save document</button>
        </form>
        <form onSubmit={ask} className="flex flex-wrap gap-2">
          <input aria-label="Staff question" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask from the agency docs" className="flex-1 border border-gray-200 rounded-[10px] px-3 py-2 text-sm" />
          <button type="submit" disabled={!byName.company_brain?.enabled} className="px-3 py-2 text-sm rounded-[10px] border border-gray-200 disabled:opacity-40">Ask</button>
        </form>
        {answer && (
          <div className="mt-3 bg-white border border-gray-100 rounded-[10px] p-4 text-sm">
            <p className="text-[#1A1A1A] whitespace-pre-wrap">{answer.answer}</p>
            {(answer.citations || []).map((cite) => (
              <p key={cite.document_id} className="text-xs text-[#6B6B6B] mt-2">Source: {cite.title}</p>
            ))}
          </div>
        )}
      </section>

      <section className="max-w-3xl mb-10">
        <h2 className="text-xl text-[#1A1A1A] mb-2" style={{ fontFamily: "'Playfair Display', serif" }}>Reactivation drafts</h2>
        <button type="button" onClick={runReactivation} disabled={!byName.reactivation?.enabled} className="px-3 py-2 text-sm rounded-[10px] bg-[#1A1A1A] text-white disabled:opacity-40">
          Generate win-back drafts
        </button>
        {reactivation && (
          <p className="text-sm text-[#6B6B6B] mt-3">
            Created {reactivation.created?.length || 0}. Skipped {reactivation.skipped?.length || 0}. Nothing was sent.
          </p>
        )}
      </section>

      <section className="max-w-3xl mb-10">
        <h2 className="text-xl text-[#1A1A1A] mb-2" style={{ fontFamily: "'Playfair Display', serif" }}>Review and referral drafts</h2>
        <p className="text-sm text-[#6B6B6B] mb-3">Use this only after you have bound the policy yourself. Copy never offers a gift, discount, or referral fee.</p>
        <form onSubmit={recordBound} className="flex flex-wrap gap-2">
          <input aria-label="Bound lead id" value={boundLeadId} onChange={(e) => setBoundLeadId(e.target.value)} placeholder="Lead id" className="flex-1 border border-gray-200 rounded-[10px] px-3 py-2 text-sm" />
          <button type="submit" disabled={!byName.reviews?.enabled} className="px-3 py-2 text-sm rounded-[10px] bg-[#1A1A1A] text-white disabled:opacity-40">
            I bound this policy
          </button>
        </form>
        {boundResult && (
          <p className="text-sm text-[#6B6B6B] mt-3">
            Recorded by {boundResult.bound_by}. System bound coverage: {String(boundResult.coverage_bound_by_system)}. Drafts queued: {boundResult.drafts?.length || 0}.
          </p>
        )}
      </section>

      <section className="max-w-3xl mb-10">
        <h2 className="text-xl text-[#1A1A1A] mb-2" style={{ fontFamily: "'Playfair Display', serif" }}>WhatsApp inbound</h2>
        <p className="text-sm text-[#6B6B6B]">
          Inbound only, and off until you turn the flag on. No WhatsApp Business account is connected here.
          TODO: after you approve the account, set WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN on the host.
          This screen cannot send a WhatsApp message.
        </p>
      </section>
    </div>
  );
}

function NoShowControl({ enabled, onMark }) {
  const [meetingId, setMeetingId] = useState("");
  return (
    <form
      className="flex flex-wrap gap-2 mt-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (meetingId.trim()) onMark(meetingId.trim());
      }}
    >
      <input
        aria-label="No-show meeting id"
        value={meetingId}
        onChange={(e) => setMeetingId(e.target.value)}
        placeholder="Meeting id for a no-show"
        className="flex-1 border border-gray-200 rounded-[10px] px-3 py-2 text-sm"
      />
      <button type="submit" disabled={!enabled} className="px-3 py-2 text-sm rounded-[10px] border border-gray-200 disabled:opacity-40">
        Mark no-show
      </button>
    </form>
  );
}
