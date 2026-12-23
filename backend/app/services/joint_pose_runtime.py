"""Reuse the same lazy pose adapter through joint processing and its completion callback."""
from contextlib import contextmanager
from contextvars import ContextVar

_current = ContextVar("joint_pose_runtime", default=None)


@contextmanager
def joint_pose_scope():
    token = _current.set({})
    try:
        yield
    finally:
        _current.reset(token)


def joint_pose_adapter(settings):
    from app.vision.pose.rtmpose26_adapter import RTMPose26Adapter

    cache = _current.get()
    adapter = cache.get("adapter") if cache is not None else None
    if adapter is None:
        adapter = RTMPose26Adapter(
            config_path=settings.rtmpose_config_path, checkpoint_path=settings.rtmpose_checkpoint_path,
            device=settings.rtmpose_device, conf_threshold=settings.pose_confidence,
            conf_exit_threshold=settings.pose_confidence_exit, keypoint_schema=settings.pose_keypoint_schema,
        )
        if cache is not None:
            cache["adapter"] = adapter
    return adapter
