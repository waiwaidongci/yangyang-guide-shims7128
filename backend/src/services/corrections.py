from sqlalchemy import func, select

from src.constants.workflow import RunStatus
from src.domain.records import parse_rows
from src.models.correction import Correction
from src.models.run import Run
from src.services.audit import record, to_stamp, utc_stamp
from src.services.catalog import add_dataset, get_dataset
from src.services.queue import notify_worker


def correction_info(correction, replay=False):
    return {'correction_id': correction.id, 'source_dataset_id': correction.source_dataset_id,
            'dataset_id': correction.dataset_id, 'run_id': correction.run_id,
            'effective_at': correction.effective_at, 'replay': replay}


def post_correction(session, dataset_id, payload, actor):
    """训练实耗更正入账：生成新台账版本并排队重训，留出工地照旧。request_id 去重。"""
    existing = session.scalar(select(Correction).where(Correction.request_id == payload.request_id))
    if existing is not None:
        return correction_info(existing, replay=True)
    dataset = get_dataset(session, dataset_id)
    records = {row.id: row for row in parse_rows(dataset.rows)}
    fixes = {}
    for row in payload.rows:
        record_row = records.get(row.id)
        if record_row is None:
            raise ValueError(f'台账中不存在备料批次 {row.id}。')
        if record_row.split != 'train':
            raise ValueError(f'备料批次 {row.id} 属于{record_row.split}分区，仅可更正训练实耗。')
        fixes[row.id] = row.actual_shims
    cells = [dict(cell) for cell in dataset.rows]
    for cell in cells:
        if cell['id'] in fixes:
            cell['actual_shims'] = str(fixes[cell['id']])
    sequence = session.scalar(
        select(func.count()).select_from(Correction).where(Correction.source_dataset_id == dataset_id)) + 1
    corrected = add_dataset(session, f'{dataset.name}-更正{sequence}', cells, actor.id)
    latest = session.scalar(select(Run).where(Run.dataset_id == dataset_id).order_by(Run.id.desc()).limit(1))
    run = Run(label=f'更正重训-{corrected.name}', dataset_id=corrected.id, created_by=actor.id,
              created_at=utc_stamp(), status=RunStatus.QUEUED, settings=latest.settings if latest else {})
    session.add(run)
    session.flush()
    correction = Correction(request_id=payload.request_id, source_dataset_id=dataset_id,
                            dataset_id=corrected.id, run_id=run.id, effective_at=to_stamp(payload.effective_at),
                            rows=[{'id': row.id, 'actual_shims': row.actual_shims} for row in payload.rows],
                            actor_id=actor.id, created_at=utc_stamp())
    session.add(correction)
    session.flush()
    record(session, 'correction.posted', correction.id, actor.id)
    record(session, 'dataset.imported', corrected.id, actor.id)
    record(session, 'run.queued', run.id, actor.id)
    session.commit()
    notify_worker()
    return correction_info(correction)
