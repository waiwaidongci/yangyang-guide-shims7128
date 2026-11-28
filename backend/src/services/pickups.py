from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.constants.workflow import OrderStatus
from src.models.order import PickupOrder
from src.models.pickup import PickupEvent
from src.services.audit import record, to_stamp, utc_stamp
from src.services.lineage import lineage_root

EXPORT_COLUMNS = ('order_id', 'plan_id', 'site_id', 'packs', 'picked_packs', 'remaining_packs', 'created_at')


def order_info(order):
    return {'id': order.id, 'plan_id': order.plan_id, 'site_id': order.site_id, 'packs': order.packs,
            'picked_packs': order.picked_packs, 'remaining_packs': order.packs - order.picked_packs,
            'status': order.status, 'created_at': order.created_at, 'voided_at': order.voided_at}


def event_info(event):
    return {'id': event.id, 'order_id': event.order_id, 'packs': event.packs,
            'effective_at': event.effective_at, 'request_id': event.request_id, 'created_at': event.created_at}


def record_pickup(session, order_id, payload, actor):
    """提货入账：按生效先后与更正结算，request_id 去重保证重试不重复扣包。"""
    existing = session.scalar(select(PickupEvent).where(PickupEvent.request_id == payload.request_id))
    if existing is not None:
        return {'event': event_info(existing), 'order': order_info(session.get(PickupOrder, existing.order_id)),
                'replay': True}
    order = session.scalar(select(PickupOrder).where(PickupOrder.id == order_id).with_for_update())
    if order is None:
        raise LookupError('找不到提货单')
    effective = to_stamp(payload.effective_at)
    if order.status == OrderStatus.DONE:
        raise HTTPException(409, '该提货单已提完')
    if order.status == OrderStatus.VOID and not (order.void_effective_at and effective < order.void_effective_at):
        raise HTTPException(409, '该提货单已停领')
    remaining = order.packs - order.picked_packs
    if payload.packs > remaining:
        raise ValueError(f'提货包数超过该单剩余 {remaining} 包。')
    order.picked_packs += payload.packs
    if order.picked_packs == order.packs:
        order.status = OrderStatus.DONE
    event = PickupEvent(order_id=order.id, packs=payload.packs, effective_at=effective,
                        request_id=payload.request_id, actor_id=actor.id, created_at=utc_stamp())
    session.add(event)
    record(session, 'pickup.recorded', order.id, actor.id)
    try:
        session.commit()
    except IntegrityError:
        # 并发重试撞上了同一 request_id：以先入账的为准，不重复扣包。
        session.rollback()
        existing = session.scalar(select(PickupEvent).where(PickupEvent.request_id == payload.request_id))
        if existing is None:
            raise
        return {'event': event_info(existing), 'order': order_info(session.get(PickupOrder, existing.order_id)),
                'replay': True}
    return {'event': event_info(event), 'order': order_info(order), 'replay': False}


def list_orders(session, dataset_id):
    root = lineage_root(session, dataset_id)
    statement = select(PickupOrder).where(PickupOrder.lineage_id == root).order_by(PickupOrder.id.desc()).limit(200)
    return [order_info(order) for order in session.scalars(statement)]


def pickable_orders(session, dataset_id):
    """正式导出只含当前可提货的单：有效且尚有未提包数。"""
    root = lineage_root(session, dataset_id)
    statement = (select(PickupOrder)
                 .where(PickupOrder.lineage_id == root, PickupOrder.status == OrderStatus.ACTIVE)
                 .order_by(PickupOrder.site_id, PickupOrder.id))
    rows = []
    for order in session.scalars(statement):
        remaining = order.packs - order.picked_packs
        if remaining > 0:
            rows.append({'order_id': order.id, 'plan_id': order.plan_id, 'site_id': order.site_id,
                         'packs': order.packs, 'picked_packs': order.picked_packs,
                         'remaining_packs': remaining, 'created_at': order.created_at})
    return rows
