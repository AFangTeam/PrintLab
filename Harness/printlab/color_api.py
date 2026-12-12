"""Local workbench controls for color design only."""
from fastapi import APIRouter, HTTPException, Request
from . import colors, core
from .prepared_api import _session

router = APIRouter(prefix='/api/projects/{pid}/colors')


@router.get('')
def read(pid: str):
    return colors.get(pid)


@router.get('/token')
def token(pid: str):
    state = colors.get(pid, with_palette=False)
    return {'token': state['token']}


@router.post('')
def write(pid: str, request: Request, body: dict):
    _session(request, write=True)
    try:
        return colors.edit(pid, body, actor='studio')
    except colors.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except core.WorkflowError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get('/check/{job_id}')
def check_slice(pid: str, job_id: str):
    from . import color_check
    return color_check.check(pid, job_id)
