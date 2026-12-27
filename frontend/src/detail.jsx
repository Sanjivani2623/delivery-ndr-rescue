import { useCallback, useEffect, useState } from "react";
import { opsApi } from "./ops.jsx";
import { REASONS, STATES } from "./list.jsx";

export default function Detail({ cid }) {
  const [c, setC] = useState(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => opsApi(`/conversations/${cid}`).then(setC).catch((e) => setError(e.message)), [cid]);
  useEffect(() => {
    load();
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [load]);
  const act = async (path, body) => {
    setError("");
    try { await opsApi(`/conversations/${cid}/${path}`, body); await load(); return true; }
    catch (e) { setError(e.message); return false; }
  };
  const send = async (e) => {
    e.preventDefault();
    if (draft.trim() && await act("messages", { text: draft })) setDraft("");
  };
  if (!c) return <p>{error || "Loading"}</p>;
  return (
    <section className="columns">
      <div className="chat">
        <div className="conv-head">
          <span className="awb">{c.awb}</span>
          <span className={`pill pill-${c.state}`}>{STATES[c.state] || c.state}</span>
          <span className="label">{c.brand} · {REASONS[c.reason] || c.reason}</span>
        </div>
        <div className="conv-actions">
          <button className={c.takeover ? "ghost" : "primary"} onClick={() => act("takeover", { on: !c.takeover })}>
            {c.takeover ? "Hand back to agent" : "Take over"}
          </button>
          <a href={`#chat=${c.id}`} target="_blank" rel="noreferrer">Open customer chat</a>
          {c.takeover && <span className="silent">Agent is silent</span>}
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <ol aria-live="polite">{c.messages.map((m) => (
          <li key={m.id} className={m.sender}><small>{m.sender} · {new Date(m.at).toLocaleTimeString()}</small>{m.text}</li>))}</ol>
        <form onSubmit={send}>
          <input aria-label="Desk reply" value={draft} onChange={(e) => setDraft(e.target.value)}
            disabled={!c.takeover || c.state === "opted_out"} placeholder={c.takeover ? "Reply to the customer" : "Take over to reply"} />
          <button disabled={!c.takeover || c.state === "opted_out"}>Send</button>
        </form>
      </div>
      <aside className="waybill">
        <h2>Timeline</h2>
        <ul className="timeline">{c.timeline.map((t, i) => (
          <li key={i}><time>{new Date(t.at).toLocaleString()}</time>{t.kind.replaceAll("_", " ")}
            <small> {Object.values(t.detail).join(", ")}</small></li>))}</ul>
      </aside>
    </section>
  );
}
