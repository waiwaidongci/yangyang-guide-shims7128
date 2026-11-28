from fastapi import APIRouter

from src.controllers.dependencies import Db, Writer
from src.schemas.plans import PickupCreate, PickupResult
from src.services import pickups

router = APIRouter(prefix='/orders')


@router.post('/{order_id}/pickups', response_model=PickupResult, status_code=201)
def pickup(order_id: int, payload: PickupCreate, session: Db, actor: Writer):
    return pickups.record_pickup(session, order_id, payload, actor)
