// Glowing animated orb. Colour shifts by state:
//   idle     -> amber/blue, slow pulse
//   listening-> green, faster pulse
//   thinking -> purple, rotating ring
//   speaking -> cyan, breathing pulse
// Pure CSS + divs (no canvas, no deps) so it works offline anywhere.
export default function Orb({ state }) {
  return (
    <div className={`orb-wrap orb-${state}`} role="img" aria-label={`Ramalah orb, state: ${state}`}>
      <div className="orb-ring orb-ring-1" />
      <div className="orb-ring orb-ring-2" />
      <div className="orb-ring orb-ring-3" />
      <div className="orb-core">
        <div className="orb-inner" />
      </div>
    </div>
  );
}
