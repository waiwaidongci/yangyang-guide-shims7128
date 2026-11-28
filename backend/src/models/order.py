from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class PickupOrder(Base):
    """签核后生成的工地提货单，未提完前可凭单提货。"""

    __tablename__ = 'pickup_orders'

    id: Mapped[int] = mapped_column(primary_key=True)
    lineage_id: Mapped[int] = mapped_column(index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey('truck_plans.id'), index=True)
    site_id: Mapped[str] = mapped_column(String(80), index=True)
    packs: Mapped[int] = mapped_column()
    picked_packs: Mapped[int] = mapped_column()
    status: Mapped[str] = mapped_column(String(16), index=True)
    created_at: Mapped[str] = mapped_column(String(32))
    voided_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    void_effective_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
