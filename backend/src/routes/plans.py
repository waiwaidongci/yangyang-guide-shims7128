from fastapi import APIRouter, Query

from src.controllers.dependencies import Admin, Db, Writer
from src.schemas.plans import PlanCreate, PlanInfo
from src.services import plans

router = APIRouter(prefix='/plans')


@router.post('', response_model=PlanInfo, status_code=201)
def create(payload: PlanCreate, session: Db, actor: Writer):
    return plans.create_plan(session, payload, actor)


@router.get('', response_model=list[PlanInfo])
def list_all(session: Db, actor: Writer, dataset_id: int | None = Query(None, gt=0)):
    return plans.list_plans(session, dataset_id)


@router.get('/{plan_id}', response_model=PlanInfo)
def detail(plan_id: int, session: Db, actor: Writer):
    return plans.plan_info(plans.get_plan(session, plan_id))


@router.post('/{plan_id}/sign', response_model=PlanInfo)
def sign(plan_id: int, session: Db, actor: Admin):
    return plans.sign_plan(session, plan_id, actor)
