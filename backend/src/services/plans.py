from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import func, select

from src.constants.workflow import Decision, OrderStatus, PlanStatus, RunStatus
from src.domain.allocation import allocate_truck
from src.models.correction import Correction
from src.models.order import PickupOrder
from src.models.pickup import PickupEvent
from src.models.plan import TruckPlan
from src.models.review import Review
from src.models.run import Run
from src.services.audit import record, utc_stamp
from src.services.lineage import lineage_root


def plan_info(plan):
    keys = ('id', 'run_id', 'dataset_id', 'lineage_id', 'truck_packs', 'pack_size', 'reserve_rate',
            'status', 'effective_at', 'allocation', 'summary', 'created_at', 'signed_at')
    return {key: getattr(plan, key) for key in keys}


def picked_by_site(session, lineage_id):
    """已提货的包数算在原工地：按谱系汇总全部提货入账。"""
    rows = session.execute(
        select(PickupOrder.site_id, func.coalesce(func.sum(PickupEvent.packs), 0))
        .join(PickupEvent, PickupEvent.order_id == PickupOrder.id)
        .where(PickupOrder.lineage_id == lineage_id)
        .group_by(PickupOrder.site_id)).all()
    return {site: total for site, total in rows}


def active_orders(session, lineage_id, *, lock=False):
    statement = select(PickupOrder).where(PickupOrder.lineage_id == lineage_id,
                                          PickupOrder.status == OrderStatus.ACTIVE)
    if lock:
        statement = statement.with_for_update()
    return session.scalars(statement).all()


def create_plan(session, payload, actor):
    run = session.get(Run, payload.run_id)
    if run is None or run.status != RunStatus.COMPLETED or run.result is None:
        raise LookupError('找不到已完成的运行')
    review = session.get(Review, run.id)
    if review is None or review.decision != Decision.APPROVED:
        raise HTTPException(409, '分析结果获批后才能生成整车方案')
    root = lineage_root(session, run.dataset_id)
    options = run.result['details']['options']
    picked = picked_by_site(session, root)
    sites = [{'site_id': item['site_id'],
              'huber_required_pieces': item['huber_required_pieces'],
              'ols_required_pieces': item['ols_required_pieces'],
              'picked_packs': picked.get(item['site_id'], 0)} for item in run.result['items']]
    old_orders = [{'id': order.id, 'site_id': order.site_id,
                   'remaining_packs': order.packs - order.picked_packs}
                  for order in active_orders(session, root) if order.packs > order.picked_packs]
    result = allocate_truck(sites, old_orders, payload.truck_packs, options['pack_size'])
    correction_id = session.scalar(select(Correction.id).where(Correction.run_id == run.id))
    plan = TruckPlan(lineage_id=root, run_id=run.id, dataset_id=run.dataset_id, correction_id=correction_id,
                     truck_packs=payload.truck_packs, pack_size=options['pack_size'],
                     reserve_rate=options['reserve_rate'], status=PlanStatus.DRAFT,
                     allocation=result['allocation'],
                     summary={**result['summary'], 'preserved_order_ids': result['preserved_order_ids']},
                     created_by=actor.id, created_at=utc_stamp())
    session.add(plan)
    session.flush()
    record(session, 'plan.created', plan.id, actor.id)
    session.commit()
    return plan_info(plan)


def get_plan(session, plan_id):
    plan = session.get(TruckPlan, plan_id)
    if plan is None:
        raise LookupError('找不到整车方案')
    return plan


def list_plans(session, dataset_id):
    statement = select(TruckPlan).order_by(TruckPlan.id.desc()).limit(100)
    if dataset_id is not None:
        statement = statement.where(TruckPlan.lineage_id == lineage_root(session, dataset_id))
    return [plan_info(plan) for plan in session.scalars(statement)]


def sign_plan(session, plan_id, actor):
    """签核整车方案：旧单按新分配能保则保，保不住的停领，差额生成新提货单。"""
    plan = session.scalar(select(TruckPlan).where(TruckPlan.id == plan_id).with_for_update())
    if plan is None:
        raise LookupError('找不到整车方案')
    if plan.status != PlanStatus.DRAFT:
        raise HTTPException(409, '仅草稿状态的方案可签核')
    stale = session.scalar(select(TruckPlan).where(TruckPlan.lineage_id == plan.lineage_id,
                                                   TruckPlan.status == PlanStatus.SIGNED,
                                                   TruckPlan.id > plan.id))
    if stale is not None:
        raise HTTPException(409, '已有更新的签核方案，本方案已过时，请重新试算')
    now = utc_stamp()
    effective = now
    if plan.correction_id is not None:
        effective = session.get(Correction, plan.correction_id).effective_at
    plan.effective_at = effective

    by_site = defaultdict(list)
    for order in active_orders(session, plan.lineage_id, lock=True):
        if order.packs > order.picked_packs:
            by_site[order.site_id].append(order)
    preserved, voided = [], []
    for site, site_orders in by_site.items():
        budget = plan.allocation.get(site, 0)
        cumulative = 0
        for order in sorted(site_orders, key=lambda item: (item.packs - item.picked_packs, item.id)):
            remaining = order.packs - order.picked_packs
            if cumulative + remaining <= budget:
                cumulative += remaining
                preserved.append(order)
            else:
                order.status = OrderStatus.VOID
                order.voided_at = now
                order.void_effective_at = effective
                voided.append(order)
    for old_plan in session.scalars(select(TruckPlan).where(TruckPlan.lineage_id == plan.lineage_id,
                                                            TruckPlan.status == PlanStatus.SIGNED)):
        old_plan.status = PlanStatus.SUPERSEDED

    preserved_by_site = defaultdict(int)
    for order in preserved:
        preserved_by_site[order.site_id] += order.packs - order.picked_packs
    issued = []
    for site, packs in sorted(plan.allocation.items()):
        new_packs = packs - preserved_by_site.get(site, 0)
        if new_packs > 0:
            order = PickupOrder(lineage_id=plan.lineage_id, plan_id=plan.id, site_id=site, packs=new_packs,
                                picked_packs=0, status=OrderStatus.ACTIVE, created_at=now)
            session.add(order)
            session.flush()
            issued.append(order)
            record(session, 'order.issued', order.id, actor.id)
    plan.status = PlanStatus.SIGNED
    plan.signed_by = actor.id
    plan.signed_at = now
    plan.summary = {**plan.summary,
                    'preserved_order_ids': sorted(order.id for order in preserved),
                    'preserved_order_count': len(preserved),
                    'voided_order_ids': sorted(order.id for order in voided),
                    'issued_order_ids': sorted(order.id for order in issued)}
    for order in voided:
        record(session, 'order.voided', order.id, actor.id)
    record(session, 'plan.signed', plan.id, actor.id)
    session.commit()
    return plan_info(plan)
