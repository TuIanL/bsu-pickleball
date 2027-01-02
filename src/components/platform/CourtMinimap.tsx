import { useMemo, useState } from "react";
import type { BallTrajectoryArtifact, BounceEventsArtifact, FusedPlayerOverlayFrame, PipelineTrackPoint, ReconstructedBallTrajectoryArtifact } from "../../types/report";
import { buildVideoOverlayHud, type HudPoint } from "../../services/videoOverlayHud";
import { canonicalPlayerNumber } from "../../utils/analysisHelpers";
import { resolvePlayerIdentityHue } from "../../utils/overlayPresentation";

const COURT_WIDTH_FT = 20;
const COURT_LENGTH_FT = 44;
const TRACKING_BOUNDS = { xMin: -4, xMax: 24, yMin: -8, yMax: 52 };
const VIEW_WIDTH = 180;
const VIEW_HEIGHT = 330;
const PADDING = 12;
type CourtOrientation = "identity" | "rotate_180" | "mirror_x" | "mirror_y";
interface CourtMinimapProps {
  tracks?: PipelineTrackPoint[];
  ballTrajectory?: BallTrajectoryArtifact | null;
  reconstructedBallTrajectory?: ReconstructedBallTrajectoryArtifact | null;
  bounceEvents?: BounceEventsArtifact | null;
  currentTimeSec: number;
  trailSeconds?: number;
  showBallPoint?: boolean;
  showBallPath?: boolean;
  showBounces?: boolean;
  /** 当前比赛状态（第几回合 / 回合间歇 / 未分析）；没有回合切分时不显示。 */
  playStateLabel?: string | null;
  /** joint 模式展示权威：fused overlay 逐帧实体，携带 bootstrap 回填真实观测，消除启动窗口小地图空白 */
  overlayFrames?: FusedPlayerOverlayFrame[];
  /** 当前展示机位的观看方向；仅影响 SVG 显示，不改变 canonical 轨迹数据。 */
  courtOrientation?: CourtOrientation | null;
}

interface PointMapper {
  scale: number;
  toSvg: (x: number, y: number) => [number, number] | null;
}

function normalizeOrientation(orientation?: CourtOrientation | null): CourtOrientation {
  return orientation === "rotate_180" || orientation === "mirror_x" || orientation === "mirror_y"
    ? orientation
    : "identity";
}

function transformCourtPoint(x: number, y: number, orientation: CourtOrientation): [number, number] {
  switch (orientation) {
    case "rotate_180": return [COURT_WIDTH_FT - x, COURT_LENGTH_FT - y];
    case "mirror_x": return [COURT_WIDTH_FT - x, y];
    case "mirror_y": return [x, COURT_LENGTH_FT - y];
    default: return [x, y];
  }
}

function createMapper(orientation: CourtOrientation): PointMapper {
  const spanX = TRACKING_BOUNDS.xMax - TRACKING_BOUNDS.xMin;
  const spanY = TRACKING_BOUNDS.yMax - TRACKING_BOUNDS.yMin;
  const scale = Math.min((VIEW_WIDTH - PADDING * 2) / spanX, (VIEW_HEIGHT - PADDING * 2) / spanY);
  const offsetX = (VIEW_WIDTH - spanX * scale) / 2;
  const offsetY = (VIEW_HEIGHT - spanY * scale) / 2;

  return {
    scale,
    toSvg: (x, y) => {
      if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
      if (x < TRACKING_BOUNDS.xMin || x > TRACKING_BOUNDS.xMax || y < TRACKING_BOUNDS.yMin || y > TRACKING_BOUNDS.yMax) return null;
      const [displayX, displayY] = transformCourtPoint(x, y, orientation);
      return [
        offsetX + (displayX - TRACKING_BOUNDS.xMin) * scale,
        offsetY + (displayY - TRACKING_BOUNDS.yMin) * scale,
      ];
    },
  };
}

function pointsAttribute(points: Array<[number, number]>): string {
  return points.map((point) => point.join(",")).join(" ");
}

function mappedPoint(mapper: PointMapper, point: HudPoint): [number, number] | null {
  return mapper.toSvg(point.x, point.y);
}

const MAP_SIZES = [["small", "小"], ["medium", "中"], ["large", "大"]] as const;
type MapSize = (typeof MAP_SIZES)[number][0];
const MAP_SIZE_KEY = "pb-court-map-size";
/** 数字每秒刷新 2 次，避免逐帧跳动看不清。 */
const SPEED_REFRESH_PER_SECOND = 2;

function readMapSize(): MapSize {
  try {
    const saved = window.localStorage.getItem(MAP_SIZE_KEY);
    return MAP_SIZES.find(([id]) => id === saved)?.[0] ?? "medium";
  } catch {
    return "medium";
  }
}

export function CourtMinimap({
  tracks = [],
  ballTrajectory,
  reconstructedBallTrajectory,
  bounceEvents,
  currentTimeSec,
  trailSeconds = 3,
  showBallPoint = true,
  showBallPath = true,
  showBounces = true,
  playStateLabel,
  overlayFrames = [],
  courtOrientation,
}: CourtMinimapProps) {
  const normalizedOrientation = normalizeOrientation(courtOrientation);
  const mapper = useMemo(() => createMapper(normalizedOrientation), [normalizedOrientation]);
  const hud = useMemo(
    () => buildVideoOverlayHud(tracks, ballTrajectory, bounceEvents, currentTimeSec, { playerTrailSeconds: trailSeconds, overlayFrames, reconstructedBallTrajectory }),
    [ballTrajectory, bounceEvents, currentTimeSec, tracks, trailSeconds, overlayFrames, reconstructedBallTrajectory],
  );

  const [size, setSize] = useState<MapSize>(readMapSize);
  const selectSize = (next: MapSize) => {
    setSize(next);
    try {
      window.localStorage.setItem(MAP_SIZE_KEY, next);
    } catch {
      // 浏览器禁用本地存储时只在本次生效
    }
  };
  const speedTime = Math.floor(currentTimeSec * SPEED_REFRESH_PER_SECOND) / SPEED_REFRESH_PER_SECOND;
  const speeds = useMemo(
    () => new Map(buildVideoOverlayHud(tracks, null, null, speedTime, { playerTrailSeconds: 2, staleThresholdSeconds: 1, overlayFrames })
      .players.map((player) => [player.playerId, player])),
    [tracks, overlayFrames, speedTime],
  );
  // 名单固定为这场出现过的球员，行不会因为某人短暂丢失而跳动。
  const trackPlayerIds = useMemo(() => {
    const ids = new Set<string>();
    for (const track of tracks) {
      const number = canonicalPlayerNumber(track.track_id);
      if (number !== null) ids.add(`Player_${number}`);
    }
    return ids;
  }, [tracks]);
  const roster = [...new Set([...trackPlayerIds, ...hud.players.map((player) => player.playerId)])].sort();

  const courtPolygon = useMemo(() => [
    mapper.toSvg(0, 0),
    mapper.toSvg(COURT_WIDTH_FT, 0),
    mapper.toSvg(COURT_WIDTH_FT, COURT_LENGTH_FT),
    mapper.toSvg(0, COURT_LENGTH_FT),
  ].filter((point): point is [number, number] => point !== null), [mapper]);
  const trackingPolygon = useMemo(() => [
    mapper.toSvg(TRACKING_BOUNDS.xMin, TRACKING_BOUNDS.yMin),
    mapper.toSvg(TRACKING_BOUNDS.xMax, TRACKING_BOUNDS.yMin),
    mapper.toSvg(TRACKING_BOUNDS.xMax, TRACKING_BOUNDS.yMax),
    mapper.toSvg(TRACKING_BOUNDS.xMin, TRACKING_BOUNDS.yMax),
  ].filter((point): point is [number, number] => point !== null), [mapper]);
  const kitchenPolygons = useMemo(() => [
    [[0, COURT_LENGTH_FT / 2 - 7], [COURT_WIDTH_FT, COURT_LENGTH_FT / 2 - 7], [COURT_WIDTH_FT, COURT_LENGTH_FT / 2], [0, COURT_LENGTH_FT / 2]],
    [[0, COURT_LENGTH_FT / 2], [COURT_WIDTH_FT, COURT_LENGTH_FT / 2], [COURT_WIDTH_FT, COURT_LENGTH_FT / 2 + 7], [0, COURT_LENGTH_FT / 2 + 7]],
  ].map((zone) => zone.map(([x, y]) => mapper.toSvg(x, y)).filter((point): point is [number, number] => point !== null)), [mapper]);
  const netStart = mapper.toSvg(0, COURT_LENGTH_FT / 2);
  const netEnd = mapper.toSvg(COURT_WIDTH_FT, COURT_LENGTH_FT / 2);
  const centreTop = mapper.toSvg(COURT_WIDTH_FT / 2, 0);
  const centreBottom = mapper.toSvg(COURT_WIDTH_FT / 2, COURT_LENGTH_FT);
  // 有任何球员数据就保持地图常在，避免间歇时整块消失又出现。
  const hasData = roster.length > 0 || hud.ballPointCount > 0 || hud.bounces.length > 0;

  if (!hasData) return null;

  return (
    <section
      aria-label="球场移动与球路 HUD"
      className="court-map"
      data-size={size}
      data-testid="court-minimap-hud"
    >
      <div className="court-map__head">
        <strong>球场地图</strong>
        {playStateLabel ? <span data-testid="court-map-state">{playStateLabel}</span> : null}
        <div aria-label="地图大小" role="group">
          {MAP_SIZES.map(([id, label]) => (
            <button aria-label={`地图大小：${label}`} aria-pressed={size === id} key={id} onClick={() => selectSize(id)} type="button">{label}</button>
          ))}
        </div>
      </div>
      <svg className="block h-auto w-full" role="img" viewBox={`0 7 ${VIEW_WIDTH} ${VIEW_HEIGHT - 14}`}>
        <defs>
          <filter id="court-hud-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur result="blur" stdDeviation="2.2" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <rect fill="#07131B" height={VIEW_HEIGHT} width={VIEW_WIDTH} />
        {trackingPolygon.length === 4 ? (
          <polygon data-testid="tracking-boundary" fill="rgba(148,163,184,0.08)" points={pointsAttribute(trackingPolygon)} stroke="rgba(148,163,184,0.22)" strokeDasharray="3 4" strokeWidth="0.8" />
        ) : null}
        {courtPolygon.length === 4 ? <polygon fill="#16314B" points={pointsAttribute(courtPolygon)} /> : null}
        {kitchenPolygons.map((polygon, index) => (
          polygon.length === 4 ? <polygon fill="rgba(56,189,248,0.15)" key={index} points={pointsAttribute(polygon)} /> : null
        ))}
        {courtPolygon.length === 4 ? <polygon data-testid="court-boundary" fill="none" points={pointsAttribute(courtPolygon)} stroke="#D7FBE4" strokeWidth="1.5" /> : null}
        {centreTop && centreBottom ? <line stroke="rgba(215,251,228,0.76)" strokeWidth="1" x1={centreTop[0]} x2={centreBottom[0]} y1={centreTop[1]} y2={centreBottom[1]} /> : null}
        {netStart && netEnd ? <line stroke="#F8FAFC" strokeWidth="2" x1={netStart[0]} x2={netEnd[0]} y1={netStart[1]} y2={netEnd[1]} /> : null}

        {hud.players.map((player) => {
          const color = resolvePlayerIdentityHue(player.playerId);
          const latest = player.latest ? mappedPoint(mapper, player.latest) : null;
          return (
            <g data-player-color={color} data-testid={`hud-player-${player.id}`} key={player.id} opacity={player.stale ? 0.45 : 1} style={{ color }}>
              {player.segments.map((segment, segmentIndex) => {
                const points = segment.map((point) => mappedPoint(mapper, point)).filter((point): point is [number, number] => point !== null);
                return points.length > 1 ? <polyline fill="none" key={segmentIndex} points={pointsAttribute(points)} stroke={color} strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2" /> : null;
              })}
              {latest ? (
                <>
                  {!player.stale ? <circle cx={latest[0]} cy={latest[1]} fill={color} filter="url(#court-hud-glow)" opacity="0.32" r="10" /> : null}
                  <circle cx={latest[0]} cy={latest[1]} fill={color} r="4.5" stroke="#07131B" strokeDasharray={player.stale ? "2 1.5" : undefined} strokeWidth="1.4" />
                  <text fill="#F8FAFC" fontSize="7.4" fontWeight="800" paintOrder="stroke" stroke="#07131B" strokeWidth="2.4" textAnchor="middle" x={latest[0]} y={latest[1] - 8}>{player.label}{player.stale ? "?" : ""}</text>
                </>
              ) : null}
            </g>
          );
        })}

        {showBallPath ? hud.ballSegments.map((segment, segmentIndex) => segment.slice(1).map((point, index) => {
          const previous = mappedPoint(mapper, segment[index]);
          const current = mappedPoint(mapper, point);
          if (!previous || !current) return null;
          return <line key={`${segmentIndex}-${point.timestampSeconds}`} stroke={point.interpolated ? "rgba(217,255,63,0.48)" : "#D9FF3F"} strokeDasharray={point.interpolated ? "3 3" : undefined} strokeLinecap="round" strokeWidth="2.2" x1={previous[0]} x2={current[0]} y1={previous[1]} y2={current[1]} />;
        })) : null}
        {showBallPoint && hud.ballLatest ? (() => {
          const latest = mappedPoint(mapper, hud.ballLatest);
          return latest ? <g data-testid="hud-ball-current" filter="url(#court-hud-glow)"><circle cx={latest[0]} cy={latest[1]} fill="none" r="7" stroke="#D9FF3F" strokeWidth="1.2" /><circle cx={latest[0]} cy={latest[1]} fill="#F8FAFC" r="3.3" stroke="#D9FF3F" strokeWidth="2" /></g> : null;
        })() : null}
        {showBounces ? hud.bounces.map((bounce) => {
          const point = mappedPoint(mapper, bounce.point);
          return point ? <g data-testid="hud-bounce" key={bounce.id} opacity={bounce.active ? 1 : 0.38} transform={`translate(${point[0]} ${point[1]})`}><path d="M0,-5 L5,0 L0,5 L-5,0 Z" fill="none" stroke="#FB923C" strokeWidth={bounce.active ? "2" : "1.2"} /><circle fill="#FB923C" r="1.5" /></g> : null;
        }) : null}
        <text fill="rgba(226,232,240,0.58)" fontSize="5.8" fontWeight="700" x="12" y={(netStart?.[1] ?? 0) - 4}>球网</text>
      </svg>
      {roster.length ? (
        <div className="court-map__speeds">
          <p>移动速度（米/秒）</p>
          <dl>
            {roster.map((playerId) => {
              const player = speeds.get(playerId);
              const speed = player && !player.stale ? player.speedMetersPerSecond : null;
              return (
                <div data-testid={`court-map-speed-${playerId}`} key={playerId}>
                  <dt><i style={{ backgroundColor: resolvePlayerIdentityHue(playerId) }} />{playerId.replace("Player_", "P")}</dt>
                  <dd data-missing={speed === null}>{speed === null ? "看不到" : speed.toFixed(1)}</dd>
                </div>
              );
            })}
          </dl>
        </div>
      ) : null}
    </section>
  );
}
