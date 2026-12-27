import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import Ops from "./ops.jsx";
import "./style.css";

const REASONS = { CUSTOMER_NOT_REACHABLE: "Customer not reachable", ADDRESS_ISSUE: "Address issue",
  CUSTOMER_REFUSED: "Order refused", COD_NOT_READY: "Cash not ready", FUTURE_DELIVERY_REQUESTED: "Asked for later delivery" };

async function api(path, body) {
  const r = await fetch(path, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || "Something went wrong. Try again.");
  return data;
}

function App() {
  const [reason, setReason] = useState("CUSTOMER_NOT_REACHABLE");
  const [language, setLanguage] = useState("en");
  const [cid, setCid] = useState(location.hash.startsWith("#chat=") ? location.hash.slice(6) : null);
  const [chat, setChat] = useState([]);
  const [view, setView] = useState(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const refresh = async (id) => setChat((await api(`/api/chat/${id}/messages`)).messages);
  useEffect(() => {
    if (!cid) return;
    const load = () => refresh(cid).catch((e) => setError(e.message));
    load();
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [cid]);

  async function run(work) {
    setBusy(true); setError("");
    try { await work(); } catch (e) { setError(e.message); }
    setBusy(false);
  }
  const start = () => run(async () => {
    const d = await api("/api/chat", { reason_code: reason, language });
    setChat([]); setCid(d.conversation_id);
    setView(await api(`/api/chat/${d.conversation_id}`));
  });
  const send = (e) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    run(async () => {
      await api(`/api/chat/${cid}/messages`, { text });
      setDraft(""); await refresh(cid);
      setView(await api(`/api/chat/${cid}`));
    });
  };

  const noReply = () => run(async () => {
    await api(`/api/chat/${cid}/no-reply`, {});
    await refresh(cid);
    setView(await api(`/api/chat/${cid}`));
  });

  return (
    <main>
      <div className="topbar">
        <div className="brand">
          <span className="mark">Dellivery</span>
          <span className="tagline">Delivery chat</span>
        </div>
        <nav><a href="#ops">Ops console</a></nav>
      </div>
      <div className="setup">
        <span className="label">Why delivery failed</span>
        <select aria-label="Why delivery failed" value={reason} onChange={(e) => setReason(e.target.value)}>
          {Object.entries(REASONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <select aria-label="Language" value={language} onChange={(e) => setLanguage(e.target.value)}>
          <option value="en">English</option><option value="hinglish">Hinglish</option><option value="hi">हिन्दी</option><option value="ta">தமிழ்</option>
        </select>
        <span className="spacer" />
        <button className="primary" onClick={start} disabled={busy}>{busy && !cid ? "Starting…" : "Start test order"}</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="columns">
        <section className="chat">
          <ol aria-live="polite">
            {!chat.length && <li className="empty">Pick why the delivery failed, then start a test order to see the conversation.</li>}
            {chat.map((m) => <li key={m.id} className={m.sender}>{m.sender === "desk" && <small>Support team</small>}{m.text}</li>)}
          </ol>
          <form onSubmit={send}>
            <input aria-label="Your reply" value={draft} onChange={(e) => setDraft(e.target.value)} disabled={!cid} placeholder="Type as the customer" />
            <button disabled={!cid || busy}>{busy ? "Sending" : "Send"}</button>
            <button type="button" className="ghost" onClick={noReply} disabled={!cid || busy}>Simulate no reply</button>
          </form>
        </section>
        {view && (
          <aside className="waybill">
            <div className="awb">{view.awb}</div>
            <dl className="facts">{Object.entries(view.tms || { TMS: "not answering" }).map(([k, v]) => (
              <div key={k}><dt>{k.replaceAll("_", " ")}</dt><dd>{v && typeof v === "object" ? Object.values(v).join(", ") : String(v ?? "none")}</dd></div>))}</dl>
            <h2>Timeline</h2>
            <ul className="timeline">{view.timeline.map((t, i) => (
              <li key={i}><time>{new Date(t.at).toLocaleTimeString()}</time>{t.kind.replaceAll("_", " ")}
                <small> {Object.values(t.detail).join(", ")}</small></li>))}</ul>
          </aside>
        )}
      </div>
    </main>
  );
}

function Root() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const changed = () => setHash(location.hash);
    addEventListener("hashchange", changed);
    return () => removeEventListener("hashchange", changed);
  }, []);
  return hash.startsWith("#ops") ? <Ops /> : <App />;
}

createRoot(document.getElementById("root")).render(<Root />);
