"""Genuine backend ADMIN authorization for all operational information."""
from __future__ import annotations
from fastapi import APIRouter, Depends
from src.api.auth import Principal, verify_admin_access
from src.api.state import get_app_state
from src.api.execution import bounded
from src.api.operations import monitor
router = APIRouter(prefix='/admin/operations', tags=['Admin - Operations'], dependencies=[Depends(verify_admin_access)])

@router.get('')
@bounded('evaluation')
def operations_snapshot(state=Depends(get_app_state), principal: Principal=Depends(verify_admin_access)) -> dict:
    return monitor(state).snapshot(state,principal.user_id)

@router.post('/check')
@bounded('evaluation')
def check_operations(state=Depends(get_app_state), principal: Principal=Depends(verify_admin_access)) -> dict:
    monitor(state).check_external(state)
    return monitor(state).snapshot(state,principal.user_id)
