from sqlalchemy import select

from src.models.correction import Correction


def lineage_root(session, dataset_id):
    """台账谱系根：更正产生的新台账挂在源台账下，提货与改配沿整条谱系结算。"""
    current = dataset_id
    seen = set()
    while current not in seen:
        seen.add(current)
        parent = session.scalar(select(Correction.source_dataset_id).where(Correction.dataset_id == current))
        if parent is None:
            return current
        current = parent
    raise ValueError('台账谱系存在环路，请核对更正记录。')
