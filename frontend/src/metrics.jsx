import { useEffect, useState } from "react";
import { opsApi } from "./ops.jsx";

const HERO = ["rescued_percent", "Rescued"];
const CARDS = [["contacted", "Contacted"], ["replied", "Replied"], ["resolved", "Resolved"],
  ["rescued", "Rescued count"], ["median_minutes", "Median minutes to resolve"]];

export function useMetrics() {
  const [m, setM] = useState(null);
  useEffect(() => {
    const load = () => opsApi("/metrics").then(setM).catch(() => {});
    load();
    const timer = setInterval(load, 15000);
    return () => clearInterval(timer);
  }, []);
  return m;
}

export default function Metrics() {
  const m = useMetrics();
  if (!m) return null;
  return (
    <dl className="dash">
      <div className="stat hero"><dt>{HERO[1]}</dt><dd>{m[HERO[0]] ?? "–"}%</dd></div>
      {CARDS.map(([k, label]) => (
        <div className="stat" key={k}><dt>{label}</dt><dd>{m[k] ?? "–"}</dd></div>))}
    </dl>
  );
}

export function MetricsInfo() {
  const m = useMetrics();
  if (!m) return null;
  const allCards = [HERO, ...CARDS];
  return (
    <div>
      <p className="tab-lede">{m.demo_orders} of the contacted are demo test orders.</p>
      <ul>{allCards.map(([k, label]) => <li key={k}><b>{label}:</b> {m.definitions[k]}</li>)}</ul>
    </div>
  );
}
