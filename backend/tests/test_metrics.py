import pytest

from app.schemas.tracking import ProjectedTrackPoint
from app.vision.pickleball_performance_engine.doubles_spacing_metrics import doubles_spacing
from app.vision.pickleball_performance_engine.heatmap_generator import generate_heatmap
from app.vision.pickleball_performance_engine.metric_inputs import standard_court_metric_points
from app.vision.pickleball_performance_engine.speed_metrics import speed_summaries
from app.vision.pickleball_performance_engine.trajectory_metrics import total_distances
from app.vision.pickleball_performance_engine.zone_metrics import kitchen_dwell


def point(track_id, frame, time, x, y, side="near"):
    return ProjectedTrackPoint(
        frame_index=frame,
        timestamp_seconds=time,
        track_id=track_id,
        image_point={"x": x * 10, "y": y * 10},
        confidence=1,
        side=side,
        court_point={"x": x, "y": y},
    )


def test_distance_and_speed_metrics():
    points = [point("p1", 0, 0, 0, 0), point("p1", 1, 1, 3, 4), point("p1", 2, 2, 6, 8)]

    distances = total_distances(points)
    speeds = speed_summaries(points)

    assert distances[0].distance_ft == pytest.approx(10)
    assert speeds[0].average_speed_ft_per_s == pytest.approx(5)
    assert speeds[0].max_speed_ft_per_s == pytest.approx(5)


def test_top_speed_can_ignore_single_frame_jumps():
    # Walking at 5 ft/s, with one frame placed 4 ft away by the other camera.
    points = [point("p1", i, i / 30, 5 + (4 if i == 45 else 0), i / 6) for i in range(91)]

    assert speed_summaries(points)[0].max_speed_ft_per_s > 100
    sustained = speed_summaries(points, max_speed_window_sec=0.5)[0]
    assert 5 <= sustained.max_speed_ft_per_s < 10
    assert sustained.segments == speed_summaries(points)[0].segments
    # Shorter than the window: use the whole track. A single point has no speed.
    assert speed_summaries(points[:4], max_speed_window_sec=0.5)[0].max_speed_ft_per_s == pytest.approx(5)
    assert speed_summaries(points[:1], max_speed_window_sec=0.5)[0].max_speed_ft_per_s == 0


def test_kitchen_dwell_heatmap_and_doubles_spacing():
    points = [
        point("a", 0, 0, 5, 14),
        point("a", 1, 1, 5, 16),
        point("a", 2, 2, 5, 18),
        point("b", 0, 0, 15, 14),
        point("b", 1, 1, 15, 16),
        point("b", 2, 2, 15, 18),
    ]

    dwell = kitchen_dwell(points)
    heatmap = generate_heatmap(points, rows=4, cols=2)
    spacing = doubles_spacing(points)

    assert dwell[0].kitchen_frames == 2
    assert dwell[0].kitchen_seconds == pytest.approx(1)
    assert sum(cell.count for cell in heatmap.cells) == 6
    assert spacing[0].average_spacing_ft == pytest.approx(10)


def test_standard_court_metric_points_exclude_out_of_bounds_projected_observations():
    tracks = [
        point("p1", 0, 0, 0, 0),
        point("p1", 1, 1, 3, 4),
        point("p1", 2, 2, 3, 44.2195),
        point("p2", 0, 0, 5, 14),
        point("p2", 1, 1, 5, 44.2195),
    ]

    metric_tracks = standard_court_metric_points(tracks)
    distances = total_distances(metric_tracks)
    speeds = speed_summaries(metric_tracks)
    heatmap = generate_heatmap(metric_tracks)

    assert distances[0].distance_ft == pytest.approx(5)
    assert speeds[0].average_speed_ft_per_s == pytest.approx(5)
    assert sum(cell.count for cell in heatmap.cells) == 3
    assert all(segment.end_time <= 1 for summary in speeds for segment in summary.segments)
