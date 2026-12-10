import type { ShotLanding } from "../../../types/shotLandings";

// target_x_ft / target_y_ft are full-court feet in the target frame (net at y=22,
// target half y in 22..44). Draw the whole 20x44 court with the target baseline at
// the top so it matches the project12 zone grid (VD row on top, K row at the net).
const COURT_WIDTH_FT = 20;
const COURT_LENGTH_FT = 44;
const NET_Y_FT = 22;
const KITCHEN_FT = 7;

export function toCourtMapY(targetYFt: number) {
  return COURT_LENGTH_FT - targetYFt;
}

export function LandingCourtMap({ landings, selectedId, onSelect }: { landings: ShotLanding[]; selectedId?: string; onSelect: (id: string) => void }) {
  const points = landings.filter((item) => Number.isFinite(item.target_x_ft) && Number.isFinite(item.target_y_ft));
  const net = toCourtMapY(NET_Y_FT);
  return (
    <svg aria-label="连续落点球场图" className="h-auto w-full rounded-xl bg-[var(--ui-display-court)]" viewBox={`-2 -2 ${COURT_WIDTH_FT + 4} ${COURT_LENGTH_FT + 4}`}>
      <rect x="0" y="0" width={COURT_WIDTH_FT} height={COURT_LENGTH_FT} fill="#34865d" stroke="white" strokeWidth=".25" />
      <line x1="0" y1={net - KITCHEN_FT} x2={COURT_WIDTH_FT} y2={net - KITCHEN_FT} stroke="white" strokeWidth=".2" />
      <line x1="0" y1={net + KITCHEN_FT} x2={COURT_WIDTH_FT} y2={net + KITCHEN_FT} stroke="white" strokeWidth=".2" />
      <line x1={COURT_WIDTH_FT / 2} y1="0" x2={COURT_WIDTH_FT / 2} y2={net - KITCHEN_FT} stroke="white" strokeWidth=".2" />
      <line x1={COURT_WIDTH_FT / 2} y1={net + KITCHEN_FT} x2={COURT_WIDTH_FT / 2} y2={COURT_LENGTH_FT} stroke="white" strokeWidth=".2" />
      <line x1="-1" y1={net} x2={COURT_WIDTH_FT + 1} y2={net} stroke="#e8faf0" strokeWidth=".45" />
      <text x={COURT_WIDTH_FT / 2} y={net / 2} textAnchor="middle" fontSize="1.2" fill="#d1fae5" opacity=".6">对方半场</text>
      <text x={COURT_WIDTH_FT / 2} y={net + KITCHEN_FT + (COURT_LENGTH_FT - net - KITCHEN_FT) / 2} textAnchor="middle" fontSize="1.2" fill="#d1fae5" opacity=".6">己方半场</text>
      {points.map((item) => (
        <circle key={item.landing_id} cx={item.target_x_ft!} cy={toCourtMapY(item.target_y_ft!)}
          r={selectedId === item.shot_id ? .62 : .38}
          fill={item.court_location === "outside_court" ? "#fb923c" : item.target_relation === "target_half" ? "#fef08a" : "#93c5fd"}
          stroke={selectedId === item.shot_id ? "white" : "#173b2a"} strokeWidth=".18"
          onClick={() => onSelect(item.shot_id)} className="cursor-pointer" />
      ))}
    </svg>
  );
}
