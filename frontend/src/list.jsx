import { useEffect, useState } from "react";
import { opsApi } from "./ops.jsx";

export const REASONS = { CUSTOMER_NOT_REACHABLE: "Not reachable", ADDRESS_ISSUE: "Address issue",
  CUSTOMER_REFUSED: "Refused", COD_NOT_READY: "Cash not ready", FUTURE_DELIVERY_REQUESTED: "Later delivery" };
export const STATES = { open: "Open", confirm: "Awaiting confirmation", done: "Resolved", closed: "Closed", handoff: "Needs ops", opted_out: "Opted out" };
const LANGUAGES = { en: "English", hinglish: "Hinglish", hi: "Hindi", ta: "Tamil" };

export default function List({ open, selected }) {
  const [filter, setFilter] = useState({ q: "", state: "", reason: "", language: "", brand: "", takeover: false, page: 1 });
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    const load = () => opsApi(`/conversations?${new URLSearchParams(filter)}`)
      .then((d) => { if (live) { setData(d); setError(""); } })
      .catch((e) => live && setError(e.message));
    load();
    const timer = setInterval(load, 5000);
    return () => { live = false; clearInterval(timer); };
  }, [filter]);
  const set = (key, value) => setFilter((f) => ({ ...f, page: 1, [key]: value }));
  const choose = (key, label, options) => (
    <select aria-label={label} value={filter[key]} onChange={(e) => set(key, e.target.value)}>
      <option value="">{label}: all</option>
      {Object.entries(options).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
    </select>
  );
  const pages = data ? Math.max(1, Math.ceil(data.total / data.per_page)) : 1;
  return (
    <section>
      <div className="filters">
        <input aria-label="Search AWB" placeholder="Search AWB" value={filter.q} onChange={(e) => set("q", e.target.value)} />
        {choose("state", "Status", STATES)}
        {choose("reason", "Reason", REASONS)}
        {choose("language", "Language", LANGUAGES)}
        {choose("brand", "Brand", Object.fromEntries((data?.brands || []).map((b) => [b, b])))}
        <label><input type="checkbox" checked={filter.takeover} onChange={(e) => set("takeover", e.target.checked)} /> Taken over</label>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll">
        <table>
          <thead><tr><th>AWB</th><th>Brand</th><th>Reason</th><th>Language</th><th>Status</th><th>Last activity</th></tr></thead>
          <tbody>{data?.rows.map((r) => (
            <tr key={r.id} className={r.id === selected ? "selected" : ""}>
              <td><button className="link awb" onClick={() => open(r.id)}>{r.awb}</button>{r.demo && <small>demo</small>}</td>
              <td>{r.brand}</td><td>{REASONS[r.reason] || r.reason}</td><td>{LANGUAGES[r.language]}</td>
              <td><span className={`pill pill-${r.state}`}>{STATES[r.state] || r.state}</span>{r.takeover && <small>desk</small>}</td>
              <td>{new Date(r.last_at).toLocaleString()}</td>
            </tr>))}</tbody>
        </table>
      </div>
      <div className="pager">
        <button disabled={filter.page <= 1} onClick={() => setFilter({ ...filter, page: filter.page - 1 })}>Previous</button>
        <span>Page {filter.page} of {pages} · {data?.total ?? 0} conversations</span>
        <button disabled={filter.page >= pages} onClick={() => setFilter({ ...filter, page: filter.page + 1 })}>Next</button>
      </div>
    </section>
  );
}
