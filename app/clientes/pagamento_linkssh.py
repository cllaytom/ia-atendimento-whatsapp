from __future__ import annotations

from typing import Any

import httpx

from . import config


class LinksshPaymentError(RuntimeError):
    pass


def _post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        response = httpx.post(
            f"{config.LINKSSH_PAYMENT_BASE_URL}/{path}",
            json=payload,
            timeout=config.LINKSSH_PAYMENT_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise LinksshPaymentError("Falha ao comunicar com o Painel Linkssh.") from exc

    if not isinstance(data, dict):
        raise LinksshPaymentError("Resposta invalida do Painel Linkssh.")
    return data


def criar_pix(
    *,
    plano_id: int,
    cliente: dict[str, str],
    tipo: str = "usuario",
    tipo_protocolo: str | None = None,
    cupom: str = "",
    aceite_termos: bool = True,
    byid: str | None = None,
    ref_code: str | None = None,
    device_id: str | None = None,
) -> dict[str, Any]:
    byid = (byid or config.LINKSSH_PAYMENT_BYID).strip()
    ref_code = (ref_code or config.LINKSSH_PAYMENT_REF).strip()
    if not byid or not ref_code:
        raise LinksshPaymentError(
            "Configure LINKSSH_PAYMENT_BYID e LINKSSH_PAYMENT_REF no .env."
        )

    data = _post(
        "processar_pagamento_publico.php",
        {
            "plano_id": plano_id,
            "byid": byid,
            "ref_code": ref_code,
            "gateway": "mercadopago",
            "tipo": tipo,
            "tipo_protocolo": tipo_protocolo if tipo == "usuario" else None,
            "aceite_termos": 1 if aceite_termos else 0,
            "cupom": cupom,
            "cliente": {
                "nome": cliente["nome"].strip(),
                "email": cliente["email"].strip(),
                "telefone": cliente.get("telefone", "").strip(),
                "cpf": cliente.get("cpf", "").strip(),
            },
            "device_id": device_id,
        },
    )
    if not data.get("success"):
        raise LinksshPaymentError(str(data.get("error") or "Pagamento recusado."))
    return data


def consultar_status(*, payment_id: str, byid: str | None = None) -> dict[str, Any]:
    byid = (byid or config.LINKSSH_PAYMENT_BYID).strip()
    if not byid:
        raise LinksshPaymentError("Configure LINKSSH_PAYMENT_BYID no .env.")
    return _post(
        "verificar_status_pagamento.php",
        {"payment_id": payment_id, "byid": byid},
    )
