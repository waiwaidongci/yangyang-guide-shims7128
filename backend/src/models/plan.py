from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class TruckPlan(Base):
    """一次整车分配方案：给定整车包数在各工地间的整包分配，签核后生效。"""

    __tablename__ = 'truck_plans'

    id: Mapped[int] = mapped_column(primary_key=True)
    lineage_id: Mapped[int] = mapped_column(index=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('analysis_runs.id'), index=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id'))
    correction_id: Mapped[int | None] = mapped_column(ForeignKey('corrections.id'), nullable=True)
    truck_packs: Mapped[int] = mapped_column()
    pack_size: Mapped[int] = mapped_column()
    reserve_rate: Mapped[float] = mapped_column()
    status: Mapped[str] = mapped_column(String(16), index=True)
    effective_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    allocation: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    created_at: Mapped[str] = mapped_column(String(32))
    signed_by: Mapped[int | None] = mapped_column(ForeignKey('accounts.id'), nullable=True)
    signed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
