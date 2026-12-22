"""Reject ambiguous partial-person evidence inside a stronger same-frame body.

This is an abstention, not an identity transfer: a covered box can represent
either a duplicate detection or an occluded player. Neither supports a second
independent identity measurement until it separates from the containing body.
"""
from math import isfinite

VERSION = 'same-view-containment.v1'
NET_CROWD_VERSION = 'near-net-overlap-abstention.v2'


def ambiguous_net_crowd_observations(observations, identity_by_observation=None):
    """Do not choose a body identity from strongly overlapping net-side boxes.

    Either box may span two people. Reject both ambiguous measurements, retaining
    independent evidence from the opposite camera and the frozen roster itself.
    Court end thresholds and reported quality gates are unchanged.
    """
    from app.vision.multiview.image_track_handoff import bbox_iou
    rejected = set()
    identities = identity_by_observation or {}
    eligible = [obs for obs in observations
        if obs.detection_origin == 'base' and obs.confidence >= .25
        and abs((obs.canonical_y_ft if obs.canonical_y_ft is not None else obs.local_y_ft)-22.) <= 6.]
    for index, one in enumerate(eligible):
        for two in eligible[index+1:]:
            if (one.view_id != two.view_id or one.source_frame_index != two.source_frame_index
                    or one.track_id == two.track_id or bbox_iou(one.bbox, two.bbox) < .3):
                continue
            x1,y1,x2,y2 = one.bbox
            a,b,c,d = two.bbox
            area_one, area_two = (x2-x1)*(y2-y1), (c-a)*(d-b)
            owners = {identities[id(obs)] for obs in (one,two) if id(obs) in identities}
            if (len(owners)==1 and bbox_iou(one.bbox,two.bbox)>=.65
                    and max(area_one,area_two)/min(area_one,area_two)<=1.75):
                # A nearly identical replacement track of the same known body
                # is a duplicate/fragment, not evidence of two crowd identities.
                # The nested-box guard can retain the stronger measured body.
                continue
            covered = max(0., min(x2,c)-max(x1,a))*max(0., min(y2,d)-max(y1,b))/min(area_one,area_two)
            if covered >= .65:
                rejected.update((id(one),id(two)))
    return rejected


def ambiguous_nested_observations(observations):
    rejected = set()
    for obs in observations:
        box = obs.bbox
        if not box or len(box) != 4 or not all(map(isfinite, box)):
            continue
        x1, y1, x2, y2 = box
        area = (x2-x1)*(y2-y1)
        if x2 <= x1 or y2 <= y1:
            continue
        for peer in observations:
            if (peer is obs or peer.view_id != obs.view_id
                    or peer.source_frame_index != obs.source_frame_index
                    or peer.detection_origin != 'base' or peer.confidence < .5):
                continue
            other = peer.bbox
            if not other or len(other) != 4 or not all(map(isfinite, other)):
                continue
            a, b, c, d = other
            if c <= a or d <= b or (c-a)*(d-b) < area*1.25:
                continue
            covered = max(0., min(x2,c)-max(x1,a))*max(0., min(y2,d)-max(y1,b))/area
            # Similar footpoints distinguish a partial/duplicate body from a
            # separate player standing behind it in this camera's perspective.
            if (covered >= .9 and abs(y2-d) <= .2*(d-b)
                    and abs((x1+x2-a-c)/2) <= .25*(c-a)):
                rejected.add(id(obs))
                break
    return rejected


def nested_body(a, b):
    """Same head and horizontal extent, with one cropped body."""
    if not a or not b or len(a) != 4 or len(b) != 4:
        return False
    x, y, r, d = a
    u, v, s, t = b
    w, h = r - x, d - y
    W, H = s - u, t - v
    if min(w, h, W, H) <= 0:
        return False
    overlap = max(0, min(r, s) - max(x, u))
    intersection = overlap * max(0, min(d, t) - max(y, v))
    return (
        intersection >= 0.95 * min(w * h, W * H)
        and abs(y - v) <= 0.06 * min(h, H)
        and (
            (overlap >= 0.83 * max(w, W) and abs(x + r - u - s) <= 0.24 * max(w, W))
            or (
                overlap >= 0.6 * max(w, W)
                and abs(d - t) <= 0.04 * min(h, H)
                and min(abs(x - u), abs(r - s)) <= 0.06 * max(w, W)
            )
        )
    )


def smaller_body(a, b):
    """The crop of two nested boxes. Near-equal boxes keep the longer-lived track.

    A crop that loses the legs puts the foot several feet too far away, so the
    fuller box is the body unless the other camera says otherwise.
    """
    x, y = ((o.bbox[2] - o.bbox[0]) * (o.bbox[3] - o.bbox[1]) for o in (a, b))
    if max(x, y) >= 1.1 * min(x, y):
        return a if x < y else b
    return max((a, b), key=lambda o: (o.track_id is None, o.track_id or 0))


def duplicate_ids(observations):
    """One body, one observation. The other camera decides only when it clearly can."""
    from math import dist, inf

    def support(o):
        return min(
            (
                dist((o.canonical_x_ft, o.canonical_y_ft), (p.canonical_x_ft, p.canonical_y_ft))
                for p in observations
                if p.view_id != o.view_id and p.detection_origin == "base"
            ),
            default=inf,
        )

    def loser(a, b):
        near, far = sorted((a, b), key=support)
        if support(near) <= 4.0 and support(far) - support(near) >= 2.0:
            return far
        if (a.tracking_status == "candidate") != (b.tracking_status == "candidate"):
            return a if a.tracking_status == "candidate" else b
        return smaller_body(a, b)

    rejected = set()
    for i, a in enumerate(observations):
        for b in observations[i + 1 :]:
            if (
                a.view_id == b.view_id
                and a.source_frame_index == b.source_frame_index
                and a.detection_origin == b.detection_origin == "base"
                and nested_body(a.bbox, b.bbox)
            ):
                rejected.add(id(loser(a, b)))
    return rejected


def same_fragment(a, b):
    """A narrow crop of a continuing track, sharing head, feet and one edge."""
    if nested_body(a, b):
        return True
    if not a or not b:
        return False
    x, y, r, d = a
    u, v, s, t = b
    w, h = r - x, d - y
    W, H = s - u, t - v
    return (
        min(w, h, W, H) > 0
        and abs(y - v) < 0.08 * min(h, H)
        and abs(d - t) < 0.12 * max(h, H)
        and min(abs(x - u), abs(r - s)) < 0.1 * max(w, W)
        and min(r, s) - max(x, u) >= 0.9 * min(w, W)
    )
