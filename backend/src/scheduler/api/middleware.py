"""Request ID, timing and structured access logging middleware."""

from __future__ import annotations

import json
import logging
import time
from datetime import timedelta
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from scheduler.clock import now
from scheduler.db import SessionLocal
from scheduler.models import IdempotencyKey

logger = logging.getLogger("scheduler.api.access")
REQUEST_ID_HEADER = "X-Request-Id"
IDEMPOTENCY_HEADER = "Idempotency-Key"
IDEMPOTENCY_RETENTION = timedelta(hours=48)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Echo or generate a request ID and log one structured line per response."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid4().hex
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.error(
                json.dumps(
                    {
                        "ts": now().isoformat(),
                        "level": "error",
                        "logger": logger.name,
                        "msg": "request failed before a response",
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "duration_ms": duration_ms,
                        "error_type": type(exc).__name__,
                    },
                    separators=(",", ":"),
                )
            )
            raise
        response.headers[REQUEST_ID_HEADER] = request_id
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.info(
            json.dumps(
                {
                    "ts": now().isoformat(),
                    "level": "info",
                    "logger": logger.name,
                    "msg": "request completed",
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                },
                separators=(",", ":"),
            )
        )
        return response


class IdempotencyMiddleware(BaseHTTPMiddleware):
    """Commit request writes with replay records for keyed mutations."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        session = SessionLocal()
        request.state.db_session = session
        key = request.headers.get(IDEMPOTENCY_HEADER)
        mutating = request.method in {"POST", "PATCH", "DELETE"}
        if key is not None and mutating and not key.strip():
            session.close()
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "code": "INVALID_IDEMPOTENCY_KEY",
                        "message": "Idempotency-Key must not be empty.",
                        "details": {},
                    }
                },
            )

        try:
            nested = None
            if key is not None and mutating:
                key = key.strip()
                # Keep concurrent requests with one key serialized until the first response
                # and its side effects have committed.
                session.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                    {"key": key},
                )
                cached = session.scalar(
                    select(IdempotencyKey).where(IdempotencyKey.key == key).with_for_update()
                )
                if cached is not None:
                    if cached.created_at < now() - IDEMPOTENCY_RETENTION:
                        session.delete(cached)
                        session.flush()
                    elif cached.method != request.method or cached.path != request.url.path:
                        session.rollback()
                        return JSONResponse(
                            status_code=409,
                            content={
                                "error": {
                                    "code": "IDEMPOTENCY_KEY_REUSED",
                                    "message": "This key was already used for another request.",
                                    "details": {},
                                }
                            },
                        )
                    else:
                        cached_response = JSONResponse(
                            status_code=cached.status_code,
                            content=cached.response_body,
                        )
                        session.rollback()
                        return cached_response

                # Keep the advisory lock in the outer transaction while route writes can be
                # rolled back independently for a cacheable 4xx response.
                nested = session.begin_nested()

            response = await call_next(request)
            body_iterator = getattr(response, "body_iterator", None)
            if body_iterator is None:
                body = getattr(response, "body", b"")
            else:
                body = b"".join([part async for part in body_iterator])
            replay_response = Response(
                content=body,
                status_code=response.status_code,
                background=response.background,
            )
            replay_response.raw_headers = list(response.raw_headers)

            if response.status_code >= 500:
                session.rollback()
            elif response.status_code >= 400:
                if nested is not None:
                    nested.rollback()
                else:
                    session.rollback()
                if key is not None and mutating:
                    payload = json.loads(body) if body else {}
                    if not isinstance(payload, dict):
                        payload = {"data": payload}
                    session.add(
                        IdempotencyKey(
                            key=key,
                            method=request.method,
                            path=request.url.path,
                            status_code=response.status_code,
                            response_body=payload,
                        )
                    )
                    session.commit()
            elif key is not None and mutating:
                payload = json.loads(body) if body else {}
                if not isinstance(payload, dict):
                    payload = {"data": payload}
                if nested is not None:
                    nested.commit()
                session.add(
                    IdempotencyKey(
                        key=key,
                        method=request.method,
                        path=request.url.path,
                        status_code=response.status_code,
                        response_body=payload,
                    )
                )
                session.commit()
            else:
                session.commit()
            return replay_response
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
