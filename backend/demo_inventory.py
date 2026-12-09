from fastapi import APIRouter, HTTPException, Request

from accounts import AccountRoute, current_account
from reservations import DayCapacity

router = APIRouter(prefix="/auth/demo-reservations", tags=["demo inventory"], route_class=AccountRoute)


@router.get("")
def inventory(request: Request) -> list[DayCapacity]:
    if current_account(request) is None:
        raise HTTPException(status_code=401, detail="Sign in to view demo inventory.")
    return request.app.state.reservations.inventory()


@router.post("/reset")
def reset_inventory(request: Request) -> list[DayCapacity]:
    if current_account(request) is None:
        raise HTTPException(status_code=401, detail="Sign in to reset demo inventory.")
    return request.app.state.reservations.reset()
