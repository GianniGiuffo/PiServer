"""Small extension loaded by uvicorn alongside the stock downloader (2.10.1).

Only the authenticated technical account may delegate a request. The downloader
continues to own track resolution, deduplication, subscribers and job approval.
"""
from contextvars import ContextVar
from functools import wraps
import os
import sqlite3

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.main import app
from app.jobs import job_manager
from app.auth import models
from app.auth.deps import current_user, require
from app.auth.jellyfin import is_administrator
from app.auth.permissions import Permission
from app.auth.users_router import _service_client
from app.requests import service, resolver, models as requests_db
from app.requests.router import CreateRequest


# The stock request resolver prepares a callable which creates the job later.
# Carry its immutable requester through that call, including concurrent orders.
_request_owner = ContextVar("seerr_request_owner", default=None)


def owner_aware_resolver(resolve_request):
    @wraps(resolve_request)
    def resolve_with_owner(request):
        result = resolve_request(request)
        submit = result.submit

        def submit_owned():
            token = _request_owner.set(request.requested_by)
            try:
                return submit()
            finally:
                _request_owner.reset(token)

        return resolver.Resolution(available=result.available, submit=submit_owned)
    return resolve_with_owner


def owner_aware_job(make_job):
    @wraps(make_job)
    def create(*args, **kwargs):
        owner = _request_owner.get()
        if owner is not None and kwargs.get("user_id") is None:
            kwargs["user_id"] = owner
        return make_job(*args, **kwargs)
    return create


resolver.resolve = owner_aware_resolver(resolver.resolve)
job_manager._make_job = owner_aware_job(job_manager._make_job)


class Owner(BaseModel):
    jellyfin_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class Order(Owner):
    item: CreateRequest


def technical(request: Request, _=Depends(require(Permission.MANAGE_REQUESTS))):
    user = current_user(request)
    if (user.id != int(os.environ["SEERR_SERVICE_ACCOUNT_ID"]) or
            user.username != "SeerrBridge" or not user.enabled):
        raise HTTPException(403)


def resolve(owner, request):
    uid = owner.jellyfin_id
    jf = next((u for u in _service_client(request).users()
               if u["Id"].replace("-", "").lower() == uid), None)
    if not jf or jf.get("Policy", {}).get("IsDisabled") or not jf.get("Name"):
        raise HTTPException(403)
    account = models.get_user_by_jellyfin_id(jf["Id"])
    if account is None:
        try:
            account = models.create_user(jf["Id"], jf["Name"], int(Permission.REQUEST),
                                         is_jellyfin_admin=is_administrator(jf))
        except sqlite3.IntegrityError:
            account = models.get_user_by_jellyfin_id(jf["Id"])
    if (not account or not account.enabled or account.username == "SeerrBridge"
            or not account.permissions & Permission.REQUEST):
        raise HTTPException(403)
    return account


@app.post("/api/seerr/account", dependencies=[Depends(technical)], include_in_schema=False)
def account(owner: Owner, request: Request):
    user = resolve(owner, request)
    return {"id": user.id, "name": user.username}


@app.post("/api/seerr/order", dependencies=[Depends(technical)], include_in_schema=False)
def order(order: Order, request: Request):
    body = order.item
    if (body.source != "streamingcommunity" or body.media_type not in ("film", "episode")
            or not body.external_id.isdigit() or body.audio_languages != ["ita"]
            or body.subtitle_languages != ["eng", "ita"] or
            (body.media_type == "episode" and (body.season is None or
             not (body.episode_number or "").isdigit() or not body.slug))):
        raise HTTPException(400)
    user = resolve(order, request)
    fields = body.model_dump()
    draft = requests_db.Request(id=0, content_key="", **fields, available_snapshot=None,
        status=requests_db.PENDING, problem=None, denial_reason=None, requested_by=user.id,
        decided_by=None, decided_at=None, job_id=None, output_path=None,
        created_at="", updated_at="")
    try:
        tracks = resolver.available_tracks(draft)
    except resolver.ResolutionError:
        raise HTTPException(502)
    if tracks.get("audio") and "ita" not in {str(x).lower() for x in tracks["audio"]}:
        raise HTTPException(400)
    row, created = service.create_request(requested_by=user.id, available_snapshot=tracks, **fields)
    return {"id": row.id, "created": created, "owner": user.id}
