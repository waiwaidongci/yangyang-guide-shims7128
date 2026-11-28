from datetime import datetime, timezone


def utc_stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def to_stamp(value):
    """把请求中的生效时间规范为 UTC 秒级时间戳；未带时区按 UTC 处理。"""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec='seconds')

from src.models.audit import Audit


def record(session, action, object_id, actor_id=None):
    session.add(Audit(action=action, object_id=object_id, actor_id=actor_id, created_at=utc_stamp()))
