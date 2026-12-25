import { strokeLabelHalfWidth, strokeLabelPosition, strokeLabels, type StrokeShot } from "../../services/strokeLabels";
import { Bone, Box, Tag, CircleDot, CirclePause, Diamond, FastForward, Map, Maximize2, Minimize2, Pause, Play, Route, Ruler, Volume2, VolumeX } from "lucide-react";
import React, { useEffect, useMemo, useRef, useState, type CSSProperties, type ChangeEvent } from "react";
import { useOverlayPlayback } from "../../hooks/useOverlayPlayback";
import type {
  BallTrajectoryArtifact,
  BounceEventsArtifact,
  FusedPlayerOverlayArtifact,
  FusedPlayerOverlayEntity,
  FusedPlayerOverlayFrame,
  MatchSummary,
  PipelineTrackPoint,
  PlayerMarker,
  PoseOverlayArtifact,
  ReconstructedBallTrajectoryArtifact,
  ServeEventsArtifact,
  TimelineMarker,
  TrackingOverlayArtifact,
  VideoOverlayLabel,
} from "../../types/report";
import { resolveDetectionFrame, resolveFusedPlayerOverlayFrame, resolvePoseFrame } from "./videoOverlayPlayback";
import { CourtMinimap } from "./CourtMinimap";
import { formatPlayerId } from "../../utils/analysisHelpers";
import { selectVisualOverlay } from "../../services/visualOverlayViews";
import { serveRallyStripEnabled } from "../../config/featureFlags";
import {
  resolveDisplayGeometry,
  resolveEffectiveDisplayState,
  resolveEvidencePresentation,
  resolvePlayerIdentityHue,
} from "../../utils/overlayPresentation";
import {
  canonicalTimeToSourceTimeMs,
  sourceTimeToCanonicalTimeMs,
  type DisplayTimeMapping,
} from "../../utils/multiviewDisplay";
import type { DisplayViewGeometry } from "../../types/videoCourtOverlay";
import { buildCourtOverlayGeometry, buildNetOverlayPoints, clipNetOverlayPointsToCourt } from "../../services/videoCourtOverlay";
import { VideoCourtOverlay } from "./VideoCourtOverlay";
import { RallyCueOverlay } from "./RallyCueOverlay";
import {
  useAutoRallyPlayback,
  type AutoRallyCue,
  type AutoRallySegment,
  type RallyNavigationRequest,
} from "../../hooks/useAutoRallyPlayback";

const BOUNCE_MARKER_WINDOW_SECONDS = 0.35;
const MAX_VISIBLE_BOUNCE_MARKERS = 3;
const BALL_TRAIL_SECONDS = 1.2;
const BALL_PATH_GAP_SECONDS = 0.7;
const MAX_BALL_PATH_POINTS = 84;
const HYBRID_SEGMENT_RETENTION_SECONDS = 0.8;
const EMPTY_AUTO_RALLY_SEGMENTS: AutoRallySegment[] = [];

interface VideoAnalysisCardProps {
  compact?: boolean;
  labels: VideoOverlayLabel[];
  ballTrajectory?: BallTrajectoryArtifact | null;
  ballTrajectoryDetail?: string;
  ballTrajectoryLoadState?: OverlayLoadState;
  ballTrajectoryStatus?: string;
  reconstructedBallTrajectory?: ReconstructedBallTrajectoryArtifact | null;
  trajectoryViewId?: string;
  bounceEvents?: BounceEventsArtifact | null;
  bounceEventsDetail?: string;
  bounceEventsLoadState?: OverlayLoadState;
  bounceEventsStatus?: string;
  match: MatchSummary;
  players: PlayerMarker[];
  poseOverlayDetail?: string;
  poseOverlayLoadState?: OverlayLoadState;
  poseOverlayStatus?: string;
  poseOverlay?: PoseOverlayArtifact | null;
  shots?: readonly StrokeShot[];
  serveEvents?: ServeEventsArtifact | null;
  serveEventsDetail?: string;
  serveEventsLoadState?: OverlayLoadState;
  serveEventsStatus?: string;
  timeline: TimelineMarker[];
  trackingOverlayDetail?: string;
  trackingOverlayLoadState?: OverlayLoadState;
  trackingOverlayStatus?: string;
  trackingOverlay?: TrackingOverlayArtifact | null;
  /** joint 模式正式球员叠加层（multiview-fused-player-overlay.v1），优先于 trackingOverlay */
  fusedPlayerOverlay?: FusedPlayerOverlayArtifact | null;
  fusedPlayerOverlayDetail?: string;
  fusedPlayerOverlayLoadState?: OverlayLoadState;
  fusedPlayerOverlayStatus?: string;
  /** 当前结果展示视角；与分析任务 referenceViewId 分离。 */
  displayViewId?: string;
  displayViewOptions?: Array<{ id: string; label: string; available: boolean; reason?: string }>;
  onDisplayViewChange?: (viewId: string) => void;
  displayViewNotice?: string;
  displayTimeMapping?: DisplayTimeMapping;
  displayCourtOrientation?: "identity" | "rotate_180" | "mirror_x" | "mirror_y" | null;
  displayViewGeometry?: DisplayViewGeometry | null;
  videoSrc?: string;
  /** H.264 源视频兜底：当 videoSrc（overlay 视频）编码不被浏览器支持时自动回退 */
  fallbackVideoSrc?: string;
  /** 管线轨迹点（含 court_point 球场坐标），用于实时小地图 */
  pipelineTracks?: PipelineTrackPoint[];
  /** 证据 seek 契约：video metadata loaded 后跳转到该毫秒位置 */
  seekToMs?: number;
  /** 仅数据分析视图传入；省略时播放器 DOM 与交互保持原样。 */
  autoRallySegments?: AutoRallySegment[];
  autoSkipUnavailableReason?: string | null;
  rallyNavigationRequest?: RallyNavigationRequest | null;
  onPlaybackToggle?: (canonicalPlayheadMs: number, playing: boolean) => void;
  onActiveRallyChange?: (rally: AutoRallyCue | null) => void;
  headerInfo?: React.ReactNode;
}

type OverlayLoadState = "idle" | "loading" | "available" | "unavailable" | "failed";

type ServeMarker = ReturnType<typeof resolveServeMarkers>[number];

const toneClass = {
  advantage: "border-[var(--ui-brand)]/40 bg-[var(--ui-brand-solid)]/15 text-[var(--ui-surface-success-badge)]",
  risk: "border-[var(--ui-stage)]/40 bg-[var(--ui-stage)]/15 text-[var(--ui-display-amber)]",
  error: "border-[var(--ui-danger-strong)]/40 bg-[var(--ui-danger-solid)]/15 text-[var(--ui-display-red)]",
  training: "border-[var(--ui-info)]/40 bg-[var(--ui-info-solid)]/15 text-[var(--ui-display-blue)]",
};

const markerClass = {
  advantage: "bg-[var(--ui-brand-solid)]",
  risk: "bg-[var(--ui-stage)]",
  error: "bg-[var(--ui-danger-solid)]",
  training: "bg-[var(--ui-info-solid)]",
};

export function VideoAnalysisCard({
  compact = false,
  labels,
  ballTrajectory,
  ballTrajectoryDetail,
  ballTrajectoryLoadState = "idle",
  ballTrajectoryStatus,
  reconstructedBallTrajectory,
  trajectoryViewId,
  bounceEvents,
  bounceEventsDetail,
  bounceEventsLoadState = "idle",
  bounceEventsStatus,
  match,
  players,
  poseOverlayDetail,
  poseOverlayLoadState = "idle",
  poseOverlayStatus,
  poseOverlay,
  shots,
  serveEvents,
  serveEventsDetail,
  serveEventsLoadState = "idle",
  serveEventsStatus,
  timeline,
  trackingOverlayDetail,
  trackingOverlayLoadState = "idle",
  trackingOverlayStatus,
  trackingOverlay,
  fusedPlayerOverlay,
  fusedPlayerOverlayDetail,
  fusedPlayerOverlayLoadState = "idle",
  fusedPlayerOverlayStatus,
  displayViewId,
  displayViewOptions,
  onDisplayViewChange,
  displayViewNotice,
  displayTimeMapping,
  displayCourtOrientation,
  displayViewGeometry,
  videoSrc,
  fallbackVideoSrc,
  pipelineTracks,
  seekToMs,
  autoRallySegments,
  autoSkipUnavailableReason,
  rallyNavigationRequest,
  onPlaybackToggle,
  onActiveRallyChange,
  headerInfo,
}: VideoAnalysisCardProps) {
  if (videoSrc) {
    return (
      <article className="sport-card relative">
        <VideoCardHeader match={match} headerInfo={headerInfo} />
        <RealVideoOverlay
          match={match}
          ballTrajectory={ballTrajectory}
          ballTrajectoryDetail={ballTrajectoryDetail}
          ballTrajectoryLoadState={ballTrajectoryLoadState}
          ballTrajectoryStatus={ballTrajectoryStatus}
          reconstructedBallTrajectory={reconstructedBallTrajectory}
          trajectoryViewId={trajectoryViewId}
          bounceEvents={bounceEvents}
          bounceEventsDetail={bounceEventsDetail}
          bounceEventsLoadState={bounceEventsLoadState}
          bounceEventsStatus={bounceEventsStatus}
          poseOverlay={poseOverlay}
          poseOverlayDetail={poseOverlayDetail}
          poseOverlayLoadState={poseOverlayLoadState}
          poseOverlayStatus={poseOverlayStatus}
          shots={shots}
          serveEvents={serveEvents}
          serveEventsDetail={serveEventsDetail}
          serveEventsLoadState={serveEventsLoadState}
          serveEventsStatus={serveEventsStatus}
          trackingOverlay={trackingOverlay}
          trackingOverlayDetail={trackingOverlayDetail}
          trackingOverlayLoadState={trackingOverlayLoadState}
          trackingOverlayStatus={trackingOverlayStatus}
          fusedPlayerOverlay={fusedPlayerOverlay}
          fusedPlayerOverlayDetail={fusedPlayerOverlayDetail}
          fusedPlayerOverlayLoadState={fusedPlayerOverlayLoadState}
          fusedPlayerOverlayStatus={fusedPlayerOverlayStatus}
          displayViewId={displayViewId}
          displayViewOptions={displayViewOptions}
          onDisplayViewChange={onDisplayViewChange}
          displayViewNotice={displayViewNotice}
          displayTimeMapping={displayTimeMapping}
          displayCourtOrientation={displayCourtOrientation}
          displayViewGeometry={displayViewGeometry}
          videoSrc={videoSrc}
          fallbackVideoSrc={fallbackVideoSrc}
          pipelineTracks={pipelineTracks}
          seekToMs={seekToMs}
          autoRallySegments={autoRallySegments}
          autoSkipUnavailableReason={autoSkipUnavailableReason}
          rallyNavigationRequest={rallyNavigationRequest}
          onPlaybackToggle={onPlaybackToggle}
          onActiveRallyChange={onActiveRallyChange}
        />
      </article>
    );
  }

  return (
    <article className="sport-card relative">
      <VideoCardHeader match={match} headerInfo={headerInfo} />

      <div className="relative aspect-video overflow-hidden bg-[var(--ui-display-panel)]">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_45%,rgba(34,197,94,0.1),transparent_35%),linear-gradient(135deg,rgba(47,128,237,0.22),transparent_42%),linear-gradient(180deg,#151A1F,#080C10)]" />
        <div className="absolute inset-4 rounded-[1.75rem] border border-white/10 bg-black/20 shadow-[inset_0_0_80px_rgba(0,0,0,0.5)]" />

        <svg
          className="absolute inset-0 h-full w-full"
          viewBox="0 0 100 56"
          role="img"
          aria-label="模拟匹克球视频分析，包含场地线和人员移动位置"
        >
          <defs>
            <filter id="glow">
              <feGaussianBlur result="blur" stdDeviation="1.2" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>
          <rect x="12" y="7" width="76" height="42" rx="1.5" fill="rgba(47,128,237,0.14)" />
          <rect x="12" y="7" width="76" height="42" rx="1.5" fill="none" stroke="rgba(255,255,255,0.55)" strokeWidth="0.55" />
          <line x1="50" x2="50" y1="7" y2="49" stroke="rgba(255,255,255,0.55)" strokeWidth="0.45" />
          <line x1="12" x2="88" y1="28" y2="28" stroke="rgba(255,255,255,0.7)" strokeWidth="0.55" />
          <line x1="12" x2="88" y1="21.5" y2="21.5" stroke="rgba(34,197,94,0.62)" strokeWidth="0.45" />
          <line x1="12" x2="88" y1="34.5" y2="34.5" stroke="rgba(34,197,94,0.62)" strokeWidth="0.45" />
          <line x1="12" x2="88" y1="7" y2="7" stroke="rgba(255,255,255,0.55)" strokeWidth="0.45" />
          <line x1="12" x2="88" y1="49" y2="49" stroke="rgba(255,255,255,0.55)" strokeWidth="0.45" />
          <rect x="12" y="21.5" width="76" height="13" fill="rgba(34,197,94,0.045)" />

          <polyline
            fill="none"
            filter="url(#glow)"
            points="28,42 36,39 45,34 57,36 65,41 54,46 48,45"
            stroke="#22C55E"
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeWidth="1.1"
          />
          <circle cx="28" cy="42" r="2.1" fill="#D9FF3F" stroke="#071008" strokeWidth="0.35" />
          <circle cx="54" cy="46" r="2.1" fill="#2F80ED" stroke="#071008" strokeWidth="0.35" />
          <circle cx="66" cy="41" r="5.6" fill="rgba(34,197,94,0.12)" />
          <circle cx="35" cy="39" r="4.8" fill="rgba(255,149,0,0.1)" />
          <circle cx="63" cy="38" r="4.2" fill="rgba(255,77,79,0.1)" />
        </svg>

        {players.map((player) => (
          <div
            className="absolute grid size-9 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border-2 border-white/70 text-xs font-black text-[var(--ui-display-ink)] shadow-[0_8px_28px_rgba(0,0,0,0.42)]"
            key={player.id}
            style={
              {
                left: `${player.x}%`,
                top: `${player.y}%`,
                backgroundColor: player.color,
              } as CSSProperties
            }
          >
            {player.label}
          </div>
        ))}

        {labels.map((label) => (
          <span
            className={`absolute -translate-x-1/2 -translate-y-1/2 rounded-full border px-3 py-1 text-[0.68rem] font-black shadow-[0_12px_32px_rgba(0,0,0,0.35)] backdrop-blur ${toneClass[label.tone]}`}
            key={label.id}
            style={{ left: `${label.x}%`, top: `${label.y}%` }}
          >
            {label.label}
          </span>
        ))}

        <div className="absolute left-4 top-4 rounded-2xl border border-white/10 bg-black/45 px-3 py-2 backdrop-blur">
          <p className="text-xs font-semibold text-slate-400">{match.teams}</p>
          <strong className="text-sm text-white">{match.venue}</strong>
        </div>

        <div className="absolute bottom-4 left-4 rounded-2xl border border-white/10 bg-black/50 px-3 py-2 backdrop-blur">
          <p className="text-xs font-semibold text-slate-400">{match.currentTime}</p>
          <strong className="text-sm text-white">{match.currentRally}</strong>
        </div>

        <button
          className="absolute left-1/2 top-1/2 grid size-16 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border border-[var(--ui-brand)]/35 bg-[var(--ui-brand-solid)]/20 text-[var(--ui-brand)] shadow-[0_0_48px_rgba(34,197,94,0.22)] transition hover:scale-105 hover:bg-[var(--ui-brand-solid)] hover:text-[var(--ui-display-ink)]"
          type="button"
          aria-label="播放演示视频"
        >
          <Play size={28} fill="currentColor" aria-hidden="true" />
        </button>
      </div>

      {!compact ? (
        <div className="border-t border-[var(--ui-border)] bg-[var(--ui-surface)]/70 px-4 py-4 sm:px-5">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="flex items-center gap-3 text-slate-600">
              <CirclePause size={18} aria-hidden="true" />
              <Volume2 size={18} aria-hidden="true" />
              <span className="text-xs font-bold">{match.currentTime} / {match.duration}</span>
            </div>
            <div className="relative h-2 flex-1 rounded-full bg-[var(--ui-surface-track-green)]">
              <span className="absolute inset-y-0 left-0 rounded-full bg-[var(--ui-brand-solid)]" style={{ width: "69%" }} />
              {timeline.map((marker) => (
                <span
                  className={`group absolute top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[var(--ui-display-ink)] ${markerClass[marker.tone]}`}
                  key={marker.id}
                  style={{ left: `${marker.position}%` }}
                  tabIndex={0}
                >
                  <span className="pointer-events-none absolute bottom-6 left-1/2 z-10 w-48 -translate-x-1/2 rounded-xl border border-white/10 bg-[var(--ui-display-panel-alt)] px-3 py-2 text-xs font-semibold text-white opacity-0 shadow-2xl transition group-hover:opacity-100 group-focus:opacity-100">
                    {marker.time} · {marker.label}
                  </span>
                </span>
              ))}
            </div>
            <Maximize2 size={18} className="text-slate-600" aria-hidden="true" />
          </div>
        </div>
      ) : null}
    </article>
  );
}

/** 轻量错误边界：防止 CourtMinimap 内部异常导致整个视频卡片白屏 */
class CourtMinimapErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { hasError: boolean }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) return null;
    return this.props.children;
  }
}

function VideoCardHeader({ match, headerInfo }: { match: MatchSummary; headerInfo?: React.ReactNode }) {
  const hasScore = Boolean(match.score) && match.score !== "MVP";
  return (
    <div className="flex items-center justify-between border-b border-[var(--ui-border)] px-4 py-3 sm:px-5">
      <div>
        <p className="text-xs font-bold uppercase tracking-[0.18em] text-[var(--ui-brand-deep)]">实时智能标注</p>
        <h2 className="mt-1 text-lg font-black text-[var(--ui-ink)] sm:text-xl">视频回放 · {match.currentRally}</h2>
      </div>
      {headerInfo}
      {hasScore ? (
        <div className="rounded-full border border-[var(--ui-border)] bg-[var(--ui-ink-solid)] px-3 py-1 text-sm font-black text-white">
          {match.score}
        </div>
      ) : null}
    </div>
  );
}

function RealVideoOverlay({
  match,
  ballTrajectory,
  ballTrajectoryDetail,
  ballTrajectoryLoadState = "idle",
  ballTrajectoryStatus,
  reconstructedBallTrajectory,
  trajectoryViewId,
  bounceEvents,
  bounceEventsDetail,
  bounceEventsLoadState = "idle",
  bounceEventsStatus,
  poseOverlay,
  poseOverlayDetail,
  poseOverlayLoadState = "idle",
  poseOverlayStatus,
  shots,
  serveEvents,
  serveEventsDetail,
  serveEventsLoadState = "idle",
  serveEventsStatus,
  trackingOverlay,
  trackingOverlayDetail,
  trackingOverlayLoadState = "idle",
  trackingOverlayStatus,
  fusedPlayerOverlay,
  fusedPlayerOverlayDetail,
  fusedPlayerOverlayLoadState = "idle",
  fusedPlayerOverlayStatus,
  displayViewId,
  displayViewOptions,
  onDisplayViewChange,
  displayViewNotice,
  displayTimeMapping,
  displayCourtOrientation,
  displayViewGeometry,
  videoSrc,
  fallbackVideoSrc,
  pipelineTracks,
  seekToMs,
  autoRallySegments,
  autoSkipUnavailableReason,
  rallyNavigationRequest,
  onPlaybackToggle,
  onActiveRallyChange,
}: {
  match: MatchSummary;
  ballTrajectory?: BallTrajectoryArtifact | null;
  ballTrajectoryDetail?: string;
  ballTrajectoryLoadState?: OverlayLoadState;
  ballTrajectoryStatus?: string;
  reconstructedBallTrajectory?: ReconstructedBallTrajectoryArtifact | null;
  trajectoryViewId?: string;
  bounceEvents?: BounceEventsArtifact | null;
  bounceEventsDetail?: string;
  bounceEventsLoadState?: OverlayLoadState;
  bounceEventsStatus?: string;
  poseOverlay?: PoseOverlayArtifact | null;
  poseOverlayDetail?: string;
  poseOverlayLoadState?: OverlayLoadState;
  poseOverlayStatus?: string;
  shots?: readonly StrokeShot[];
  serveEvents?: ServeEventsArtifact | null;
  serveEventsDetail?: string;
  serveEventsLoadState?: OverlayLoadState;
  serveEventsStatus?: string;
  trackingOverlay?: TrackingOverlayArtifact | null;
  trackingOverlayDetail?: string;
  trackingOverlayLoadState?: OverlayLoadState;
  trackingOverlayStatus?: string;
  fusedPlayerOverlay?: FusedPlayerOverlayArtifact | null;
  fusedPlayerOverlayDetail?: string;
  fusedPlayerOverlayLoadState?: OverlayLoadState;
  fusedPlayerOverlayStatus?: string;
  displayViewId?: string;
  displayViewOptions?: Array<{ id: string; label: string; available: boolean; reason?: string }>;
  onDisplayViewChange?: (viewId: string) => void;
  displayViewNotice?: string;
  displayTimeMapping?: DisplayTimeMapping;
  displayCourtOrientation?: "identity" | "rotate_180" | "mirror_x" | "mirror_y" | null;
  displayViewGeometry?: DisplayViewGeometry | null;
  videoSrc: string;
  fallbackVideoSrc?: string;
  /** 管线轨迹点（含 court_point 球场坐标），用于实时小地图 */
  pipelineTracks?: PipelineTrackPoint[];
  /** 证据 seek 契约：video metadata loaded 后跳转到该毫秒位置（clamp 到 [0, duration]） */
  seekToMs?: number;
  autoRallySegments?: AutoRallySegment[];
  autoSkipUnavailableReason?: string | null;
  rallyNavigationRequest?: RallyNavigationRequest | null;
  onPlaybackToggle?: (canonicalPlayheadMs: number, playing: boolean) => void;
  onActiveRallyChange?: (rally: AutoRallyCue | null) => void;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const seekAppliedRef = useRef(false);
  const lastExplicitSeekMsRef = useRef<number | undefined>(undefined);
  const pendingDisplaySwitchRef = useRef<{
    canonicalSeekMs: number;
    resumePlayback: boolean;
    targetViewId?: string;
    source?: string;
    seekApplied?: boolean;
  } | null>(null);
  const userPausedDuringSwitchRef = useRef(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [activeVideoSrc, setActiveVideoSrc] = useState<string | undefined>(videoSrc);
  // 视频健壮性（Vision 页加载抖动修复）：显式失败态 + 重试，杜绝无限转圈
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const loadTimeoutRef = useRef<number | undefined>(undefined);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isMuted, setIsMuted] = useState(true);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [naturalSize, setNaturalSize] = useState({ width: 1920, height: 1080 });
  const [showStrokes, setShowStrokes] = useState(true);
  const [showBoxes, setShowBoxes] = useState(true);
  const [showSkeleton, setShowSkeleton] = useState(true);
  const [showBallPoint, setShowBallPoint] = useState(true);
  const [showBallPath, setShowBallPath] = useState(true);
  const [showBounces, setShowBounces] = useState(true);
  const [showCourtOverlay, setShowCourtOverlay] = useState(true);
  const [showNetOverlay, setShowNetOverlay] = useState(true);
  const [showCourtHud, setShowCourtHud] = useState(false);
  const geometryIdentity = `${displayViewId ?? ""}:${displayViewGeometry?.videoId ?? ""}:${videoSrc}`;
  const [activeGeometryIdentity, setActiveGeometryIdentity] = useState(geometryIdentity);
  const geometryIdentityRef = useRef(geometryIdentity);
  // latest-ref 模式：commit 后同步（事件处理器读取时序不变价），禁止渲染期写 ref
  useEffect(() => {
    geometryIdentityRef.current = geometryIdentity;
  });
  const mappingOffsetSeconds = Number(displayTimeMapping?.offsetMs ?? 0) / 1000;
  const mappingRate = Number(displayTimeMapping?.rate ?? 1) > 0 ? Number(displayTimeMapping?.rate ?? 1) : 1;
  // Player/球路/小地图都消费 canonical 时间；video.currentTime 仍是目标媒体时间。
  // Media currentTime is quantized by the browser. Round to milliseconds so a
  // mapped 29.999999s does not hide the first 30s frame or select the old shard.
  const canonicalTime = Math.round(sourceTimeToCanonicalTimeMs(currentTime * 1000, displayTimeMapping)) / 1000;
  const activeStrokes = useMemo(() => strokeLabels(shots ?? [], canonicalTime), [shots, canonicalTime]);
  const canonicalToSourceSeconds = React.useCallback(
    (value: number) => canonicalTimeToSourceTimeMs(value * 1000, { offsetMs: mappingOffsetSeconds * 1000, rate: mappingRate }) / 1000,
    [mappingOffsetSeconds, mappingRate],
  );
  const canonicalDurationMs = duration > 0
    ? sourceTimeToCanonicalTimeMs(duration * 1000, displayTimeMapping)
    : 0;
  const requestSeekSourceMs = React.useCallback((sourceMs: number) => {
    const video = videoRef.current;
    if (!video) return;
    const sourceSeconds = Math.max(0, Math.min(sourceMs / 1000, Number.isFinite(video.duration) && video.duration > 0 ? video.duration : Number.POSITIVE_INFINITY));
    video.currentTime = sourceSeconds;
    setCurrentTime(sourceSeconds);
  }, []);
  const requestPlay = React.useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    void video.play().catch(() => setIsPlaying(false));
  }, []);
  const requestPause = React.useCallback(() => videoRef.current?.pause(), []);
  const autoRallyPlayback = useAutoRallyPlayback({
    segments: autoRallySegments ?? EMPTY_AUTO_RALLY_SEGMENTS,
    durationMs: canonicalDurationMs,
    playheadMs: canonicalTime * 1000,
    isPlaying,
    unavailableReason: autoSkipUnavailableReason,
    displayTimeMapping,
    requestSeek: requestSeekSourceMs,
    requestPlay,
    requestPause,
  });
  const { interruptPlayback, markUserNavigation, navigateToRally } = autoRallyPlayback;
  const rallyNavigationRequestRef = useRef<number | null>(null);

  useEffect(() => {
    if (!rallyNavigationRequest || rallyNavigationRequest.requestId === rallyNavigationRequestRef.current) return;
    rallyNavigationRequestRef.current = rallyNavigationRequest.requestId;
    navigateToRally(rallyNavigationRequest.rally.id);
  }, [navigateToRally, rallyNavigationRequest]);

  const activeRallyId = autoRallyPlayback.activeRally?.id ?? null;
  const activeRallyOrdinal = autoRallyPlayback.activeRally?.ordinal ?? null;
  const activeRallyCause = autoRallyPlayback.activeRally?.cause ?? null;
  const lastActiveRallySignalRef = useRef<string | null>(null);
  useEffect(() => {
    const signal = `${activeRallyId ?? ""}:${activeRallyCause ?? ""}`;
    if (lastActiveRallySignalRef.current === signal) return;
    lastActiveRallySignalRef.current = signal;
    if (!onActiveRallyChange) return;
    onActiveRallyChange(activeRallyId && activeRallyOrdinal != null
      ? { id: activeRallyId, ordinal: activeRallyOrdinal, cause: activeRallyCause ?? "user" }
      : null);
  }, [activeRallyCause, activeRallyId, activeRallyOrdinal, onActiveRallyChange]);

  const fusedPlayback = useOverlayPlayback(fusedPlayerOverlay, displayViewId, canonicalTime);
  const posePlayback = useOverlayPlayback(poseOverlay, displayViewId, canonicalTime);
  const selectedFusedOverlay = useMemo(() => {
    const overlay = fusedPlayback.artifact;
    if (!overlay) return null;
    const target = displayViewId ?? overlay.reference_view_id;
    if (target === overlay.reference_view_id) return overlay;
    return overlay.views?.[target] ?? null;
  }, [displayViewId, fusedPlayback.artifact]);
  const targetTrackingOverlay = displayViewId
    && fusedPlayerOverlay
    && displayViewId !== fusedPlayerOverlay.reference_view_id
    ? null
    : trackingOverlay;
  const selectedPoseOverlay = useMemo(
    () => selectVisualOverlay(posePlayback.artifact, displayViewId, fusedPlayerOverlay?.reference_view_id),
    [posePlayback.artifact, displayViewId, fusedPlayerOverlay?.reference_view_id],
  );
  const selectedBallTrajectory = useMemo(
    () => selectVisualOverlay(ballTrajectory, trajectoryViewId ?? displayViewId, fusedPlayerOverlay?.reference_view_id),
    [ballTrajectory, trajectoryViewId, displayViewId, fusedPlayerOverlay?.reference_view_id],
  );
  const source = selectedFusedOverlay?.source ?? targetTrackingOverlay?.source ?? selectedPoseOverlay?.source ?? selectedBallTrajectory?.source ?? naturalSize;
  const geometryForActiveView = displayViewGeometry && geometryIdentity === activeGeometryIdentity
    ? displayViewGeometry
    : null;
  const courtOverlayGeometry = useMemo(
    () => geometryForActiveView?.courtState === "available"
      ? buildCourtOverlayGeometry(
          geometryForActiveView.inverseHomography,
          geometryForActiveView.calibrationImageSize,
          source,
        )
      : null,
    [geometryForActiveView, source],
  );
  const netOverlayPoints = useMemo(() => {
    if (geometryForActiveView?.netState !== "available") return null;
    const rawPoints = buildNetOverlayPoints(
      geometryForActiveView.netAnnotations,
      geometryForActiveView.netImageSize,
      source,
    );
    return clipNetOverlayPointsToCourt(rawPoints, courtOverlayGeometry);
  }, [courtOverlayGeometry, geometryForActiveView, source]);
  const courtOverlayAvailable = Boolean(courtOverlayGeometry);
  const netOverlayAvailable = Boolean(netOverlayPoints);
  // 加载优先级（spec multiview-fused-player-overlay）：joint 模式 fused overlay 优先，
  // 不可用/无数据时 fallback 到 trackingOverlay（单摄行为完全不变）。
  const useFusedOverlay = Boolean(fusedPlayerOverlay?.playback || selectedFusedOverlay?.frames.length);
  const fusedRenderFrame = useMemo(
    () => resolveFusedPlayerOverlayFrame(selectedFusedOverlay?.frames ?? [], canonicalTime),
    [selectedFusedOverlay, canonicalTime]
  );
  const detectionRenderFrame = useMemo(
    () => resolveDetectionFrame(targetTrackingOverlay?.frames ?? [], canonicalTime),
    [canonicalTime, targetTrackingOverlay]
  );
  const poseRenderFrame = useMemo(
    () => resolvePoseFrame(selectedPoseOverlay?.frames ?? [], canonicalTime),
    [canonicalTime, selectedPoseOverlay]
  );

  const boxCount = useFusedOverlay
    ? ((fusedRenderFrame?.frame?.players?.length ?? 0) + (fusedRenderFrame?.frame?.anonymous_observations?.length ?? 0))
    : (detectionRenderFrame?.detections.length ?? 0);
  const skeletonCount = poseRenderFrame?.frame?.subjects.length ?? 0;
  const poseInGap = poseRenderFrame?.inGap ?? false;
  // Basic 2D jobs deliberately publish no 3D reconstruction. Its unavailable
  // placeholder must not suppress the measured points from the selected view.
  const activeReconstructedBallTrajectory = selectedBallTrajectory?.coordinate_system?.court === "unavailable_2d_only"
    ? null : reconstructedBallTrajectory;
  const hybridBallPathSegments = useMemo(
    () => resolveHybridBallPathSegments(activeReconstructedBallTrajectory, canonicalTime, trajectoryViewId),
    [canonicalTime, activeReconstructedBallTrajectory, trajectoryViewId],
  );
  const ballPathSegments = useMemo(
    () => hybridBallPathSegments.length
      ? hybridBallPathSegments
      : activeReconstructedBallTrajectory
        ? []
        : resolveBallPathSegments(selectedBallTrajectory, canonicalTime),
    [selectedBallTrajectory, canonicalTime, hybridBallPathSegments, activeReconstructedBallTrajectory],
  );
  const ballSamples = useMemo(() => ballPathSegments.flat(), [ballPathSegments]);
  const currentBallSamples = useMemo(() => selectedBallTrajectory?.coordinate_system?.court === "unavailable_2d_only"
    ? resolveCurrentMeasuredBallSamples(selectedBallTrajectory, canonicalTime)
    : ballSamples.slice(-1), [selectedBallTrajectory, canonicalTime, ballSamples]);
  const allBounceMarkers = useMemo(() => {
    if (!reconstructedBallTrajectory) return resolveBounceMarkers(bounceEvents);
    const viewId = resolveHybridRenderViewId(reconstructedBallTrajectory, trajectoryViewId);
    return (reconstructedBallTrajectory.events ?? [])
      .filter((event) => event.event_type === "bounce" && finiteImagePoint(event.image_xy)
        && (event.diagnostics?.view_id ?? reconstructedBallTrajectory.reference_view_id) === viewId)
      .map((event) => ({ ...event, image_xy: event.image_xy!, confidence: event.confidence ?? 0,
        detection_method: "formal_bounce" }));
  }, [bounceEvents, reconstructedBallTrajectory, trajectoryViewId]);
  const visibleBounceMarkers = useMemo(
    () => resolveVisibleBounceMarkers(allBounceMarkers, canonicalTime),
    [allBounceMarkers, canonicalTime]
  );
  const ballCount = currentBallSamples.length;
  const boxesAvailable = useFusedOverlay
    ? Boolean(selectedFusedOverlay?.frames.some((frame) => frame.players.length > 0))
    : Boolean(targetTrackingOverlay?.frames.some((frame) => frame.detections.length > 0));
  const skeletonAvailable = Boolean(selectedPoseOverlay?.frames.some((frame) => frame.subjects.length));
  const ballAvailable = hasUsableHybridBallSamples(reconstructedBallTrajectory, trajectoryViewId) || hasUsableBallSamples(selectedBallTrajectory);
  const bounceAvailable = Boolean(allBounceMarkers.length);
  const trackingStatusLabel = useFusedOverlay
    ? resolveLayerStatus(fusedPlayback.error ? "failed" : fusedPlayback.loading ? "loading" : fusedPlayerOverlayLoadState, selectedFusedOverlay?.status ?? fusedPlayerOverlayStatus)
    : resolveLayerStatus(trackingOverlayLoadState, trackingOverlay?.status ?? trackingOverlayStatus);
  const poseStatusLabel = resolveLayerStatus(posePlayback.error ? "failed" : posePlayback.loading ? "loading" : poseOverlayLoadState, selectedPoseOverlay?.status ?? (poseOverlay ? "unavailable" : poseOverlayStatus));
  const ballStatusLabel = resolveLayerStatus(
    ballTrajectoryLoadState,
    activeReconstructedBallTrajectory?.display_trajectory_status ?? selectedBallTrajectory?.status ?? (ballTrajectory ? "unavailable" : ballTrajectoryStatus),
  );
  const bounceStatusLabel = resolveLayerStatus(bounceEventsLoadState, bounceEvents?.status ?? bounceEventsStatus);
  const trackingDetail = useFusedOverlay
    ? !boxesAvailable && selectedFusedOverlay?.frames.length
      ? "该产物只有时间帧记录，没有可用人物框；需要重新计算人物跟踪。"
      : layerDetail(fusedPlayerOverlayLoadState, selectedFusedOverlay?.detail ?? fusedPlayerOverlayDetail, "融合球员 overlay")
    : layerDetail(trackingOverlayLoadState, trackingOverlay?.detail ?? trackingOverlayDetail, "人体框 overlay");
  const poseDetail = poseOverlay && !selectedPoseOverlay ? "当前机位没有骨架观测" : layerDetail(poseOverlayLoadState, selectedPoseOverlay?.detail ?? poseOverlayDetail, "球员骨架");
  const ballDetail = layerDetail(
    ballTrajectoryLoadState,
    activeReconstructedBallTrajectory?.detail ?? selectedBallTrajectory?.detail ?? ballTrajectoryDetail,
    "球轨迹 layer",
  );
  const bounceDetail = layerDetail(bounceEventsLoadState, bounceEvents?.detail ?? bounceEventsDetail, "弹跳候选 marker");
  const serveDetail = layerDetail(serveEventsLoadState, serveEvents?.detail ?? serveEventsDetail, "发球候选 marker");
  const serveStatus = resolveLayerStatus(serveEventsLoadState, serveEvents?.status ?? serveEventsStatus);
  const fullscreenSupported = typeof document !== "undefined" && Boolean(document.fullscreenEnabled);
  const legacyProgress = duration > 0 ? Math.min(100, Math.max(0, (currentTime / duration) * 100)) : 0;
  const progress = autoRallySegments !== undefined && canonicalDurationMs > 0
    ? Math.min(100, Math.max(0, (canonicalTime * 1000 / canonicalDurationMs) * 100))
    : legacyProgress;
  const autoRallyBandsEnabled = autoRallySegments !== undefined
    && canonicalDurationMs > 0
    && autoRallySegments.length > 0;
  const bandScale = (timeMs: number) => `${canonicalDurationMs > 0
    ? (Math.max(0, Math.min(timeMs, canonicalDurationMs)) / canonicalDurationMs) * 100
    : 0}%`;
  const serveMarkers = useMemo(() => resolveServeMarkers(serveEvents, duration), [duration, serveEvents]);

  useEffect(() => {
    const handleFullscreenChange = () => {
      setIsFullscreen(document.fullscreenElement === containerRef.current);
    };

    document.addEventListener("fullscreenchange", handleFullscreenChange);
    return () => document.removeEventListener("fullscreenchange", handleFullscreenChange);
  }, []);

  // 源同步：videoSrc 就绪后应用（避免挂载早期 src=undefined 卡在不加载）。
  // 用微任务/定时器把 setState 移出 effect 同步体，满足 react-hooks 规则且行为不变。
  useEffect(() => {
    if (!videoSrc) return;
    const t = window.setTimeout(() => {
      setActiveVideoSrc((prev) => (prev !== videoSrc ? videoSrc : prev));
    }, 0);
    return () => window.clearTimeout(t);
  }, [videoSrc]);

  // URL 直达或父组件恢复展示视角时，没有 pending switch 也可以直接确认几何身份。
  // 交互切换期间 pending switch 会阻止这里提前切换，避免旧视频短暂绘制新机位几何。
  useEffect(() => {
    if (!pendingDisplaySwitchRef.current && geometryIdentity !== activeGeometryIdentity) {
      setActiveGeometryIdentity(geometryIdentityRef.current);
    }
  }, [activeGeometryIdentity, geometryIdentity]);

  // 加载超时护栏：拒绝无限转圈 —— 12s 内未拿到 metadata 则显式失败并允许重试
  useEffect(() => {
    window.clearTimeout(loadTimeoutRef.current);
    if (activeVideoSrc && duration <= 0 && !loadError) {
      loadTimeoutRef.current = window.setTimeout(() => {
        setLoadError((prev) => prev ?? "视频加载超时，请重试");
      }, 12000);
    }
    return () => window.clearTimeout(loadTimeoutRef.current);
  }, [activeVideoSrc, duration, loadError]);

  const retryVideo = () => {
    setLoadError(null);
    setDuration(0);
    setReloadKey((n) => n + 1);
  };

  useEffect(() => {
    const video = videoRef.current;
    if (!video) {
      return;
    }
    // seekToMs 变化（新的证据跳转）时允许再次应用 seek。
    seekAppliedRef.current = false;

    let animationId = 0;
    let videoFrameCallbackId = 0;
    const withVideoFrameCallback = "requestVideoFrameCallback" in HTMLVideoElement.prototype;

    const syncTime = () => setCurrentTime(video.currentTime);
    const schedule = () => {
      if (video.paused || video.ended) {
        return;
      }

      if (withVideoFrameCallback) {
        videoFrameCallbackId = video.requestVideoFrameCallback(() => {
          syncTime();
          schedule();
        });
      } else {
        animationId = window.requestAnimationFrame(() => {
          syncTime();
          schedule();
        });
      }
    };

    const handlePlay = () => {
      setIsPlaying(true);
      syncTime();
      schedule();
    };
    const handlePause = () => {
      setIsPlaying(false);
      syncTime();
    };
    const handleEnded = () => {
      interruptPlayback();
      handlePause();
    };
    const commitPendingDisplaySwitch = () => {
      const pendingSwitch = pendingDisplaySwitchRef.current;
      if (!pendingSwitch || pendingSwitch.source !== activeVideoSrc || !pendingSwitch.seekApplied) return false;
      setActiveGeometryIdentity(geometryIdentityRef.current);
      pendingDisplaySwitchRef.current = null;
      if (pendingSwitch.resumePlayback && !userPausedDuringSwitchRef.current && video.paused) {
        void video.play().catch(() => {
          // 浏览器策略拒绝自动续播时停在已映射的正确时间，由用户手动继续。
          setIsPlaying(false);
        });
      }
      userPausedDuringSwitchRef.current = false;
      return true;
    };
    const handleLoadedMetadata = () => {
      setLoadError(null);
      setDuration(Number.isFinite(video.duration) ? video.duration : 0);
      if (video.videoWidth && video.videoHeight) {
        setNaturalSize({ width: video.videoWidth, height: video.videoHeight });
      }
      // 证据 seek 契约：metadata loaded 后跳转（clamp 到 [0, duration]；每个 seekToMs 只应用一次）。
      const pendingSwitch = pendingDisplaySwitchRef.current;
      // displayViewId 已更新但 activeVideoSrc 仍是旧媒体源的中间 render 中，
      // 不得把新机位的时间映射误应用到即将卸载的旧 video。
      const switchTargetIsMounted = Boolean(pendingSwitch && activeVideoSrc === videoSrc);
      if (switchTargetIsMounted && pendingSwitch && pendingSwitch.source !== activeVideoSrc) {
        pendingSwitch.source = activeVideoSrc;
      }
      const requestedSeekMs = pendingSwitch
        ? switchTargetIsMounted ? pendingSwitch.canonicalSeekMs : undefined
        : lastExplicitSeekMsRef.current !== seekToMs ? seekToMs : undefined;
      if (requestedSeekMs !== undefined && !seekAppliedRef.current && requestedSeekMs >= 0) {
        seekAppliedRef.current = true;
        if (pendingSwitch) pendingSwitch.seekApplied = true;
        if (!pendingSwitch) {
          lastExplicitSeekMsRef.current = seekToMs;
          markUserNavigation(requestedSeekMs);
        }
        const targetSeconds = canonicalToSourceSeconds(requestedSeekMs / 1000);
        const alreadyAtTarget = Math.abs(video.currentTime - targetSeconds) < 0.05;
        if (Number.isFinite(video.duration) && video.duration > 0) {
          const clampedTarget = Math.min(Math.max(targetSeconds, 0), video.duration);
          if (!alreadyAtTarget) video.currentTime = clampedTarget;
        } else {
          if (!alreadyAtTarget) video.currentTime = targetSeconds;
        }
        // 目标时间已经是当前时间时，浏览器可能不会派发 seeked；metadata 已足够完成切换。
        if (switchTargetIsMounted && alreadyAtTarget) commitPendingDisplaySwitch();
      }
      syncTime();
    };
    const handleDurationChange = () => setDuration(Number.isFinite(video.duration) ? video.duration : 0);
    const handleVolumeChange = () => setIsMuted(video.muted);

    video.addEventListener("play", handlePlay);
    video.addEventListener("pause", handlePause);
    video.addEventListener("ended", handleEnded);
    const handleSeeked = () => {
      syncTime();
      const pendingSwitch = pendingDisplaySwitchRef.current;
      if (!pendingSwitch || pendingSwitch.source !== activeVideoSrc || !pendingSwitch.seekApplied) return;
      commitPendingDisplaySwitch();
    };

    video.addEventListener("seeked", handleSeeked);
    video.addEventListener("seeking", syncTime);
    video.addEventListener("loadedmetadata", handleLoadedMetadata);
    video.addEventListener("durationchange", handleDurationChange);
    video.addEventListener("volumechange", handleVolumeChange);

    handleLoadedMetadata();
    setIsMuted(video.muted);
    if (!video.paused) {
      handlePlay();
    }

    return () => {
      video.removeEventListener("play", handlePlay);
      video.removeEventListener("pause", handlePause);
      video.removeEventListener("ended", handleEnded);
      video.removeEventListener("seeked", handleSeeked);
      video.removeEventListener("seeking", syncTime);
      video.removeEventListener("loadedmetadata", handleLoadedMetadata);
      video.removeEventListener("durationchange", handleDurationChange);
      video.removeEventListener("volumechange", handleVolumeChange);
      if (withVideoFrameCallback && videoFrameCallbackId) {
        video.cancelVideoFrameCallback(videoFrameCallbackId);
      }
      if (animationId) {
        window.cancelAnimationFrame(animationId);
      }
    };
  }, [activeVideoSrc, canonicalToSourceSeconds, interruptPlayback, markUserNavigation, seekToMs, videoSrc]);

  const togglePlayback = () => {
    const video = videoRef.current;
    if (!video) {
      return;
    }
    onPlaybackToggle?.(canonicalTime * 1000, !video.paused);
    if (autoRallySegments !== undefined) {
      autoRallyPlayback.handlePlaybackToggle();
      return;
    }
    if (video.paused) {
      void video.play().catch(() => {
        setIsPlaying(false);
      });
    } else {
      if (pendingDisplaySwitchRef.current) userPausedDuringSwitchRef.current = true;
      video.pause();
    }
  };

  const switchDisplayView = (nextViewId: string) => {
    if (!onDisplayViewChange || nextViewId === displayViewId) return;
    // 切换只改变展示视频；先保存当前 canonical 时间，目标媒体加载后恢复。
    seekAppliedRef.current = false;
    pendingDisplaySwitchRef.current = {
      canonicalSeekMs: canonicalTime * 1000,
      resumePlayback: Boolean(videoRef.current && !videoRef.current.paused),
      targetViewId: nextViewId,
    };
    userPausedDuringSwitchRef.current = false;
    onDisplayViewChange(nextViewId);
  };

  const toggleMuted = () => {
    const video = videoRef.current;
    if (!video) {
      return;
    }
    video.muted = !video.muted;
    setIsMuted(video.muted);
  };

  const toggleFullscreen = async () => {
    const container = containerRef.current;
    if (!container || !fullscreenSupported) {
      return;
    }
    if (document.fullscreenElement === container) {
      await document.exitFullscreen();
    } else {
      await container.requestFullscreen();
    }
  };

  const handleProgressChange = (event: ChangeEvent<HTMLInputElement>) => {
    const video = videoRef.current;
    if (!video || duration <= 0) {
      return;
    }
    const percentage = Number(event.target.value) / 100;
    if (autoRallySegments !== undefined) {
      const nextCanonicalMs = percentage * canonicalDurationMs;
      autoRallyPlayback.markUserNavigation(nextCanonicalMs);
      const nextTime = canonicalToSourceSeconds(nextCanonicalMs / 1000);
      video.currentTime = nextTime;
      setCurrentTime(nextTime);
      return;
    }
    const nextTime = percentage * duration;
    video.currentTime = nextTime;
    setCurrentTime(nextTime);
  };

  const seekToServeMarker = (seekTime: number) => {
    const video = videoRef.current;
    if (!video) {
      return;
    }
    autoRallyPlayback.markUserNavigation(seekTime * 1000);
    const sourceTime = canonicalToSourceSeconds(seekTime);
    video.currentTime = sourceTime;
    setCurrentTime(sourceTime);
  };

  const handleVideoError = () => {
    // 当 overlay 视频（如 mpeg4 编码）无法被浏览器解码时，自动回退到 H.264 源视频
    if (activeVideoSrc !== fallbackVideoSrc && fallbackVideoSrc) {
      console.warn(
        "[VideoAnalysisCard] 主视频源加载失败（可能编码不支持），自动回退到源视频",
        { failedSrc: activeVideoSrc, fallback: fallbackVideoSrc },
      );
      setActiveVideoSrc(fallbackVideoSrc);
    } else {
      setLoadError("视频加载失败（浏览器无法解码或网络中断）");
    }
  };

  return (
    <div className="bg-[var(--ui-display-panel)]">
      <div
        className="relative aspect-video overflow-hidden bg-[var(--ui-display-panel)] data-[fullscreen=true]:aspect-auto data-[fullscreen=true]:h-screen data-[fullscreen=true]:w-screen"
        data-fullscreen={isFullscreen}
        ref={containerRef}
      >
        <video
          className="absolute inset-0 h-full w-full bg-black object-contain"
          key={`${activeVideoSrc ?? "no-src"}-${reloadKey}`}
          muted={isMuted}
          playsInline
          preload="metadata"
          ref={videoRef}
          src={activeVideoSrc}
          onError={handleVideoError}
        />
        {autoRallySegments !== undefined ? <RallyCueOverlay cue={autoRallyPlayback.activeRally} /> : null}
        {activeVideoSrc && duration === 0 && loadError && (
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-3 bg-black/60">
            <span className="text-sm font-semibold text-white/90">{loadError}</span>
            <button
              className="pointer-events-auto green-button min-h-10 px-4 text-sm"
              onClick={retryVideo}
              type="button"
            >
              重新加载
            </button>
          </div>
        )}
        {activeVideoSrc && duration === 0 && !loadError && (
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-3 bg-black/60">
            <div className="h-8 w-8 animate-spin rounded-full border-2 border-white/30 border-t-white" />
            <span className="text-sm text-white/70">正在加载视频（大文件可能需要几秒）…</span>
          </div>
        )}

        <svg
          className="pointer-events-none absolute inset-0 h-full w-full"
          preserveAspectRatio="xMidYMid meet"
          viewBox={`0 0 ${source.width} ${source.height}`}
        >
        <VideoCourtOverlay
          courtGeometry={showCourtOverlay ? courtOverlayGeometry : null}
          netPoints={showNetOverlay ? netOverlayPoints : null}
          sourceWidth={source.width}
        />
        {showBoxes && useFusedOverlay
          ? fusedRenderFrame?.frame?.players?.map((player) => (
            <FusedPlayerBox
              key={player.player_id}
              entity={player}
              source={source}
              inGap={fusedRenderFrame?.inGap ?? false}
            />
          ))
          : null}
        {showBoxes && useFusedOverlay
          ? fusedRenderFrame?.frame?.anonymous_observations?.map((observation) => (
            <FusedAnonymousOverlayBox
              key={`anonymous-${observation.observation_id}`}
              observation={observation}
              source={source}
            />
          ))
          : null}
        {showBoxes && !useFusedOverlay && detectionRenderFrame?.detections.map((detection) => {
          const [x1, y1, x2, y2] = detection.bbox;
          const width = Math.max(0, x2 - x1);
          const height = Math.max(0, y2 - y1);
          const hue = resolvePlayerIdentityHue(detection.player_id);
          return (
            <g key={`${detection.track_id ?? "person"}-${x1}-${y1}`}>
              <rect
                fill={hueWithAlpha(hue, 0.08)}
                height={height}
                rx={Math.max(4, source.width * 0.003)}
                stroke={hue}
                strokeWidth={Math.max(2, source.width * 0.0018)}
                width={width}
                x={x1}
                y={y1}
              />
              <text
                fill={hue}
                fontSize={Math.max(14, source.width * 0.014)}
                fontWeight="800"
                paintOrder="stroke"
                stroke="rgba(0,0,0,0.75)"
                strokeWidth={Math.max(3, source.width * 0.002)}
                x={x1}
                y={Math.max(18, y1 - 8)}
              >
                {formatPlayerId(detection.player_id) || "person"} · {Math.round(detection.confidence * 100)}%
              </text>
            </g>
          );
        })}

        {showStrokes && useFusedOverlay && !fusedRenderFrame?.inGap &&
          fusedRenderFrame?.frame?.players?.map((player) => {
            const label = activeStrokes.get(player.player_id);
            if (!label || !player.bbox || playerGeometry(player) !== "box") return null;
            const font = Math.max(16, source.width * 0.017);
            const others = (fusedRenderFrame.frame?.players ?? []).flatMap((other) =>
              other !== player && other.bbox && playerGeometry(other) === "box" ? [other.bbox] : []);
            const { x, y } = strokeLabelPosition(player.bbox, others, source, font, label);
            const halfWidth = strokeLabelHalfWidth(label, font);
            return (
              <g key={player.player_id} pointerEvents="none">
                <rect x={x - halfWidth} y={y - font * 0.75} width={halfWidth * 2} height={font * 1.5}
                  rx={font * 0.35} fill="#D9FF3F" stroke={resolvePlayerIdentityHue(player.player_id)}
                  strokeWidth={font * 0.14} />
                <text x={x} y={y} fontSize={font} fontWeight="800" fill="#101820"
                  textAnchor="middle" dominantBaseline="central">{label}</text>
              </g>
            );
          })}
        {showSkeleton && poseRenderFrame?.frame?.subjects.map((subject) => (
          <g
            key={`${subject.track_id}-${subject.bbox.join("-")}`}
            opacity={poseInGap ? 0 : 1}
            style={{ transition: "opacity 0.3s ease-in-out" }}
          >
            {selectedPoseOverlay?.skeleton_edges.map((edge) => {
              const from = subject.keypoints.find((keypoint) => keypoint.name === edge.from_keypoint && keypoint.visible);
              const to = subject.keypoints.find((keypoint) => keypoint.name === edge.to_keypoint && keypoint.visible);
              if (!from || !to) {
                return null;
              }
              return (
                <line
                  key={`${subject.track_id}-${edge.from_keypoint}-${edge.to_keypoint}`}
                  stroke="#6BB8FF"
                  strokeLinecap="round"
                  strokeWidth={Math.max(3, source.width * 0.0022)}
                  x1={from.x}
                  x2={to.x}
                  y1={from.y}
                  y2={to.y}
                />
              );
            })}
            {subject.keypoints.filter((keypoint) => keypoint.visible).map((keypoint) => (
              <circle
                cx={keypoint.x}
                cy={keypoint.y}
                fill="#D9FF3F"
                key={`${subject.track_id}-${keypoint.name}`}
                r={Math.max(4, source.width * 0.0032)}
                stroke="#071008"
                strokeWidth={Math.max(1.5, source.width * 0.0012)}
              />
            ))}
          </g>
        ))}

        {showBallPath ? ballPathSegments.map((segment, segmentIndex) => segment.slice(1).map((sample, index) => {
          const previous = segment[index];
          const [x1, y1] = previous.image_xy;
          const [x2, y2] = sample.image_xy;
          const provenance = sample.provenance ?? sample.source;
          const previousProvenance = previous.provenance ?? previous.source;
          const isPredicted = [provenance, previousProvenance].some((value) => value === "predicted" || value === "model_predicted");
          const isInterpolated = !isPredicted && (
            previous.interpolated || sample.interpolated || provenance === "interpolated" || previousProvenance === "interpolated"
          );
          const confidence = Math.min(previous.confidence ?? 1, sample.confidence ?? 1);
          return (
            <line
              data-testid="video-ball-segment"
              key={`${segmentIndex}-${sample.frame_index}-${sample.timestamp_sec}`}
              opacity={isPredicted ? 0.34 : isInterpolated ? 0.58 : Math.max(0.5, confidence)}
              stroke="#D9FF3F"
              strokeDasharray={isPredicted ? "7 7" : isInterpolated ? "12 5" : undefined}
              strokeLinecap="round"
              strokeWidth={Math.max(2, source.width * 0.0018)}
              x1={x1}
              x2={x2}
              y1={y1}
              y2={y2}
            />
          );
        })) : null}

        {showBallPoint ? currentBallSamples.map((sample) => {
          const [x, y] = sample.image_xy;
          return (
            <g data-testid="video-ball-current" key={`${sample.frame_index}-${sample.timestamp_sec}`}>
              <circle cx={x} cy={y} fill="rgba(217,255,63,0.26)" r={Math.max(9, source.width * 0.006)} />
              <circle
                cx={x}
                cy={y}
                fill="#F8FAFC"
                r={Math.max(5, source.width * 0.004)}
                stroke="#D9FF3F"
                strokeWidth={Math.max(2, source.width * 0.0016)}
              />
            </g>
          );
        }) : null}

        {showBallPath ? ballPathSegments.flatMap((segment, segmentIndex) => {
          const last = segment.at(-1);
          if (!last?.endpointType) return [];
          const [x, y] = last.image_xy;
          if (last.endpointType === "bounce") {
            return [<g data-testid="video-ball-endpoint-bounce" key={`endpoint-${segmentIndex}`}>
              <circle cx={x} cy={y} fill="rgba(249,115,22,0.18)" r={Math.max(7, source.width * 0.005)} stroke="#F97316" strokeWidth={Math.max(2, source.width * 0.0014)} />
            </g>];
          }
          if (last.endpointType === "hit" || last.endpointType === "serve_reset") {
            const radius = Math.max(7, source.width * 0.005);
            return [<polygon data-testid="video-ball-endpoint-hit" key={`endpoint-${segmentIndex}`} fill="#8B5CF6" opacity="0.92" points={`${x},${y-radius} ${x+radius},${y} ${x},${y+radius} ${x-radius},${y}`} />];
          }
          return [<circle data-testid="video-ball-endpoint-unknown" key={`endpoint-${segmentIndex}`} cx={x} cy={y} fill="#D9FF3F" opacity="0.24" r={Math.max(5, source.width * 0.004)} />];
        }) : null}

        {showBounces && visibleBounceMarkers.map((event) => {
          const [x, y] = event.image_xy;
          return (
            <g data-testid="video-bounce" key={event.event_id}>
              <circle
                cx={x}
                cy={y}
                fill="rgba(255,149,0,0.24)"
                r={Math.max(6, source.width * 0.0048)}
                stroke="#FF9500"
                strokeWidth={Math.max(2, source.width * 0.0012)}
              />
            </g>
          );
        })}

        </svg>

        <div className="absolute left-4 top-4 rounded-2xl border border-white/10 bg-black/50 px-3 py-2 backdrop-blur">
        <p className="text-xs font-semibold text-slate-400">{match.teams}</p>
        <strong className="text-sm text-white">{match.venue}</strong>
        </div>

        {displayViewOptions && displayViewOptions.length > 1 ? (
          <div className="absolute left-4 top-[4.8rem] z-20 flex items-center gap-1 rounded-xl border border-white/10 bg-black/55 p-1 backdrop-blur">
            <span className="px-2 text-[0.65rem] font-bold text-white/60">主视角</span>
            {displayViewOptions.map((option) => (
              <button
                aria-pressed={option.id === displayViewId}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-black transition ${
                  option.id === displayViewId ? "bg-[var(--ui-brand-solid)] text-[var(--ui-display-ink)]" : "text-white/80 hover:bg-white/10"
                } ${!option.available ? "cursor-not-allowed opacity-45" : ""}`}
                disabled={!option.available}
                key={option.id}
                onClick={() => switchDisplayView(option.id)}
                title={option.available ? `切换到${option.label}` : option.reason}
                type="button"
              >
                {option.label}
              </button>
            ))}
          </div>
        ) : null}
        {displayViewNotice || fusedPlayback.error || posePlayback.error ? (
          <p className="absolute left-4 top-[7.8rem] z-20 max-w-[18rem] rounded-lg bg-black/55 px-2 py-1 text-[0.65rem] font-semibold text-[var(--ui-display-amber)]">
            {fusedPlayback.error || posePlayback.error || displayViewNotice}
          </p>
        ) : null}

        <div aria-label="视频分析图层" className="absolute right-2 top-2 z-20 flex max-w-[calc(100%-1rem)] flex-wrap justify-end gap-1.5 sm:right-4 sm:top-4">
          <OverlayToggle
            active={showBoxes}
            available={boxesAvailable}
            icon={<Box size={15} aria-hidden="true" />}
            label="人体框"
            onClick={() => setShowBoxes((value) => !value)}
            tone="green"
            unavailableReason={trackingDetail}
          />
          <OverlayToggle
            active={showSkeleton}
            available={skeletonAvailable}
            icon={<Bone size={15} aria-hidden="true" />}
            label="骨架"
            onClick={() => setShowSkeleton((value) => !value)}
            tone="blue"
            unavailableReason={poseDetail}
          />
          <OverlayToggle
            active={showStrokes}
            available={useFusedOverlay && Boolean(shots?.length)}
            icon={<Tag size={15} aria-hidden="true" />}
            label="动作标签"
            onClick={() => setShowStrokes((value) => !value)}
            tone="lime"
            unavailableReason="暂无动作标签"
          />
          <OverlayToggle
            active={showBallPoint}
            available={ballAvailable}
            icon={<CircleDot size={15} aria-hidden="true" />}
            label="球点"
            onClick={() => setShowBallPoint((value) => !value)}
            tone="lime"
            unavailableReason={ballDetail}
          />
          <OverlayToggle
            active={showBallPath}
            available={ballAvailable}
            icon={<Route size={15} aria-hidden="true" />}
            label="球路"
            onClick={() => setShowBallPath((value) => !value)}
            tone="lime"
            unavailableReason={ballDetail}
          />
          <OverlayToggle
            active={showBounces}
            available={bounceAvailable}
            icon={<Diamond size={15} aria-hidden="true" />}
            label="弹跳候选"
            onClick={() => setShowBounces((value) => !value)}
            tone="orange"
            unavailableReason={bounceDetail}
          />
          <OverlayToggle
            active={showCourtOverlay}
            available={courtOverlayAvailable}
            icon={<Ruler size={15} aria-hidden="true" />}
            label="球场投影"
            onClick={() => setShowCourtOverlay((value) => !value)}
            tone="green"
            unavailableReason={geometryForActiveView?.courtDetail ?? displayViewGeometry?.courtDetail ?? "正在读取场地标定"}
          />
          <OverlayToggle
            active={showNetOverlay}
            available={netOverlayAvailable}
            icon={<Route size={15} aria-hidden="true" />}
            label="球网投影"
            onClick={() => setShowNetOverlay((value) => !value)}
            tone="orange"
            unavailableReason={geometryForActiveView?.netDetail ?? displayViewGeometry?.netDetail ?? "正在读取球网标定"}
          />
        </div>

        {(pipelineTracks?.length || useFusedOverlay || ballAvailable || bounceAvailable) ? (
          <div className="absolute right-2 top-12 z-10 flex origin-top-right flex-col items-end gap-1.5 scale-[0.82] shadow-black/20 sm:right-4 sm:top-14 sm:scale-100">
            <button
              aria-expanded={showCourtHud}
              aria-label={showCourtHud ? "收起球场地图" : "展开球场地图"}
              className={`flex items-center gap-1.5 rounded-md border px-2 py-1.5 text-[0.68rem] font-bold backdrop-blur transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ui-display-lime)] ${
                showCourtHud
                  ? "border-[var(--ui-display-lime)]/60 bg-[var(--ui-display-lime)]/18 text-[var(--ui-display-lime)]"
                  : "border-white/15 bg-black/50 text-white hover:bg-black/70"
              }`}
              onClick={() => setShowCourtHud((value) => !value)}
              type="button"
            >
              <Map size={14} aria-hidden="true" />
              球场地图
            </button>
            {showCourtHud ? (
              <div className="max-h-[min(24rem,calc(100vh-15rem))] overflow-y-auto rounded-lg">
                <CourtMinimapErrorBoundary>
                  <CourtMinimap
                    ballTrajectory={ballTrajectory}
                    reconstructedBallTrajectory={reconstructedBallTrajectory}
                    bounceEvents={bounceEvents}
                    showBallPath={showBallPath}
                    showBallPoint={showBallPoint}
                    showBounces={showBounces}
                    tracks={pipelineTracks ?? []}
                    currentTimeSec={canonicalTime}
                    courtOrientation={displayCourtOrientation}
                    trailSeconds={3}
                    overlayFrames={selectedFusedOverlay?.frames ?? []}
                  />
                </CourtMinimapErrorBoundary>
              </div>
            ) : null}
          </div>
        ) : null}

        <div className="absolute bottom-24 left-4 rounded-2xl border border-white/10 bg-black/50 px-3 py-2 text-white backdrop-blur">
        <p className="text-xs font-semibold text-slate-400">
          {formatSeconds(canonicalTime)} · {boxCount} 个框 · {skeletonCount} 组骨架
          {ballTrajectoryLoadState !== "idle" ? ` · ${ballCount ? "球可见" : "球层无当前点"}` : ""}
        </p>
        <strong className="text-sm">{match.currentRally}</strong>
        {boxCount === 0 || skeletonCount === 0 ? (
          <p className="mt-1 max-w-sm text-[0.68rem] font-semibold text-slate-300">
            {boxCount === 0
              ? statusCopy(trackingStatusLabel, trackingDetail)
              : statusCopy(poseStatusLabel, poseDetail)}
          </p>
        ) : null}
        {ballTrajectoryLoadState !== "idle" && !ballCount ? (
          <p className="mt-1 max-w-sm text-[0.68rem] font-semibold text-slate-300">
            球轨迹：{statusCopy(ballStatusLabel, ballDetail)}
          </p>
        ) : null}
        {displayViewGeometry && (!courtOverlayAvailable || !netOverlayAvailable) ? (
          <p className="mt-1 max-w-sm text-[0.68rem] font-semibold text-slate-300">
            投影状态：{courtOverlayAvailable ? "球场可用" : displayViewGeometry.courtDetail} · {netOverlayAvailable ? "球网可用" : displayViewGeometry.netDetail}
          </p>
        ) : null}
        {ballCount ? <p className="mt-1 max-w-sm text-[0.68rem] font-semibold text-slate-300">图像空间球路 · 小地图为球场平面投影 · 视觉估算</p> : null}
        </div>

        <div className="absolute inset-x-4 bottom-4 flex flex-col gap-3 sm:left-auto sm:right-4 sm:w-[min(30rem,calc(100%-2rem))]">
          <div className="rounded-2xl border border-white/10 bg-black/50 p-3 text-white backdrop-blur">
          <div className="flex items-center gap-3">
            <button
              aria-label={isPlaying ? "暂停视频" : "播放视频"}
              className="grid size-9 place-items-center rounded-full border border-white/15 bg-white/10 text-white transition hover:bg-white/20"
              onClick={togglePlayback}
              type="button"
            >
              {isPlaying ? <Pause size={17} fill="currentColor" aria-hidden="true" /> : <Play size={17} fill="currentColor" aria-hidden="true" />}
            </button>
            <button
              aria-label={isMuted ? "打开声音" : "静音视频"}
              className="grid size-9 place-items-center rounded-full border border-white/15 bg-white/10 text-white transition hover:bg-white/20"
              onClick={toggleMuted}
              type="button"
            >
              {isMuted ? <VolumeX size={17} aria-hidden="true" /> : <Volume2 size={17} aria-hidden="true" />}
            </button>
            <span className="w-24 text-xs font-bold text-slate-200">
              {formatSeconds(canonicalTime)} / {formatSeconds(canonicalDurationMs / 1000)}
            </span>
            <div className="relative flex-1">
              {autoRallyBandsEnabled ? (
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-0 overflow-hidden rounded-full"
                  data-auto-rally-bands="true"
                >
                  <span className="absolute inset-0 bg-slate-600" />
                  {autoRallySegments?.map((band) => {
                    if (!Number.isFinite(band.startMs) || (band.endMs != null && !Number.isFinite(band.endMs))) return null;
                    const start = Math.max(0, Math.min(band.startMs, canonicalDurationMs));
                    const end = Math.max(0, Math.min(band.endMs ?? canonicalDurationMs, canonicalDurationMs));
                    if (end <= start) return null;
                    const active = autoRallyPlayback.activeRally?.id === band.id;
                    return (
                      <span
                        className="absolute inset-y-0"
                        data-active={active ? "true" : "false"}
                        data-auto-rally-band={band.id}
                        key={band.id}
                        style={{
                          left: bandScale(start),
                          width: bandScale(end - start),
                          backgroundColor: active ? "#D9FF3F" : "#22C55E",
                        }}
                      />
                    );
                  })}
                  <span
                    className="absolute inset-y-0 left-0 bg-white/25"
                    data-auto-rally-played="true"
                    style={{ width: `${progress}%` }}
                  />
                </div>
              ) : null}
              <input
                aria-label="视频播放进度"
                className={`relative z-10 h-2 w-full ${autoRallyBandsEnabled ? "rally-band-progress" : "accent-[var(--ui-brand)]"}`}
                max="100"
                min="0"
                onChange={handleProgressChange}
                step="0.1"
                type="range"
                value={progress}
              />
            </div>
            <button
              aria-label={isFullscreen ? "退出全屏" : "全屏播放"}
              className="grid size-9 place-items-center rounded-full border border-white/15 bg-white/10 text-white transition hover:bg-white/20 disabled:cursor-not-allowed disabled:opacity-45"
              disabled={!fullscreenSupported}
              onClick={toggleFullscreen}
              type="button"
            >
              {isFullscreen ? <Minimize2 size={17} aria-hidden="true" /> : <Maximize2 size={17} aria-hidden="true" />}
            </button>
          </div>
          <div className="mt-2 h-1 rounded-full bg-white/15">
            <span className="block h-full rounded-full bg-[var(--ui-brand-solid)]" style={{ width: `${progress}%` }} />
          </div>
          {autoRallySegments !== undefined ? (
            <div className="mt-2 flex items-center justify-between gap-2">
              <button
                aria-label="自动跳过非比赛时间"
                aria-pressed={autoRallyPlayback.autoSkipEnabled}
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[0.68rem] font-bold transition disabled:cursor-not-allowed disabled:opacity-45 ${autoRallyPlayback.autoSkipEnabled ? "border-lime-300/40 bg-lime-300/15 text-lime-100" : "border-white/15 bg-white/10 text-slate-200"}`}
                disabled={Boolean(autoRallyPlayback.autoSkipUnavailableReason)}
                onClick={() => autoRallyPlayback.setAutoSkipEnabled((enabled) => !enabled)}
                title={autoRallyPlayback.autoSkipUnavailableReason ?? (autoRallyPlayback.autoSkipEnabled ? "自动跳过非比赛时间：已开启" : "自动跳过非比赛时间：已关闭")}
                type="button"
              >
                <FastForward size={13} aria-hidden="true" />
                自动跳过非比赛时间
              </button>
              {autoRallyPlayback.autoSkipUnavailableReason ? (
                <span className="min-w-0 truncate text-[0.65rem] text-slate-300" role="status">
                  {autoRallyPlayback.autoSkipUnavailableReason}
                </span>
              ) : null}
            </div>
          ) : null}
            {serveRallyStripEnabled && serveEventsLoadState !== "idle" ? (
              <p className="mt-2 text-[0.68rem] font-semibold text-slate-300">
                发球候选：{serveMarkers.length ? `${serveMarkers.length} 个候选` : statusCopy(serveStatus, serveDetail)}
              </p>
            ) : null}
            {bounceEventsLoadState !== "idle" ? (
              <p className="mt-1 text-[0.68rem] font-semibold text-slate-300">
                弹跳候选：{allBounceMarkers.length ? `${allBounceMarkers.length} 个候选 · 当前显示 ${visibleBounceMarkers.length} 个 · 仅供复盘` : statusCopy(bounceStatusLabel, bounceDetail)}
              </p>
            ) : null}
          </div>
        </div>
      </div>
      {serveRallyStripEnabled ? (
        <ServeRallyStrip
          currentTime={canonicalTime}
          loadState={serveEventsLoadState}
          markers={serveMarkers}
          onSeek={seekToServeMarker}
          status={serveStatus}
          statusDetail={serveDetail}
        />
      ) : null}
    </div>
  );
}

export function ServeRallyStrip({
  currentTime,
  loadState,
  markers,
  onSeek,
  status,
  statusDetail,
}: {
  currentTime: number;
  loadState: OverlayLoadState;
  markers: ServeMarker[];
  onSeek: (seekTime: number) => void;
  status: string;
  statusDetail: string;
}) {
  if (loadState === "idle") {
    return null;
  }

  const showMarkers = markers.length > 0;
  return (
    <div className="border-t border-white/10 bg-[var(--ui-display-panel-deep)] px-4 py-3 text-white">
      <div className="mx-auto flex w-full max-w-full flex-col gap-2">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-black uppercase tracking-wide text-[var(--ui-display-lime)]">发球候选导航</p>
            <p className="text-[0.68rem] font-semibold text-slate-300">
              {showMarkers ? `${markers.length} 个回合起点候选` : statusCopy(status, statusDetail)}
            </p>
          </div>
          {status === "partial" ? (
            <span className="rounded-full border border-[var(--ui-stage)]/35 bg-[var(--ui-stage)]/15 px-2 py-1 text-[0.65rem] font-black text-[var(--ui-display-amber)]">
              降级信号
            </span>
          ) : null}
        </div>
        {showMarkers ? (
          <div className="flex w-full gap-2 overflow-x-auto overscroll-x-contain pb-1 [scrollbar-width:thin]">
            {markers.map((marker, index) => {
              const active = isServeMarkerActive(marker, currentTime);
              return (
                <button
                  aria-label={`跳转到第 ${index + 1} 个发球候选 ${formatSeconds(marker.timestamp_seconds)}`}
                  className={`min-h-20 w-36 shrink-0 rounded-lg border p-3 text-left transition hover:-translate-y-0.5 hover:border-[var(--ui-display-lime)]/70 ${
                    active
                      ? "border-[var(--ui-display-lime)] bg-[var(--ui-display-lime)]/18 shadow-[0_0_22px_rgba(217,255,63,0.25)]"
                      : "border-white/10 bg-white/[0.06]"
                  }`}
                  key={marker.id}
                  onClick={() => onSeek(marker.seekTime)}
                  title={`${serveMarkerSignalSummary(marker)} · ${marker.reason}`}
                  type="button"
                >
                  <span className="block text-[0.65rem] font-black uppercase text-slate-400">#{String(index + 1).padStart(2, "0")}</span>
                  <span className="mt-1 block text-lg font-black text-white">{formatSeconds(marker.timestamp_seconds)}</span>
                  <span className="mt-1 block truncate text-[0.68rem] font-semibold text-slate-300">
                    {Math.round(marker.confidence * 100)}% · {serveMarkerModeLabel(marker.detection_mode)}
                  </span>
                  <span className="mt-1 block truncate text-[0.65rem] font-semibold text-slate-400">
                    {serveMarkerSignalSummary(marker)}
                  </span>
                </button>
              );
            })}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function OverlayToggle({
  active,
  available,
  icon,
  label,
  onClick,
  tone,
  unavailableReason,
}: {
  active: boolean;
  available: boolean;
  icon: React.ReactNode;
  label: string;
  onClick: () => void;
  tone: "blue" | "green" | "lime" | "orange";
  unavailableReason: string;
}) {
  const activeClasses = {
    blue: "border-[var(--ui-info)]/60 bg-[var(--ui-info-solid)]/25 text-[var(--ui-display-blue)]",
    green: "border-[var(--ui-brand)]/60 bg-[var(--ui-brand-solid)]/22 text-[var(--ui-display-lime)]",
    lime: "border-[var(--ui-display-lime)]/60 bg-[var(--ui-display-lime)]/18 text-[var(--ui-display-lime)]",
    orange: "border-[var(--ui-stage)]/60 bg-[var(--ui-stage)]/20 text-[var(--ui-display-amber)]",
  }[tone];

  return (
    <button
      aria-label={available ? `${active ? "隐藏" : "显示"}${label}` : `${label}不可用`}
      aria-pressed={active}
      className={`grid size-8 place-items-center rounded-md border backdrop-blur transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ui-display-lime)] disabled:cursor-not-allowed disabled:opacity-45 ${active ? activeClasses : "border-white/15 bg-black/50 text-white"}`}
      disabled={!available}
      onClick={onClick}
      title={available ? `${active ? "隐藏" : "显示"}${label}` : unavailableReason}
      type="button"
    >
      {icon}
    </button>
  );
}

function resolveLayerStatus(loadState: OverlayLoadState, artifactStatus?: string): string {
  if (loadState === "loading") {
    return "loading";
  }
  if (loadState === "failed") {
    return "failed";
  }
  if (loadState === "available") {
    return artifactStatus ?? "available";
  }
  return artifactStatus ?? "unavailable";
}

function layerDetail(loadState: OverlayLoadState, detail: string | undefined, label: string): string {
  if (loadState === "loading") {
    return `${label} 正在按需读取，视频可先播放。`;
  }
  if (loadState === "failed") {
    return `${label} 读取失败，其他视频层仍可使用。`;
  }
  return detail ?? `${label} 暂不可用`;
}

function statusCopy(status: string, detail: string): string {
  if (status === "loading") {
    return detail;
  }
  if (status === "available") {
    return detail;
  }
  if (status === "no_detections" || status === "no_poses" || status === "no_candidates") {
    return detail;
  }
  return detail;
}

type ImageBallSample = BallTrajectoryArtifact["samples"][number] & {
  image_xy: [number, number];
  provenance?: string;
  endpointType?: string;
  endpointOutcome?: string;
  endpointNotice?: string;
};

function hasImagePoint(sample: BallTrajectoryArtifact["samples"][number]): sample is ImageBallSample {
  return Array.isArray(sample.image_xy)
    && sample.image_xy.length >= 2
    && Number.isFinite(sample.image_xy[0])
    && Number.isFinite(sample.image_xy[1])
    && Number.isFinite(sample.timestamp_sec)
    && (sample.accepted ?? true);
}

function hasUsableBallSamples(ballTrajectory: BallTrajectoryArtifact | null | undefined): boolean {
  return (ballTrajectory?.samples ?? []).some(hasImagePoint);
}

function finiteImagePoint(value: unknown): value is [number, number] {
  return Array.isArray(value)
    && value.length >= 2
    && Number.isFinite(value[0])
    && Number.isFinite(value[1]);
}

function resolveHybridRenderViewId(
  artifact: ReconstructedBallTrajectoryArtifact,
  viewId?: string,
): string | null {
  // segment.primary_view_id 是重建质量视角，不是视频像素坐标空间；旧 artifact
  // 没有任务级视角时必须安全不渲染，不能静默把 cam_2 坐标画到 cam_1 视频。
  return viewId ?? artifact.render_view_id ?? artifact.reference_view_id ?? null;
}

export function hasUsableHybridBallSamples(
  artifact: ReconstructedBallTrajectoryArtifact | null | undefined,
  viewId?: string,
): boolean {
  if (!artifact) return false;
  const renderViewId = resolveHybridRenderViewId(artifact, viewId);
  if (!renderViewId) return false;
  return (artifact?.segments ?? []).some((segment) => {
    if (segment.status === "unavailable" || segment.reconstruction_mode === "unavailable") return false;
    if (segment.display_eligible === false) return false;
    if (segment.end_endpoint?.outcome_classification === "environment_outlier") return false;
    if (segment.video_overlay?.available === false
      && (!segment.video_overlay.render_view_id || segment.video_overlay.render_view_id === renderViewId)) return false;
    return (segment.image_paths_by_view?.[renderViewId] ?? []).some((sample) => finiteImagePoint(sample.image_xy));
  });
}

/**
 * v4 视频叠加适配器：仅消费当前机位的 image-space path，不从 court XY 伪造像素投影。
 */
export function resolveHybridBallPathSegments(
  artifact: ReconstructedBallTrajectoryArtifact | null | undefined,
  currentTime: number,
  viewId?: string,
): ImageBallSample[][] {
  if (!artifact || artifact.display_trajectory_status === "unavailable") return [];
  const renderViewId = resolveHybridRenderViewId(artifact, viewId);
  if (!renderViewId) return [];
  const candidates: Array<{
    path: ImageBallSample[];
    start: number;
    end: number;
    retained: boolean;
    segmentIndex: number;
  }> = [];
  for (const [segmentIndex, segment] of (artifact.segments ?? []).entries()) {
    if (segment.status === "unavailable" || segment.reconstruction_mode === "unavailable") continue;
    if (segment.display_eligible === false) continue;
    if (segment.end_endpoint?.outcome_classification === "environment_outlier") continue;
    if (segment.video_overlay?.available === false
      && (!segment.video_overlay.render_view_id || segment.video_overlay.render_view_id === renderViewId)) continue;
    const path = (segment.image_paths_by_view?.[renderViewId] ?? [])
      .filter((sample) => finiteImagePoint(sample.image_xy) && Number.isFinite(sample.timestamp_sec))
      .sort((left, right) => left.timestamp_sec - right.timestamp_sec);
    if (!path.length) continue;
    const start = path[0].timestamp_sec;
    const end = path[path.length - 1].timestamp_sec;
    const active = currentTime >= start && currentTime < end;
    const retained = currentTime >= end && currentTime <= end + HYBRID_SEGMENT_RETENTION_SECONDS;
    if (!active && !retained) continue;
    const cutoff = retained ? start : currentTime - BALL_TRAIL_SECONDS;
    const visible = path
      .filter((sample) => sample.timestamp_sec >= cutoff && sample.timestamp_sec <= currentTime)
      .map((sample) => ({
        frame_index: sample.frame_index,
        timestamp_sec: sample.timestamp_sec,
        image_xy: sample.image_xy as [number, number],
        confidence: sample.confidence ?? null,
        accepted: true,
        interpolated: sample.provenance === "interpolated" || sample.source === "interpolated",
        source: sample.source,
        provenance: sample.provenance,
      } as ImageBallSample));
    if (!visible.length) continue;
    if (currentTime >= end - 1e-3) {
      const last = visible[visible.length - 1];
      last.endpointType = segment.end_endpoint?.event_type ?? "unknown";
      last.endpointOutcome = segment.end_endpoint?.outcome_classification;
      last.endpointNotice = segment.end_endpoint?.non_adjudication_notice ?? undefined;
    }
    candidates.push({
      path: sampleBallPathEvenly(visible, MAX_BALL_PATH_POINTS),
      start,
      end,
      retained,
      segmentIndex,
    });
  }
  if (!candidates.length) return [];
  // 半开区间 + 单活动 segment：后继段一旦开始，前段 retention 立即失效；
  // 若 artifact 存在重叠窗口，确定性选择 start 更晚的段，避免双轨迹。
  const active = candidates
    .filter((candidate) => !candidate.retained)
    .sort((left, right) => right.start - left.start || right.segmentIndex - left.segmentIndex);
  if (active.length) return [active[0].path];
  const retained = candidates
    .sort((left, right) => right.end - left.end || right.segmentIndex - left.segmentIndex);
  return [retained[0].path];
}

function sampleBallPathEvenly(samples: ImageBallSample[], maxPoints: number): ImageBallSample[] {
  if (samples.length <= maxPoints) return samples;
  return Array.from(
    { length: maxPoints },
    (_, index) => samples[Math.round((index * (samples.length - 1)) / (maxPoints - 1))],
  );
}

function resolveBallPathSegments(
  ballTrajectory: BallTrajectoryArtifact | null | undefined,
  currentTime: number,
): ImageBallSample[][] {
  const cutoff = currentTime - BALL_TRAIL_SECONDS;
  const measured2D = ballTrajectory?.coordinate_system?.court === "unavailable_2d_only";
  const samples = (ballTrajectory?.samples ?? [])
    .filter((sample) => sample.timestamp_sec >= cutoff && sample.timestamp_sec <= currentTime)
    .sort((left, right) => left.timestamp_sec - right.timestamp_sec);
  const segments: ImageBallSample[][] = [];
  let active: ImageBallSample[] = [];

  for (const sample of samples) {
    if (!hasImagePoint(sample)) {
      if (measured2D && active.length) {
        segments.push(sampleBallPathEvenly(active, MAX_BALL_PATH_POINTS));
        active = [];
      }
      continue;
    }
    const previous = active.at(-1);
    if (previous && sample.timestamp_sec - previous.timestamp_sec > (measured2D ? .05 : BALL_PATH_GAP_SECONDS)) {
      if (active.length) segments.push(sampleBallPathEvenly(active, MAX_BALL_PATH_POINTS));
      active = [];
    }
    active.push(sample);
  }

  if (active.length) segments.push(sampleBallPathEvenly(active, MAX_BALL_PATH_POINTS));
  return segments;
}

function resolveCurrentMeasuredBallSamples(artifact: BallTrajectoryArtifact, time: number): ImageBallSample[] {
  // The trail is historical. An explicit missing frame must hide its old endpoint.
  let latest: BallTrajectoryArtifact["samples"][number] | undefined;
  for (const sample of artifact.samples) {
    if (sample.timestamp_sec <= time + 1e-6 && (!latest || sample.timestamp_sec > latest.timestamp_sec)) latest = sample;
  }
  return latest && time - latest.timestamp_sec <= .05 && hasImagePoint(latest) ? [latest] : [];
}

function resolveBounceMarkers(bounceEvents: BounceEventsArtifact | null | undefined) {
  return (bounceEvents?.events ?? []).filter((event) => Array.isArray(event.image_xy) && event.image_xy.length >= 2);
}

function resolveVisibleBounceMarkers(
  markers: ReturnType<typeof resolveBounceMarkers>,
  currentTime: number
) {
  return markers
    .filter((event) => typeof event.timestamp_sec === "number" && Math.abs(event.timestamp_sec - currentTime) <= BOUNCE_MARKER_WINDOW_SECONDS)
    .sort((left, right) => Math.abs(left.timestamp_sec - currentTime) - Math.abs(right.timestamp_sec - currentTime))
    .slice(0, MAX_VISIBLE_BOUNCE_MARKERS);
}

function formatSeconds(value: number): string {
  const minutes = Math.floor(value / 60);
  const seconds = Math.floor(value % 60);
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

function serveMarkerModeLabel(mode: string | undefined): string {
  if (mode === "pose") {
    return "姿态峰值";
  }
  if (mode === "roi") {
    return "ROI 降级";
  }
  if (mode === "tracking") {
    return "tracking 降级";
  }
  return "上下文检测";
}

function serveMarkerSignalSummary(marker: ServeEventsArtifact["events"][number]): string {
  const signals = marker.signals;
  if (!signals) {
    return "信号：旧版候选";
  }
  const baseline = Math.round((signals.baseline_position_score ?? 0) * 100);
  const stillness = Math.round((signals.pre_stillness_score ?? 0) * 100);
  const peak = Math.round(Math.max(signals.arm_motion_peak_score ?? 0, signals.roi_motion_peak_score ?? 0) * 100);
  const rally = Math.round((signals.rally_after_score ?? 0) * 100);
  return `底线 ${baseline}% · 静止 ${stillness}% · 峰值 ${peak}% · 回合 ${rally}%`;
}

export function resolveServeMarkers(serveEvents: ServeEventsArtifact | null | undefined, duration: number) {
  if (!serveEvents?.events.length || duration <= 0) {
    return [];
  }
  return serveEvents.events.map((event) => ({
    ...event,
    position: Math.min(100, Math.max(0, (event.timestamp_seconds / duration) * 100)),
    seekTime: Math.min(duration, Math.max(0, event.seek_time_seconds)),
  }));
}

function isServeMarkerActive(marker: ServeMarker, currentTime: number): boolean {
  const start = marker.start_time_seconds ?? Math.max(0, marker.timestamp_seconds - 2);
  const end = marker.end_time_seconds ?? marker.timestamp_seconds + 4;
  return currentTime >= start && currentTime <= end;
}

// ---- 融合球员叠加层（multiview-fused-player-overlay.v1）渲染 -----------------

/** 把 identity hue（hex）转成低透明度填充，用于检测框底色（不改变 identity 主色）。 */
function hueWithAlpha(hex: string, alpha: number): string {
  const m = /^#([0-9A-Fa-f]{6})$/.exec(hex);
  if (!m) {
    return hex;
  }
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function playerGeometry(entity: FusedPlayerOverlayEntity) {
  return resolveDisplayGeometry(resolveEffectiveDisplayState(entity))
    ?? (entity.evidence_type === "predicted_only" ? "point" : entity.bbox ? "box" : "point");
}

function FusedPlayerBox({
  entity,
  source,
  inGap,
}: {
  entity: FusedPlayerOverlayEntity;
  source: { width: number; height: number };
  inGap: boolean;
}) {
  // 三层展示职责（stabilize-multiview-overlay-temporal-continuity）：
  // identity hue（player_id 恒定）· topology（display_state）· provenance（evidence_type）
  const hue = resolvePlayerIdentityHue(entity.player_id);
  const pres = resolveEvidencePresentation(entity.evidence_type);
  const effectiveState = resolveEffectiveDisplayState(entity);
  const geometry = playerGeometry(entity);
  const baseOpacity = inGap ? 0 : pres.opacity;
  const label = entity.label ?? entity.player_id;

  if (geometry === "hidden") {
    return null;
  }

  if (geometry === "point") {
    // 光圈：footpoint + identity badge + halo（不伪造人体框）
    if (!entity.footpoint) {
      return null;
    }
    const haloR = effectiveState === "PREDICTED_POINT"
      ? Math.max(14, source.width * 0.012)
      : Math.max(12, source.width * 0.01);
    return (
      <g data-testid={`fused-player-${entity.player_id}`} key={`fused-${entity.player_id}`} opacity={baseOpacity} style={{ transition: "opacity 0.3s ease-in-out" }}>
        <circle
          cx={entity.footpoint[0]}
          cy={entity.footpoint[1]}
          fill="none"
          r={haloR}
          stroke={hue}
          strokeDasharray={pres.solid ? "5 5" : "3 5"}
          strokeWidth={Math.max(1.5, source.width * 0.0012)}
        />
        <circle
          cx={entity.footpoint[0]}
          cy={entity.footpoint[1]}
          fill={hue}
          r={Math.max(3.5, source.width * 0.003)}
          stroke="rgba(0,0,0,0.6)"
          strokeWidth={1}
        />
        <text
          fill="#F8FAFC"
          fontSize={Math.max(12, source.width * 0.011)}
          fontWeight="700"
          paintOrder="stroke"
          stroke="rgba(0,0,0,0.75)"
          strokeWidth={Math.max(3, source.width * 0.002)}
          textAnchor="middle"
          x={entity.footpoint[0]}
          y={Math.max(16, entity.footpoint[1] - haloR - 6)}
        >
          {label}
          {` · ${pres.label}`}
        </text>
      </g>
    );
  }

  if (!entity.bbox) {
    return null;
  }
  const [x1, y1, x2, y2] = entity.bbox;
  const width = Math.max(0, x2 - x1);
  const height = Math.max(0, y2 - y1);
  // 展示稳定性（stabilize-multiview-overlay-display）：
  // - view_scale_profiled：尺度投影虚线框（来源标签区分真实检测）
  // - bbox_stale：stale memory bbox 按 bbox_age_ms 淡化
  const isScaleProfiled = entity.bbox_source === "view_scale_profiled";
  const staleOpacity = entity.bbox_stale ? 0.55 : 1;
  const boxOpacity = baseOpacity * staleOpacity;
  const sourceLabel = isScaleProfiled
    ? " · 尺度投影"
    : entity.evidence_type === "base_observed" || entity.evidence_type === "continuity_linked"
      ? ""
      : ` · ${pres.label}`;
  return (
    <g data-testid={`fused-player-${entity.player_id}`} key={`fused-${entity.player_id}`} opacity={boxOpacity} style={{ transition: "opacity 0.3s ease-in-out" }}>
      <rect
        fill={hueWithAlpha(hue, 0.1)}
        height={height}
        rx={Math.max(4, source.width * 0.003)}
        stroke={hue}
        strokeDasharray={isScaleProfiled ? "10 6" : pres.solid ? undefined : "8 6"}
        strokeWidth={Math.max(2, source.width * 0.0018)}
        width={width}
        x={x1}
        y={y1}
      />
      <text
        fill={hue}
        fontSize={Math.max(13, source.width * 0.013)}
        fontWeight="800"
        paintOrder="stroke"
        stroke="rgba(0,0,0,0.75)"
        strokeWidth={Math.max(3, source.width * 0.002)}
        x={x1}
        y={Math.max(18, y1 - 8)}
      >
        {label}
        {sourceLabel}
      </text>
    </g>
  );
}

function FusedAnonymousOverlayBox({
  observation,
  source,
}: {
  observation: NonNullable<FusedPlayerOverlayFrame["anonymous_observations"]>[number];
  source: { width: number; height: number };
}) {
  const color = "#CBD5E1";
  const label = "未确认球员";
  if (observation.bbox) {
    const [x1, y1, x2, y2] = observation.bbox;
    return (
      <g data-testid="anonymous-player-observation" key={`anonymous-${observation.observation_id}`}>
        <rect
          fill="rgba(203,213,225,0.08)"
          height={Math.max(0, y2 - y1)}
          rx={Math.max(4, source.width * 0.003)}
          stroke={color}
          strokeDasharray="8 6"
          strokeWidth={Math.max(2, source.width * 0.0018)}
          width={Math.max(0, x2 - x1)}
          x={x1}
          y={y1}
        />
        <text
          fill={color}
          fontSize={Math.max(13, source.width * 0.013)}
          fontWeight="700"
          paintOrder="stroke"
          stroke="rgba(0,0,0,0.75)"
          strokeWidth={Math.max(3, source.width * 0.002)}
          x={x1}
          y={Math.max(18, y1 - 8)}
        >
          {label}
        </text>
      </g>
    );
  }
  if (!observation.footpoint) return null;
  return (
    <g data-testid="anonymous-player-observation" key={`anonymous-${observation.observation_id}`}>
      <circle cx={observation.footpoint[0]} cy={observation.footpoint[1]} r={Math.max(8, source.width * 0.006)} fill="none" stroke={color} strokeDasharray="4 4" strokeWidth={2} />
      <text
        fill={color}
        fontSize={Math.max(12, source.width * 0.011)}
        fontWeight="700"
        paintOrder="stroke"
        stroke="rgba(0,0,0,0.75)"
        strokeWidth={Math.max(3, source.width * 0.002)}
        textAnchor="middle"
        x={observation.footpoint[0]}
        y={observation.footpoint[1] - Math.max(14, source.width * 0.009)}
      >
        {label}
      </text>
    </g>
  );
}
