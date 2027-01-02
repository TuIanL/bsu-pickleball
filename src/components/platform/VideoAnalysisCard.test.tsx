import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { VideoAnalysisCard } from "./VideoAnalysisCard";
import { resolvePlayerIdentityHue } from "../../utils/overlayPresentation";
import type {
  BallTrajectoryArtifact,
  BounceEventsArtifact,
  MatchSummary,
  PipelineTrackPoint,
  PlayerMarker,
  TimelineMarker,
  TrackingOverlayArtifact,
  VideoOverlayLabel,
  FusedPlayerOverlayArtifact,
  PoseOverlayArtifact,
} from "../../types/report";
import type { DisplayViewGeometry } from "../../types/videoCourtOverlay";

const match: MatchSummary = {
  title: "Test Match",
  subtitle: "",
  date: "2026",
  venue: "Court",
  teams: "A vs B",
  score: "0-0",
  currentRally: "",
  currentTime: "0:00",
  duration: "",
};

const emptyPlayers: PlayerMarker[] = [];
const emptyTimeline: TimelineMarker[] = [];
const emptyLabels: VideoOverlayLabel[] = [];

it("renders poses and 2D ball observations from the selected camera only", () => {
  const frame = (x: number) => ({ frame_index: 0, timestamp_seconds: 0, subjects: [{
    track_id: "Player_1", bbox: [x, 10, x + 20, 80], confidence: .9,
    keypoints: [{ name: "nose", x, y: 20, confidence: .9, visible: true }],
  }] });
  const pose: PoseOverlayArtifact = {
    job_id: "j", status: "available", detail: "poses", keypoint_schema: "rtmpose26",
    source: { width: 1000, height: 500 }, skeleton_edges: [], frames: [frame(100)],
    reference_view_id: "cam_1", views: { cam_2: {
      source: { width: 1000, height: 500 }, status: "available", frames: [frame(700)],
    } },
  };
  const ball: BallTrajectoryArtifact = {
    schema_version: "ball_trajectory.v1", job_id: "j", status: "available", detail: "ball",
    coordinate_system: { court: "unavailable_2d_only" },
    samples: [{ frame_index: 0, timestamp_sec: 0, image_xy: [120, 30], accepted: true }],
    reference_view_id: "cam_1", views: { cam_2: {
      status: "available", detail: "secondary", samples: [{ frame_index: 0, timestamp_sec: 0, image_xy: [720, 40], accepted: true }],
    } },
  };
  const { container, rerender } = render(<VideoAnalysisCard
    labels={emptyLabels} match={match} players={emptyPlayers} timeline={emptyTimeline}
    videoSrc="/test.mp4" displayViewId="cam_2" poseOverlay={pose} poseOverlayLoadState="available"
    ballTrajectory={ball} ballTrajectoryLoadState="available"
    reconstructedBallTrajectory={{ schema_version: "unavailable", job_id: "j", status: "unavailable",
      detail: "3D disabled", reconstruction_mode: "unavailable", events: [], segments: [] }}
  />);
  expect(container.querySelector('circle[fill="#D9FF3F"]')?.getAttribute("cx")).toBe("700");
  expect(within(container).getByTestId("video-ball-current").querySelector("circle")?.getAttribute("cx")).toBe("720");
  rerender(<VideoAnalysisCard
    labels={emptyLabels} match={match} players={emptyPlayers} timeline={emptyTimeline}
    videoSrc="/test.mp4" displayViewId="cam_3" poseOverlay={pose} poseOverlayLoadState="available"
    ballTrajectory={ball} ballTrajectoryLoadState="available"
  />);
  expect(container.querySelector('circle[fill="#D9FF3F"]')).toBeNull();
  expect(within(container).queryByTestId("video-ball-current")).toBeNull();
});

it("hides a missing measured ball immediately and keeps gaps out of its historical trail", () => {
  const ball: BallTrajectoryArtifact = {
    schema_version:"ball_trajectory.v1",job_id:"j",status:"available",detail:"2D",
    coordinate_system:{court:"unavailable_2d_only"},samples:[
      {frame_index:0,timestamp_sec:0,image_xy:[10,20],accepted:true},
      {frame_index:2,timestamp_sec:.033333,image_xy:[20,20],accepted:true},
      {frame_index:4,timestamp_sec:.066667,image_xy:null,accepted:false},
      {frame_index:8,timestamp_sec:.133333,image_xy:[50,20],accepted:true},
    ],
  };
  const {container}=render(<VideoAnalysisCard labels={emptyLabels} match={match} players={emptyPlayers}
    timeline={emptyTimeline} videoSrc="/test.mp4" ballTrajectory={ball} ballTrajectoryLoadState="available" />);
  const video=container.querySelector('video')!;
  video.currentTime=.04;fireEvent.seeked(video);
  expect(within(container).getByTestId('video-ball-current')).toBeTruthy();
  video.currentTime=.07;fireEvent.seeked(video);
  expect(within(container).queryByTestId('video-ball-current')).toBeNull();
  video.currentTime=.14;fireEvent.seeked(video);
  expect(within(container).getByTestId('video-ball-current').querySelector('circle')?.getAttribute('cx')).toBe('50');
  // One segment for the first two observations; none bridges the missing frame.
  expect(container.querySelectorAll('line[stroke="#D9FF3F"]')).toHaveLength(1);
  video.currentTime=.20;fireEvent.seeked(video);
  expect(within(container).queryByTestId('video-ball-current')).toBeNull();
});

function makeTrackOverlay(
  detections: Array<{ player_id?: string; track_id?: string; confidence?: number }>
): TrackingOverlayArtifact {
  return {
    job_id: "test",
    status: "available",
    detail: "",
    source: { width: 1920, height: 1080 },
    fps: 30,
    frame_count: 1,
    processed_frame_count: 1,
    frame_stride: 1,
    frames: [
      {
        frame_index: 0,
        timestamp_seconds: 0,
        detections: detections.map((d, i) => ({
          frame_index: 0,
          timestamp_seconds: 0,
          bbox: [i * 100, i * 100, (i + 1) * 100, (i + 1) * 100],
          confidence: d.confidence ?? 0.9,
          class_name: "person" as const,
          track_id: d.track_id ?? `${i + 1}`,
          player_id: d.player_id,
          source_width: 1920,
          source_height: 1080,
        })),
      },
    ],
  };
}

describe("VideoAnalysisCard detection labels", () => {
  it("keeps the current playhead when initial-seek callbacks refresh and when switching cameras", async () => {
    function Harness() {
      const [view,setView]=useState('cam_1');
      return <VideoAnalysisCard labels={emptyLabels} match={match} players={emptyPlayers} timeline={emptyTimeline}
        videoSrc={view==='cam_1'?'/a.mp4':'/b.mp4'} displayViewId={view} seekToMs={30000}
        displayTimeMapping={{offsetMs:view==='cam_1'?0:-36,rate:1}}
        displayViewOptions={[{id:'cam_1',label:'A 机位',available:true},{id:'cam_2',label:'B 机位',available:true}]}
        onDisplayViewChange={setView} autoRallySegments={[]} />;
    }
    const {container}=render(<Harness />);
    let video=container.querySelector('video')!;
    Object.defineProperty(video,'duration',{configurable:true,value:600});
    fireEvent.loadedMetadata(video);
    expect(video.currentTime).toBe(30);
    video.currentTime=37;fireEvent.seeking(video);
    fireEvent.click(within(container).getByRole('button',{name:'B 机位'}));
    await waitFor(()=>expect(container.querySelector('video')?.getAttribute('src')).toBe('/b.mp4'));
    // 新 video 先进入 DOM，挂事件监听的 effect 在下一个宏任务才运行。只等 src 时，
    // CI 线程偶尔被挂起，下面的事件就会派发到还没挂上监听的元素，播放位置停在 0。
    // effect 挂监听时会立即按待切换的时间定位，所以等到这个位置出现再派发事件。
    await waitFor(()=>expect(container.querySelector('video')?.currentTime).toBeCloseTo(36.964,3));
    video=container.querySelector('video')!;
    Object.defineProperty(video,'duration',{configurable:true,value:600});
    fireEvent.loadedMetadata(video);fireEvent.seeked(video);
    expect(video.currentTime).toBeCloseTo(36.964,3);
    // Metadata/callback refresh must not reapply the original 30-second start.
    fireEvent.loadedMetadata(video);
    expect(video.currentTime).toBeCloseTo(36.964,3);
  });

  it("keeps the optional rally controls absent for existing call sites", () => {
    const { container } = render(
      <VideoAnalysisCard labels={emptyLabels} match={match} players={emptyPlayers} timeline={emptyTimeline} videoSrc="/test.mp4" />,
    );
    expect(container.querySelector("[data-auto-rally-cue]")).toBeNull();
    expect(container.querySelector("[data-auto-rally-bands]")).toBeNull();
    expect(container.querySelector(".rally-band-progress")).toBeNull();
    expect(container.querySelector('button[aria-label="自动跳过非比赛时间"]')).toBeNull();
  });

  it("maps a selected rally's canonical start to the displayed video's source time", async () => {
    const currentTimeDescriptor = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "currentTime");
    const durationDescriptor = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "duration");
    const playSpy = vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
    let sourceTimeSeconds = 0;
    Object.defineProperty(HTMLMediaElement.prototype, "currentTime", {
      configurable: true,
      get: () => sourceTimeSeconds,
      set: (value: number) => { sourceTimeSeconds = value; },
    });
    Object.defineProperty(HTMLMediaElement.prototype, "duration", { configurable: true, get: () => 20 });

    try {
      render(
        <VideoAnalysisCard
          labels={emptyLabels}
          match={match}
          players={emptyPlayers}
          timeline={emptyTimeline}
          videoSrc="/test.mp4"
          displayTimeMapping={{ offsetMs: 36, rate: 0.5 }}
          autoRallySegments={[{ id: "rally-1", ordinal: 1, startMs: 1000, endMs: 3000 }]}
          rallyNavigationRequest={{ requestId: 1, rally: { id: "rally-1", ordinal: 1, startMs: 1000, endMs: 3000 } }}
        />,
      );
      await waitFor(() => expect(sourceTimeSeconds).toBeCloseTo(0.536, 3));
      expect(playSpy).toHaveBeenCalled();
    } finally {
      if (currentTimeDescriptor) Object.defineProperty(HTMLMediaElement.prototype, "currentTime", currentTimeDescriptor);
      else Reflect.deleteProperty(HTMLMediaElement.prototype, "currentTime");
      if (durationDescriptor) Object.defineProperty(HTMLMediaElement.prototype, "duration", durationDescriptor);
      else Reflect.deleteProperty(HTMLMediaElement.prototype, "duration");
      playSpy.mockRestore();
    }
  });

  it("renders canonical P1..P4 for detections with player_id", () => {
    const overlay = makeTrackOverlay([
      { player_id: "Player_1" },
      { player_id: "Player_3" },
    ]);

    const { container } = render(
      <VideoAnalysisCard
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        trackingOverlay={overlay}
        trackingOverlayLoadState="available"
        videoSrc="/test.mp4"
      />
    );

    expect(container.textContent).toContain("P1");
    expect(container.textContent).toContain("P3");
    // 不应泄漏原始 track_id 数字作为标签
    expect(container.textContent).not.toMatch(/\bID\s*[12]\b/);
    expect(container.querySelector(`rect[stroke='${resolvePlayerIdentityHue("Player_1")}']`)).toBeTruthy();
    expect(container.querySelector(`rect[stroke='${resolvePlayerIdentityHue("Player_3")}']`)).toBeTruthy();
  });

  it("shows 'person' for detections without player_id (pre-lock frames)", () => {
    const overlay = makeTrackOverlay([
      { track_id: "1", player_id: undefined },
    ]);

    const { container } = render(
      <VideoAnalysisCard
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        trackingOverlay={overlay}
        trackingOverlayLoadState="available"
        videoSrc="/test.mp4"
      />
    );

    // 未锁定的检测显示 "person"，不显示原始 track_id
    expect(container.textContent).toContain("person");
    expect(container.textContent).not.toContain("ID 1");
  });

  it("does not leak raw track_id into labels", () => {
    // When player_id is canonical (Player_2), label must be P2 not ID 2 or track_id
    const overlay = makeTrackOverlay([
      { player_id: "Player_2", track_id: "164" },
    ]);

    const { container } = render(
      <VideoAnalysisCard
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        trackingOverlay={overlay}
        trackingOverlayLoadState="available"
        videoSrc="/test.mp4"
      />
    );

    expect(container.textContent).toContain("P2");
    expect(container.textContent).not.toContain("164");
    expect(container.textContent).not.toContain("ID 164");
    expect(container.textContent).not.toContain("ID164");
  });

  it("keeps ball point, ball path, and bounce candidates as independent real-data layers", () => {
    const ballTrajectory: BallTrajectoryArtifact = {
      schema_version: "cleaned_ball_trajectory.v1",
      job_id: "test",
      status: "available",
      detail: "",
      samples: [
        { frame_index: 1, timestamp_sec: -0.1, image_xy: [100, 100], court_xy: [8, 14], confidence: 0.9 },
        { frame_index: 2, timestamp_sec: 0, image_xy: [140, 120], court_xy: [9, 15], confidence: 0.8, interpolated: true },
      ],
    };
    const bounceEvents: BounceEventsArtifact = {
      schema_version: "bounce_events.v1",
      job_id: "test",
      status: "available",
      detail: "",
      events: [{ event_id: "bounce", frame_index: 1, timestamp_sec: 0, image_xy: [100, 100], court_xy: [8, 14], confidence: 0.8, detection_method: "test" }],
    };
    const { container } = render(
      <VideoAnalysisCard
        ballTrajectory={ballTrajectory}
        ballTrajectoryLoadState="available"
        bounceEvents={bounceEvents}
        bounceEventsLoadState="available"
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        videoSrc="/test.mp4"
      />,
    );
    const card = within(container);

    expect(card.getByTestId("video-ball-current")).toBeTruthy();
    expect(card.getByTestId("video-ball-segment")).toBeTruthy();
    expect(card.getByTestId("video-bounce")).toBeTruthy();

    fireEvent.click(card.getByLabelText("隐藏球路"));
    expect(card.getByLabelText("显示球路").getAttribute("aria-pressed")).toBe("false");
    expect(card.queryByTestId("video-ball-segment")).toBeNull();
    expect(card.getByTestId("video-ball-current")).toBeTruthy();
    expect(card.getByTestId("video-bounce")).toBeTruthy();
  });

  it("disables ball layers when the real artifact is unavailable", () => {
    const { container } = render(
      <VideoAnalysisCard
        ballTrajectoryLoadState="unavailable"
        bounceEventsLoadState="unavailable"
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        videoSrc="/test.mp4"
      />,
    );
    const card = within(container);

    expect(card.getByLabelText("球不可用").hasAttribute("disabled")).toBe(true);
    expect(card.getByLabelText("球路不可用").hasAttribute("disabled")).toBe(true);
    expect(card.getByLabelText("落点不可用").hasAttribute("disabled")).toBe(true);
  });
});

describe("VideoAnalysisCard court HUD collapse", () => {
  function makeTracks(): PipelineTrackPoint[] {
    return [
      {
        frame_index: 0,
        timestamp_seconds: 0,
        track_id: "Player_1",
        image_point: { x: 100, y: 200 },
        confidence: 0.9,
        side: "near",
        court_point: { x: 10, y: 10 },
      },
    ];
  }

  it("collapses the court HUD by default and expands on demand", () => {
    const { container } = render(
      <VideoAnalysisCard
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        pipelineTracks={makeTracks()}
        timeline={emptyTimeline}
        videoSrc="/test.mp4"
      />
    );
    const card = within(container);

    // 默认收起：只显示"球场地图"按钮，不渲染完整 HUD
    expect(card.getByLabelText("展开球场地图")).toBeTruthy();
    expect(card.queryByTestId("court-minimap-hud")).toBeNull();

    // 点击展开后显示完整 HUD，按钮文案/语义切换
    fireEvent.click(card.getByLabelText("展开球场地图"));
    expect(card.queryByTestId("court-minimap-hud")).toBeTruthy();
    expect(card.getByLabelText("收起球场地图")).toBeTruthy();

    // 再次点击收起
    fireEvent.click(card.getByLabelText("收起球场地图"));
    expect(card.queryByTestId("court-minimap-hud")).toBeNull();
  });
});

describe("VideoAnalysisCard projected court layers", () => {
  const geometry: DisplayViewGeometry = {
    viewId: "cam_1",
    videoId: "video-1",
    calibrationId: "calibration-1",
    orientation: "identity",
    sourceSize: { width: 1920, height: 1080 },
    calibrationImageSize: { width: 1920, height: 1080 },
    netImageSize: { width: 1920, height: 1080 },
    inverseHomography: [
      [40, 0, 100],
      [0, 20, 100],
      [0, 0, 1],
    ],
    calibrationQuality: { reprojection_error: 1.2, status: "ok" },
    netAnnotations: {
      left: { x: 300, y: 500 },
      center: { x: 960, y: 480 },
      right: { x: 1620, y: 500 },
    },
    courtState: "available",
    courtDetail: "场地标定可用",
    netState: "available",
    netDetail: "球网标定可用",
  };

  it("renders court and net in the same video SVG with independent toggles", () => {
    const { container } = render(
      <VideoAnalysisCard
        displayViewGeometry={geometry}
        displayViewId="cam_1"
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        videoSrc="/test.mp4"
      />,
    );
    const card = within(container);
    const svg = card.getByTestId("video-court-net-overlay").closest("svg");

    expect(card.getByTestId("video-court-boundary")).toBeTruthy();
    expect(card.getByTestId("video-net-overlay")).toBeTruthy();
    expect(svg).toBeTruthy();
    expect(svg?.getAttribute("viewBox")).toBe("0 0 1920 1080");

    fireEvent.click(card.getByLabelText("隐藏场地线"));
    expect(card.queryByTestId("video-court-boundary")).toBeNull();
    expect(card.getByTestId("video-net-overlay")).toBeTruthy();

    fireEvent.click(card.getByLabelText("隐藏球网"));
    expect(card.queryByTestId("video-net-overlay")).toBeNull();
  });

  it("disables only the unavailable geometry layer", () => {
    const { container } = render(
      <VideoAnalysisCard
        displayViewGeometry={{ ...geometry, netState: "unavailable", netDetail: "球网三点缺失", netAnnotations: {} }}
        displayViewId="cam_1"
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        videoSrc="/test.mp4"
      />,
    );
    const card = within(container);

    expect(card.getByTestId("video-court-boundary")).toBeTruthy();
    expect(card.getByLabelText("球网不可用").hasAttribute("disabled")).toBe(true);
    expect(card.getByLabelText("隐藏场地线").hasAttribute("disabled")).toBe(false);
  });

  it("does not reuse the old geometry before the target view seek completes", () => {
    const viewB: DisplayViewGeometry = {
      ...geometry,
      viewId: "cam_2",
      videoId: "video-2",
      inverseHomography: [
        [40, 0, 500],
        [0, 20, 100],
        [0, 0, 1],
      ],
      netAnnotations: {
        left: { x: 700, y: 500 },
        center: { x: 1360, y: 480 },
        right: { x: 1820, y: 500 },
      },
    };

    function Harness() {
      const [view, setView] = useState("cam_1");
      return (
        <VideoAnalysisCard
          displayViewGeometry={view === "cam_1" ? geometry : viewB}
          displayViewId={view}
          displayViewOptions={[
            { id: "cam_1", label: "A 机位", available: true },
            { id: "cam_2", label: "B 机位", available: true },
          ]}
          labels={emptyLabels}
          match={match}
          onDisplayViewChange={setView}
          players={emptyPlayers}
          timeline={emptyTimeline}
          videoSrc="/test.mp4"
        />
      );
    }

    const { container } = render(<Harness />);
    const card = within(container);
    const video = container.querySelector("video") as HTMLVideoElement;
    expect(card.getByTestId("video-court-boundary").getAttribute("points")).toContain("100,100");

    fireEvent.click(card.getByRole("button", { name: "B 机位" }));
    expect(card.queryByTestId("video-court-boundary")).toBeNull();

    fireEvent.loadedMetadata(video);
    expect(card.getByTestId("video-court-boundary").getAttribute("points")).toContain("500,100");

    fireEvent.click(card.getByRole("button", { name: "A 机位" }));
    expect(card.queryByTestId("video-court-boundary")).toBeNull();
    fireEvent.loadedMetadata(video);
    expect(card.getByTestId("video-court-boundary").getAttribute("points")).toContain("100,100");
  });
});

describe("VideoAnalysisCard multiview display", () => {
  function makeDualViewOverlay(): FusedPlayerOverlayArtifact {
    const frame = (x: number, courtX: number) => ({
      frame_index: 0,
      timestamp_seconds: 0,
      players: [{
        player_id: "Player_1",
        label: "P1",
        bbox: [x, 120, x + 80, 300],
        footpoint: [x + 40, 300],
        evidence_type: "base_observed" as const,
        source_confidence: 0.9,
        overlay_confidence: 0.9,
        canonical_court_position_ft: [courtX, 10],
      }],
    });
    return {
      schema_version: "multiview-fused-player-overlay.v2",
      job_id: "job-dual",
      reference_view_id: "cam_1",
      status: "available",
      detail: "",
      frame_count: 1,
      processed_frame_count: 1,
      source: { width: 1920, height: 1080 },
      frames: [frame(100, 4)],
      views: {
        cam_1: { view_id: "cam_1", status: "available", detail: "", source: { width: 1920, height: 1080 }, frames: [frame(100, 4)] },
        cam_2: { view_id: "cam_2", status: "available", detail: "", source: { width: 1920, height: 1080 }, frames: [frame(900, 16)] },
      },
    };
  }

  it("shows the first analyzed frame after browser quantization of the secondary-camera seek", () => {
    const artifact=makeDualViewOverlay();
    artifact.frames[0].timestamp_seconds=30;
    for(const view of Object.values(artifact.views ?? {}))view.frames[0].timestamp_seconds=30;
    const {container}=render(<VideoAnalysisCard labels={emptyLabels} match={match} players={emptyPlayers}
      timeline={emptyTimeline} videoSrc="/b.mp4" displayViewId="cam_2" seekToMs={30000}
      displayTimeMapping={{offsetMs:-36.478568515576626,rate:.9999993182325252}}
      fusedPlayerOverlay={artifact} fusedPlayerOverlayLoadState="available" />);
    const video=container.querySelector('video')!;
    fireEvent.loadedMetadata(video);
    video.currentTime=29.9635;fireEvent.seeked(video);
    expect(within(container).getByTestId('fused-player-Player_1')).toBeTruthy();
    expect(container.textContent).toContain('00:30');
  });

  it("keeps stroke labels on the current player with boxes hidden and skeleton enabled", () => {
    const pose: PoseOverlayArtifact = {
      job_id: "job-dual", status: "available", detail: "", keypoint_schema: "rtmpose26",
      source: { width: 1920, height: 1080 }, skeleton_edges: [],
      frames: [{ frame_index: 0, timestamp_seconds: 0, subjects: [{
        track_id: "Player_1", bbox: [100, 100, 180, 300], confidence: .9,
        keypoints: [{ name: "nose", x: 130, y: 130, confidence: .9, visible: true }],
      }] }],
    };
    const renderView = (view: string) => <VideoAnalysisCard
      displayViewId={view} fusedPlayerOverlay={makeDualViewOverlay()} fusedPlayerOverlayLoadState="available"
      labels={emptyLabels} match={match} players={emptyPlayers} timeline={emptyTimeline} videoSrc="/test.mp4"
      poseOverlay={pose} poseOverlayLoadState="available"
      shots={["Player_1", "Player_2"].map(hitter_player_id => ({
        hitter_player_id, ownership_status: "confirmed", contact_ms: 0, stroke_type: "backhand",
      }))}
    />;
    const { container, rerender } = render(renderView("cam_1"));
    const card = within(container);
    expect(card.getByText("反手").getAttribute("x")).toBe("140");
    fireEvent.click(card.getByLabelText("隐藏球员框"));
    expect(card.queryByTestId("fused-player-Player_1")).toBeNull();
    expect(card.getByLabelText("隐藏骨架")).toBeTruthy();
    expect(card.getByText("反手")).toBeTruthy();
    rerender(renderView("cam_2"));
    expect(card.getByText("反手").getAttribute("x")).toBe("940");
    fireEvent.click(card.getByLabelText("隐藏动作"));
    expect(card.queryByText("反手")).toBeNull();
  });

  it("puts the stroke label beside a player at the top edge instead of covering them", () => {
    const overlay = makeDualViewOverlay();
    // 参考机位可能读顶层 frames，两处都要改。
    for (const { frames } of [overlay, overlay.views!.cam_1]) frames[0].players[0].bbox = [100, 10, 140, 110];
    const { container } = render(<VideoAnalysisCard
      displayViewId="cam_1" fusedPlayerOverlay={overlay} fusedPlayerOverlayLoadState="available"
      labels={emptyLabels} match={match} players={emptyPlayers} timeline={emptyTimeline} videoSrc="/test.mp4"
      shots={[{ hitter_player_id: "Player_1", ownership_status: "confirmed", contact_ms: 0, stroke_type: "forehand" }]}
    />);
    const label = within(container).getByText("正手");
    const chip = label.previousElementSibling!;
    expect(Number(chip.getAttribute("x"))).toBeGreaterThan(140);
    expect(Number(label.getAttribute("y"))).toBeLessThan(110);
    expect(chip.getAttribute("stroke")).toBe(resolvePlayerIdentityHue("Player_1"));
  });

  it("switches Player overlay and minimap together to the selected view", () => {
    function Harness() {
      const [view, setView] = useState("cam_1");
      return (
        <VideoAnalysisCard
          displayViewId={view}
          displayViewOptions={[
            { id: "cam_1", label: "A 机位", available: true },
            { id: "cam_2", label: "B 机位", available: true },
          ]}
          fusedPlayerOverlay={makeDualViewOverlay()}
          fusedPlayerOverlayLoadState="available"
          labels={emptyLabels}
          match={match}
          onDisplayViewChange={setView}
          players={emptyPlayers}
          timeline={emptyTimeline}
          videoSrc="/test.mp4"
        />
      );
    }

    const { container } = render(<Harness />);
    const card = within(container);
    expect(card.getByTestId("fused-player-Player_1").querySelector("rect")?.getAttribute("x")).toBe("100");
    fireEvent.click(card.getByLabelText("展开球场地图"));
    const aHudX = card.getByTestId("hud-player-1").querySelector("circle")?.getAttribute("cx");
    fireEvent.click(card.getByRole("button", { name: "B 机位" }));
    expect(card.getByTestId("fused-player-Player_1").querySelector("rect")?.getAttribute("x")).toBe("900");
    const bHudX = card.getByTestId("hud-player-1").querySelector("circle")?.getAttribute("cx");
    expect(aHudX).not.toBeNull();
    expect(bHudX).not.toBe(aHudX);
  });

  it("keeps canonical Player identity through an A→B→A round trip", () => {
    function Harness() {
      const [view, setView] = useState("cam_1");
      return (
        <VideoAnalysisCard
          displayViewId={view}
          displayViewOptions={[
            { id: "cam_1", label: "A 机位", available: true },
            { id: "cam_2", label: "B 机位", available: true },
          ]}
          fusedPlayerOverlay={makeDualViewOverlay()}
          fusedPlayerOverlayLoadState="available"
          labels={emptyLabels}
          match={match}
          onDisplayViewChange={setView}
          players={emptyPlayers}
          timeline={emptyTimeline}
          videoSrc="/test.mp4"
        />
      );
    }

    const { container } = render(<Harness />);
    const card = within(container);
    const player = () => card.getByTestId("fused-player-Player_1").querySelector("rect")?.getAttribute("x");

    expect(player()).toBe("100");
    fireEvent.click(card.getByRole("button", { name: "B 机位" }));
    expect(player()).toBe("900");
    fireEvent.click(card.getByRole("button", { name: "A 机位" }));
    expect(player()).toBe("100");
    expect(card.getByText("P1")).toBeTruthy();
  });

  it("keeps a missing target-view bbox hidden without borrowing another Player's box", () => {
    const artifact = makeDualViewOverlay();
    const targetView = artifact.views?.cam_2;
    if (!targetView) {
      throw new Error("Expected dual-view fixture to include cam_2");
    }
    const sourcePlayer = targetView.frames[0].players[0];
    targetView.frames[0].players = [
      { ...sourcePlayer, bbox: null, footpoint: null, evidence_type: "cross_view_projected" },
      { ...sourcePlayer, player_id: "Player_2", label: "P2", bbox: [1200, 100, 1280, 300], footpoint: [1240, 300] },
    ];

    const { container } = render(
      <VideoAnalysisCard
        displayViewId="cam_2"
        displayViewOptions={[{ id: "cam_2", label: "B 机位", available: true }]}
        fusedPlayerOverlay={artifact}
        fusedPlayerOverlayLoadState="available"
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        videoSrc="/test.mp4"
      />,
    );
    const card = within(container);

    expect(card.queryByTestId("fused-player-Player_1")).toBeNull();
    expect(card.getByTestId("fused-player-Player_2")).toBeTruthy();
    expect(card.getByText("P2")).toBeTruthy();
  });

  it("renders real unbound observations anonymously without inventing a P label", () => {
    const artifact = makeDualViewOverlay();
    artifact.frames[0].anonymous_observations = [{
      observation_id: "cam_1:tracklet-7",
      bbox: [700, 120, 780, 320],
      footpoint: [740, 320],
      source_confidence: 0.88,
      evidence_type: "base_observed",
    }];
    const { container } = render(
      <VideoAnalysisCard
        fusedPlayerOverlay={artifact}
        fusedPlayerOverlayLoadState="available"
        labels={emptyLabels}
        match={match}
        players={emptyPlayers}
        timeline={emptyTimeline}
        videoSrc="/test.mp4"
      />,
    );
    const card = within(container);
    expect(card.getByTestId("anonymous-player-observation")).toBeTruthy();
    expect(card.getByText("未确认球员")).toBeTruthy();
    expect(card.queryByText("P2")).toBeNull();
  });

});

describe("VideoAnalysisCard playback layout", () => {
  const ball: BallTrajectoryArtifact = {
    schema_version: "cleaned_ball_trajectory.v1", job_id: "test", status: "available", detail: "",
    samples: [2, 5].map((timestamp_sec, frame_index) => ({
      frame_index, timestamp_sec, image_xy: [100, 100], court_xy: [8, 14], confidence: 0.9,
    })),
  };
  const setup = () => {
    const { container } = render(<VideoAnalysisCard
      labels={emptyLabels} match={match} players={emptyPlayers} timeline={emptyTimeline} videoSrc="/test.mp4"
      ballTrajectory={ball} ballTrajectoryLoadState="available" analyzedRangeMs={{ startMs: 0, endMs: 5000 }}
      autoRallySegments={[{ id: "r1", ordinal: 1, startMs: 1000, endMs: 3000 }]}
    />);
    const video = container.querySelector("video")!;
    Object.defineProperty(video, "duration", { configurable: true, value: 10 });
    fireEvent.loadedMetadata(video);
    const seek = (seconds: number) => { video.currentTime = seconds; fireEvent.seeked(video); };
    return { container, card: within(container), video, seek };
  };

  it("has a single progress bar and marks the time that was not analysed", () => {
    const { container, card } = setup();
    expect(card.getAllByLabelText("视频播放进度")).toHaveLength(1);
    expect(container.querySelector<HTMLElement>("[data-unanalyzed]")?.style.left).toBe("50%");
  });

  it("shows the ball during a rally and hides it between rallies", () => {
    const { container, card, seek } = setup();
    seek(2);
    expect(card.getByTestId("video-ball-current")).toBeTruthy();
    expect(container.textContent).toContain("第 1 回合");
    seek(5);
    expect(card.queryByTestId("video-ball-current")).toBeNull();
    expect(container.textContent).toContain("回合间歇");
    seek(6);
    expect(container.textContent).toContain("未分析");
  });
});
