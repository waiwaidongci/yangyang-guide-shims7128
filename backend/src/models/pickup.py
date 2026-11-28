from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class PickupEvent(Base):
    """一次提货入账，request_id 去重保证重试不重复扣包。"""

    __tablename__ = 'pickup_events'

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('pickup_orders.id'), index=True)
    packs: Mapped[int] = mapped_column()
    effective_at: Mapped[str] = mapped_column(String(40))
    request_id: Mapped[str] = mapped_column(String(80), unique=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    created_at: Mapped[str] = mapped_column(String(32))
