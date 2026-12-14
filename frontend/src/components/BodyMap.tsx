import type { MouseEvent } from "react";
import type { BodySide, Spot } from "../api/types";

interface BodyMapProps {
  side: BodySide;
  spots: Spot[];
  selectedSpotId: string | null;
  dueSpotIds: Set<string>;
  pendingPin: { x: number; y: number } | null;
  repositioningLabel?: string | null;
  onChangeSide: (side: BodySide) => void;
  onSelectSpot: (spotId: string) => void;
  onPlacePin: (coords: { x: number; y: number }) => void;
}

const SIDES: { id: BodySide; label: string }[] = [
  { id: "front", label: "Front" },
  { id: "back", label: "Back" },
  { id: "left", label: "Left" },
  { id: "right", label: "Right" },
];

const STATUS_COLORS: Record<Spot["status"], string> = {
  active: "#0f766e",
  monitoring: "#d97706",
  resolved: "#64748b",
  excised: "#7c3aed",
  archived: "#94a3b8",
};

function FrontBackSilhouette({ side }: { side: "front" | "back" }) {
  return (
    <g fill="#e2e8f0" stroke="#64748b" strokeWidth="1.4" strokeLinejoin="round">
      {/* Head & neck */}
      <ellipse cx="100" cy="30" rx="18" ry="22" />
      <rect x="92" y="50" width="16" height="14" rx="4" />
      {/* Torso + arms + legs */}
      <path
        d="M 92 62
           L 64 68 C 52 71 45 80 42 96 L 26 168 C 23 180 28 190 36 190
           C 43 190 48 182 52 168 L 64 114 L 66 192
           L 60 290 L 58 368 C 58 378 66 384 74 384 C 82 384 87 377 88 366
           L 96 254 L 100 242 L 104 254 L 112 366
           C 113 377 118 384 126 384 C 134 384 142 378 142 368 L 140 290
           L 134 192 L 136 114 L 148 168 C 152 182 157 190 164 190
           C 172 190 177 180 174 168 L 158 96 C 155 80 148 71 136 68
           L 108 62 Z"
      />
      {/* Subtle orientation cues */}
      {side === "front" ? (
        <g fill="none" stroke="#94a3b8" strokeWidth="1">
          <path d="M 78 88 Q 100 94 122 88" />
          <line x1="100" y1="92" x2="100" y2="178" strokeDasharray="3 4" />
          <circle cx="100" cy="178" r="2.2" />
        </g>
      ) : (
        <g fill="none" stroke="#94a3b8" strokeWidth="1">
          <line x1="100" y1="68" x2="100" y2="195" strokeDasharray="3 3" />
          <path d="M 74 88 Q 86 106 82 126" />
          <path d="M 126 88 Q 114 106 118 126" />
        </g>
      )}
    </g>
  );
}

function ProfileSilhouette({ side }: { side: "left" | "right" }) {
  const transform = side === "right" ? "translate(200,0) scale(-1,1)" : undefined;
  return (
    <g
      transform={transform}
      fill="#e2e8f0"
      stroke="#64748b"
      strokeWidth="1.4"
      strokeLinejoin="round"
    >
      {/* Head facing left for 'left' view, mirrored for 'right' view */}
      <path d="M 96 10 C 110 10 118 20 117 34 C 116 44 109 51 104 53 L 106 64 L 91 64 L 90 52 C 82 50 78 44 79 38 L 75 34 L 79 29 C 80 17 86 10 96 10 Z" />
      {/* Torso + leg */}
      <path
        d="M 88 64 C 78 72 76 92 78 122 C 80 146 78 172 82 198
           L 84 294 L 82 370 C 82 379 72 384 68 384 C 66 384 65 379 71 374
           L 99 384 C 107 384 111 378 111 368 L 114 288
           C 118 242 124 214 122 184 C 120 156 125 130 124 98
           C 123 76 114 66 105 64 Z"
      />
      {/* Arm outline along side */}
      <path
        d="M 98 82 C 92 84 89 94 91 114 L 95 174 C 96 184 102 188 108 186
           C 113 184 114 176 112 166 L 108 112 C 107 92 104 82 98 82 Z"
        fill="#f1f5f9"
      />
    </g>
  );
}

export function BodyMap({
  side,
  spots,
  selectedSpotId,
  dueSpotIds,
  pendingPin,
  repositioningLabel = null,
  onChangeSide,
  onSelectSpot,
  onPlacePin,
}: BodyMapProps) {
  const visibleSpots = spots.filter((s) => s.body_side === side);

  function handleSvgClick(e: MouseEvent<SVGSVGElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    const y = Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height));
    onPlacePin({ x: Number(x.toFixed(4)), y: Number(y.toFixed(4)) });
  }

  return (
    <div className="card bodymap-card">
      <div className="bodymap-header">
        <div>
          <h2>Body Map</h2>
          {repositioningLabel ? (
            <p className="reposition-banner">
              Tap the new location on any side to move pin for{" "}
              <strong>{repositioningLabel}</strong>.
            </p>
          ) : (
            <p className="muted small">
              Tap anywhere on the body to pin a new spot, or tap an existing pin.
            </p>
          )}
        </div>
        <div className="segmented" role="tablist" aria-label="Body side">
          {SIDES.map((s) => (
            <button
              key={s.id}
              type="button"
              role="tab"
              aria-selected={side === s.id}
              className={side === s.id ? "seg-btn seg-active" : "seg-btn"}
              onClick={() => onChangeSide(s.id)}
            >
              {s.label}
            </button>
          ))}
        </div>
      </div>

      <div className="bodymap-stage">
        <svg
          viewBox="0 0 200 400"
          className="bodymap-svg"
          role="img"
          aria-label={`${side} body diagram`}
          onClick={handleSvgClick}
        >
          {/* Subtle grid */}
          <rect x="0" y="0" width="200" height="400" rx="12" fill="#f8fafc" />
          <text x="10" y="18" fontSize="9" fill="#94a3b8" fontFamily="sans-serif">
            {side.toUpperCase()} VIEW
          </text>

          {side === "front" || side === "back" ? (
            <FrontBackSilhouette side={side} />
          ) : (
            <ProfileSilhouette side={side} />
          )}

          {/* Existing spot pins */}
          {visibleSpots.map((spot) => {
            const cx = spot.map_x * 200;
            const cy = spot.map_y * 400;
            const isSelected = spot.id === selectedSpotId;
            const isDue = dueSpotIds.has(spot.id);
            const fill = STATUS_COLORS[spot.status];

            return (
              <g
                key={spot.id}
                className="spot-pin"
                onClick={(ev) => {
                  ev.stopPropagation();
                  onSelectSpot(spot.id);
                }}
              >
                {isDue ? (
                  <circle
                    cx={cx}
                    cy={cy}
                    r={isSelected ? 11 : 9}
                    fill="none"
                    stroke="#dc2626"
                    strokeWidth="1.8"
                    strokeDasharray="2 2"
                  />
                ) : null}
                <circle
                  cx={cx}
                  cy={cy}
                  r={isSelected ? 6.5 : 5}
                  fill={fill}
                  stroke="#ffffff"
                  strokeWidth="1.8"
                />
                <title>
                  {spot.label} ({spot.status})
                </title>
              </g>
            );
          })}

          {/* Pending placement crosshair */}
          {pendingPin ? (
            <g pointerEvents="none">
              <circle
                cx={pendingPin.x * 200}
                cy={pendingPin.y * 400}
                r="7"
                fill="#0284c7"
                fillOpacity="0.25"
                stroke="#0284c7"
                strokeWidth="1.8"
              />
              <circle cx={pendingPin.x * 200} cy={pendingPin.y * 400} r="2.2" fill="#0284c7" />
            </g>
          ) : null}
        </svg>

        <div className="bodymap-legend">
          <span>
            <i className="dot" style={{ background: STATUS_COLORS.active }} /> Active
          </span>
          <span>
            <i className="dot" style={{ background: STATUS_COLORS.monitoring }} /> Monitoring
          </span>
          <span>
            <i className="dot dot-due" /> Due check-in
          </span>
        </div>
      </div>
    </div>
  );
}
