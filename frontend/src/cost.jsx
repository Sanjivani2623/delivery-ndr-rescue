import { useEffect, useState } from "react";
import { opsApi } from "./ops.jsx";

export default function Cost() {
  const [volume, setVolume] = useState(2000);
  const [rate, setRate] = useState(35);
  const [c, setC] = useState(null);
  useEffect(() => {
    if (volume >= 1 && rate >= 1 && rate <= 100)
      opsApi(`/cost?monthly_ndrs=${Math.round(volume)}&rescue_percent=${rate}`).then(setC).catch(() => {});
  }, [volume, rate]);
  if (!c) return null;
  const m = c.measured;
  return (
    <div>
      <p className="tab-lede">Projected cost per rescued shipment: <b>₹{c.projected_inr}</b></p>
      <div className="filters">
        <label>Failed deliveries a month <input type="number" min="1" value={volume} onChange={(e) => setVolume(e.target.value)} /></label>
        <label>Rescue rate % <input type="number" min="1" max="100" value={rate} onChange={(e) => setRate(e.target.value)} /></label>
      </div>
      <p>Gemini ₹{c.parts.gemini} + messaging ₹{c.parts.messaging} + hosting ₹{c.parts.hosting}</p>
      <p>So far in this database: {m.gemini_calls} Gemini calls (₹{m.gemini_inr}), {m.messages_sent} messages (₹{m.messaging_inr}),
        {" "}{m.rescued} rescued. Gemini and messaging per rescued: {m.usage_inr_per_rescued == null ? "no rescue yet" : `₹${m.usage_inr_per_rescued}`}.</p>
      <ul>{c.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
    </div>
  );
}
