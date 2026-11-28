from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class Correction(Base):
    """晚到的训练实耗更正：入账后生成新台账版本并重训两种模型，留出工地照旧。"""

    __tablename__ = 'corrections'

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(80), unique=True)
    source_dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id'))
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id'))
    run_id: Mapped[int] = mapped_column(ForeignKey('analysis_runs.id'))
    effective_at: Mapped[str] = mapped_column(String(40))
    rows: Mapped[list] = mapped_column(JSON)
    actor_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    created_at: Mapped[str] = mapped_column(String(32))
