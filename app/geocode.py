"""Geocodificação reversa via LocationIQ, com a chave guardada só no servidor."""
from __future__ import annotations

import logging
import os

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

from app.security import InMemoryRateLimiter

log = logging.getLogger("junior-whatsapp-ai")
router = APIRouter(prefix="/api/geocode", tags=["geocode"])

PROVIDER_URL = os.getenv("GEOCODE_URL", "https://us1.locationiq.com/v1/reverse")
limiter = InMemoryRateLimiter(
    int(os.getenv("GEOCODE_RATE_LIMIT", "30")),
    int(os.getenv("GEOCODE_RATE_WINDOW", "60")),
)


@router.get("/reverse")
async def reverse(
    request: Request,
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
):
    key = os.getenv("LOCATIONIQ_API_KEY", "")
    if not key:
        raise HTTPException(status_code=503, detail="Geocodificação não configurada")
    if not limiter.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(status_code=429, detail="Muitas consultas; aguarde um instante")
    params = {"key": key, "lat": lat, "lon": lon, "format": "json", "accept-language": "pt-BR"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0)) as client:
            resp = await client.get(PROVIDER_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        # Não registra a URL: ela contém a chave.
        log.exception("Falha na geocodificação reversa")
        raise HTTPException(status_code=502, detail="Serviço de endereço indisponível")
    return {"endereco": data.get("display_name")}
