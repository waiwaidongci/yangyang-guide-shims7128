from enum import StrEnum


class Role(StrEnum):
    ADMIN = 'admin'
    ANALYST = 'analyst'
    VIEWER = 'viewer'


class RunStatus(StrEnum):
    QUEUED = 'queued'
    RUNNING = 'running'
    COMPLETED = 'completed'
    FAILED = 'failed'


class Decision(StrEnum):
    APPROVED = 'approved'
    REJECTED = 'rejected'


class PlanStatus(StrEnum):
    DRAFT = 'draft'
    SIGNED = 'signed'
    SUPERSEDED = 'superseded'


class OrderStatus(StrEnum):
    ACTIVE = 'active'
    DONE = 'done'
    VOID = 'void'
