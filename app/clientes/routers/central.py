from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
import time
from datetime import timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import config
from ..central_store import (
    PagamentoCentral,
    PagamentoCentralRequest,
    agora,
    get_db,
)
from ..pagamento_linkssh import LinksshPaymentError, consultar_status, criar_pix
from ..schemas import (
    CentralAdminItemOut,
    CentralAdminReconcileIn,
    CentralPixCreateIn,
    CentralPixCreateOut,
    CentralPixStatusIn,
    CentralPixStatusOut,
)

router = APIRouter(prefix="/central/pagamentos", tags=["central-pagamentos"])
log = logging.getLogger(__name__)

# Valores fixos espelhando os planos ativos no LinkSSH (585/583/584).
VALOR_PREPARACAO = 100.0
VALOR_PARTE2_PRIMEIRA = 200.0
VALOR_PARTE2_RECOMPRA = 130.0

TERMINAIS = {"approved", "rejected", "cancelled", "refunded", "expired"}
# approved continua consultável para detectar estorno/cancelamento posterior.
SEM_CONSULTA = TERMINAIS - {"approved"}
STATUS_VALIDOS = TERMINAIS | {"pending", "in_process"}
ESPERA_CANCELAR_CRIANDO = config.LINKSSH_PAYMENT_TIMEOUT + 30.0

# Throttle em memória (fixed window) por processo; quotas por serial/IP usam o banco.
_throttle_lock = threading.Lock()
_throttle: dict[str, tuple[float, int]] = {}
# Serializa a aquisição do slot (active_key) entre threads do mesmo processo; entre
# processos o índice único de active_key continua sendo a barreira.
_criacao_lock = threading.Lock()


def _reset_throttle() -> None:
    with _throttle_lock:
        _throttle.clear()


def _permitir(chave: str, limite: int, janela: float) -> bool:
    if limite <= 0:
        return True
    instante = time.monotonic()
    with _throttle_lock:
        if len(_throttle) > 4096:
            for nome, (inicio, _) in list(_throttle.items()):
                if instante - inicio >= 3600.0:
                    _throttle.pop(nome, None)
        inicio, contagem = _throttle.get(chave, (instante, 0))
        if instante - inicio >= janela:
            inicio, contagem = instante, 0
        if contagem >= limite:
            _throttle[chave] = (inicio, contagem)
            return False
        _throttle[chave] = (inicio, contagem + 1)
        return True


def _ip_cliente(request: Request) -> str:
    peer = request.client.host if request.client else "desconhecido"
    if config.CENTRAL_TRUST_PROXY:
        confiaveis = config.CENTRAL_TRUSTED_PROXIES
        # Com allowlist de proxies, so confia no X-Forwarded-For quando a conexao chega
        # de um proxy listado; sem a lista vale a configuracao explicita (servico atras
        # de proxy que nao expoe porta direta).
        if not confiaveis or peer in confiaveis:
            encaminhado = request.headers.get("x-forwarded-for") or ""
            partes = [p.strip() for p in encaminhado.split(",") if p.strip()]
            if partes:
                # O proxy anexa o IP real ao fim; pegar o primeiro permitiria spoof.
                return partes[-1]
    return peer


def _hash_ip(ip: str) -> str:
    return hashlib.sha256(ip.encode("utf-8")).hexdigest()


def _checar_limites_criacao(db: Session, serial: str, ip_hash: str) -> None:
    # Quotas persistidas primeiro: um 429 por hora nao pode consumir a cota do minuto.
    desde = agora() - timedelta(hours=1)
    limite_serial = config.CENTRAL_THROTTLE_CRIAR_POR_SERIAL_HORA
    if limite_serial > 0:
        por_serial = db.scalar(
            select(func.count())
            .select_from(PagamentoCentral)
            .where(
                PagamentoCentral.serial == serial,
                PagamentoCentral.criado_em >= desde,
            )
        )
        if por_serial >= limite_serial:
            raise HTTPException(
                status_code=429,
                detail="Limite de cobranças para este aparelho; tente novamente mais tarde.",
                headers={"Retry-After": "3600"},
            )
    limite_ip = config.CENTRAL_THROTTLE_CRIAR_POR_IP_HORA
    if limite_ip > 0:
        por_ip = db.scalar(
            select(func.count())
            .select_from(PagamentoCentral)
            .where(
                PagamentoCentral.ip_hash == ip_hash,
                PagamentoCentral.criado_em >= desde,
            )
        )
        if por_ip >= limite_ip:
            raise HTTPException(
                status_code=429,
                detail="Limite de cobranças para este acesso; tente novamente mais tarde.",
                headers={"Retry-After": "3600"},
            )
    if not _permitir(
        f"criar-min:{ip_hash}",
        config.CENTRAL_THROTTLE_CRIAR_POR_IP_MIN,
        60.0,
    ):
        raise HTTPException(
            status_code=429,
            detail="Muitas tentativas de cobrança; aguarde um instante.",
            headers={"Retry-After": "60"},
        )


def _serial(valor: str) -> str:
    return "".join(valor.split()).upper()


def _igual(a: str, b: str) -> bool:
    try:
        return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
    except (AttributeError, UnicodeError):
        return False


def _active_key(serial: str, operacao: str) -> str:
    return f"{serial}:{operacao}"


def _cliente_hash(cliente: dict) -> str:
    dados = {
        chave: str(cliente.get(chave) or "").strip().lower()
        for chave in ("nome", "email", "telefone", "cpf")
    }
    bruto = json.dumps(dados, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(bruto).hexdigest()


def _resultado(pagamento: PagamentoCentral) -> CentralPixCreateOut:
    if not pagamento.payment_id:
        if pagamento.status == "criando":
            raise HTTPException(
                status_code=409,
                detail="Cobrança em criação; tente novamente em instantes.",
            )
        raise HTTPException(
            status_code=409,
            detail="Esta tentativa de cobrança precisa ser conciliada.",
        )
    return CentralPixCreateOut(
        request_id=pagamento.request_id,
        payment_id=pagamento.payment_id,
        serial=pagamento.serial,
        operacao=pagamento.operacao,
        plano_id=pagamento.plano_id,
        valor=pagamento.valor,
        status=pagamento.status,
        qr_code=pagamento.qr_code,
        qr_code_base64=pagamento.qr_code_base64,
        expiracao=pagamento.expiracao,
    )


def _plano(operacao: str, serial: str, db: Session) -> tuple[int, float]:
    if operacao == "preparacao":
        return config.CENTRAL_PLANO_PREPARACAO, VALOR_PREPARACAO
    if operacao == "parte2":
        anterior = db.scalar(
            select(PagamentoCentral.id).where(
                PagamentoCentral.serial == serial,
                PagamentoCentral.operacao == "parte2",
                PagamentoCentral.status == "approved",
            ).limit(1)
        )
        if anterior:
            return config.CENTRAL_PLANO_PARTE2_RECOMPRA, VALOR_PARTE2_RECOMPRA
        return config.CENTRAL_PLANO_PARTE2_PRIMEIRA, VALOR_PARTE2_PRIMEIRA
    raise HTTPException(status_code=422, detail="Operação de pagamento inválida.")


def _buscar_por_request(db: Session, request_id: str) -> PagamentoCentral | None:
    pagamento = db.scalar(
        select(PagamentoCentral).where(PagamentoCentral.request_id == request_id)
    )
    if pagamento:
        return pagamento
    alias = db.scalar(
        select(PagamentoCentralRequest).where(
            PagamentoCentralRequest.request_id == request_id
        )
    )
    if not alias:
        return None
    return db.get(PagamentoCentral, alias.pagamento_id)


def _registrar_alias(db: Session, request_id: str, pagamento: PagamentoCentral) -> None:
    if request_id == pagamento.request_id:
        return
    existente = db.scalar(
        select(PagamentoCentralRequest).where(
            PagamentoCentralRequest.request_id == request_id
        )
    )
    if existente:
        return
    db.add(PagamentoCentralRequest(request_id=request_id, pagamento_id=pagamento.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()


def _marcar_incerto(db: Session, pagamento_id: int) -> None:
    try:
        db.rollback()
        db.execute(
            update(PagamentoCentral)
            .where(
                PagamentoCentral.id == pagamento_id,
                PagamentoCentral.status == "criando",
            )
            .values(status="incerto", atualizado_em=agora())
        )
        db.commit()
    except Exception:
        log.exception("Falha ao marcar pagamento %s como incerto", pagamento_id)
        db.rollback()


def _admin_autorizado(x_admin_token: str | None = Header(default=None)) -> None:
    esperado = config.CENTRAL_ADMIN_TOKEN
    if not esperado:
        raise HTTPException(
            status_code=503, detail="Conciliação administrativa desabilitada."
        )
    if not x_admin_token or not _igual(x_admin_token, esperado):
        raise HTTPException(status_code=401, detail="Token administrativo inválido.")


def _item_admin(pagamento: PagamentoCentral) -> CentralAdminItemOut:
    return CentralAdminItemOut(
        request_id=pagamento.request_id,
        payment_id=pagamento.payment_id,
        serial=pagamento.serial,
        operacao=pagamento.operacao,
        plano_id=pagamento.plano_id,
        valor=pagamento.valor,
        status=pagamento.status,
        criado_em=pagamento.criado_em,
    )


@router.post("/pix", response_model=CentralPixCreateOut)
def criar_pix_central(
    payload: CentralPixCreateIn,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        request_id = str(UUID(payload.request_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="request_id precisa ser UUID.") from exc
    serial = _serial(payload.serial)
    if not serial:
        raise HTTPException(status_code=422, detail="Serial inválido.")
    cliente = payload.cliente.model_dump()
    cliente_hash = _cliente_hash(cliente)
    ip_hash = _hash_ip(_ip_cliente(request))

    with _criacao_lock:
        existente = _buscar_por_request(db, request_id)
        if existente:
            if not _igual(existente.serial, serial) or existente.operacao != payload.operacao:
                raise HTTPException(status_code=409, detail="request_id já usado para outra operação.")
            return _resultado(existente)

        chave_ativa = _active_key(serial, payload.operacao)
        ativo = db.scalar(
            select(PagamentoCentral).where(PagamentoCentral.active_key == chave_ativa)
        )
        if ativo:
            if ativo.status == "pending" and ativo.payment_id:
                if ativo.cliente_hash and ativo.cliente_hash != cliente_hash:
                    raise HTTPException(
                        status_code=409,
                        detail="Já existe cobrança pendente para este serial/operação com outro comprador; peça conciliação.",
                    )
                _registrar_alias(db, request_id, ativo)
                return _resultado(ativo)
            if ativo.status == "criando":
                raise HTTPException(
                    status_code=409,
                    detail="Cobrança em criação; tente novamente em instantes.",
                )
            raise HTTPException(
                status_code=409,
                detail="Já existe uma tentativa de cobrança para esta operação; consulte o mesmo PIX ou peça conciliação.",
            )

        _checar_limites_criacao(db, serial, ip_hash)
        plano_id, valor = _plano(payload.operacao, serial, db)
        pagamento = PagamentoCentral(
            request_id=request_id,
            active_key=chave_ativa,
            serial=serial,
            operacao=payload.operacao,
            plano_id=plano_id,
            valor=valor,
            status="criando",
            cliente_hash=cliente_hash,
            ip_hash=ip_hash,
        )
        db.add(pagamento)
        try:
            db.commit()
        except IntegrityError:
            # Outro processo venceu a corrida pelo request_id/active_key.
            db.rollback()
            existente = _buscar_por_request(db, request_id)
            if existente:
                if not _igual(existente.serial, serial) or existente.operacao != payload.operacao:
                    raise HTTPException(status_code=409, detail="request_id já usado para outra operação.")
                return _resultado(existente)
            ativo = db.scalar(
                select(PagamentoCentral).where(PagamentoCentral.active_key == chave_ativa)
            )
            if ativo and ativo.status == "pending" and ativo.payment_id:
                if ativo.cliente_hash and ativo.cliente_hash != cliente_hash:
                    raise HTTPException(
                        status_code=409,
                        detail="Já existe cobrança pendente para este serial/operação com outro comprador; peça conciliação.",
                    )
                _registrar_alias(db, request_id, ativo)
                return _resultado(ativo)
            if ativo and ativo.status == "criando":
                raise HTTPException(
                    status_code=409,
                    detail="Cobrança em criação; tente novamente em instantes.",
                )
            log.warning(
                "IntegrityError na criação sem linha visível ainda (request_id=%s, active_key=%s)",
                request_id,
                chave_ativa,
            )
            raise HTTPException(status_code=409, detail="Cobrança duplicada; consulte o estado antes de tentar de novo.")

        pagamento_id = pagamento.id
    try:
        # Reavalia o plano depois de adquirir o slot: uma aprovação concorrente da
        # primeira compra pode ter liberado o active_key e mudado o preço para R$130.
        plano_correto, valor_correto = _plano(payload.operacao, serial, db)
        if (plano_correto, valor_correto) != (plano_id, valor):
            corrigido = db.execute(
                update(PagamentoCentral)
                .where(
                    PagamentoCentral.id == pagamento_id,
                    PagamentoCentral.status == "criando",
                    PagamentoCentral.plano_id == plano_id,
                )
                .values(
                    plano_id=plano_correto,
                    valor=valor_correto,
                    atualizado_em=agora(),
                )
            )
            if corrigido.rowcount != 1:
                db.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Cobrança alterada durante a criação; consulte o estado antes de tentar de novo.",
                )
            db.commit()
            plano_id, valor = plano_correto, valor_correto
        else:
            db.commit()

        data = criar_pix(
            plano_id=plano_id,
            cliente=cliente,
            tipo="usuario",
            aceite_termos=True,
        )
        detalhe = data.get("data") or {}
        payment_id = str(detalhe.get("payment_id") or "")
        if not payment_id:
            raise LinksshPaymentError("Painel Linkssh não retornou payment_id.")
        gravado = db.execute(
            update(PagamentoCentral)
            .where(
                PagamentoCentral.id == pagamento_id,
                PagamentoCentral.status == "criando",
            )
            .values(
                payment_id=payment_id,
                status="pending",
                plano_id=plano_id,
                valor=valor,
                qr_code=detalhe.get("qr_code"),
                qr_code_base64=detalhe.get("qr_code_base64"),
                expiracao=(
                    detalhe.get("expiracao")
                    or detalhe.get("expiration")
                    or detalhe.get("date_of_expiration")
                ),
                atualizado_em=agora(),
            )
        )
        if gravado.rowcount != 1:
            db.rollback()
            log.error(
                "Cobrança %s saiu de criando durante chamada LinkSSH; payment_id=%s não vinculado (request_id=%s)",
                pagamento_id,
                payment_id,
                request_id,
            )
            raise HTTPException(
                status_code=409,
                detail="Cobrança foi cancelada ou alterada durante a criação; verifique no painel antes de tentar novamente.",
            )
        db.commit()
        db.expire_all()
        pagamento = db.get(PagamentoCentral, pagamento_id)
        if not pagamento:
            raise HTTPException(status_code=409, detail="Cobrança não encontrada após criação.")
        return _resultado(pagamento)
    except HTTPException:
        raise
    except LinksshPaymentError as exc:
        _marcar_incerto(db, pagamento_id)
        raise HTTPException(
            status_code=502,
            detail="Não foi possível confirmar a criação do PIX; não repita esta tentativa.",
        ) from exc
    except Exception as exc:
        log.exception(
            "Falha inesperada ao criar PIX request_id=%s pagamento_id=%s",
            request_id,
            pagamento_id,
        )
        _marcar_incerto(db, pagamento_id)
        raise HTTPException(
            status_code=502,
            detail="Não foi possível confirmar a criação do PIX; não repita esta tentativa.",
        ) from exc


@router.post("/pix/status", response_model=CentralPixStatusOut)
def status_pix_central(
    payload: CentralPixStatusIn,
    request: Request,
    db: Session = Depends(get_db),
):
    ip_hash = _hash_ip(_ip_cliente(request))
    if not _permitir(
        f"status-ip:{ip_hash}",
        config.CENTRAL_THROTTLE_STATUS_POR_IP_MIN,
        60.0,
    ):
        raise HTTPException(
            status_code=429,
            detail="Muitas consultas; aguarde um instante.",
            headers={"Retry-After": "60"},
        )
    serial = _serial(payload.serial)
    pagamento = db.scalar(
        select(PagamentoCentral).where(PagamentoCentral.payment_id == payload.payment_id)
    )
    if not pagamento or not _igual(pagamento.serial, serial):
        raise HTTPException(status_code=404, detail="Cobrança não encontrada para este aparelho.")
    if not _permitir(
        f"status-pag:{pagamento.id}",
        config.CENTRAL_THROTTLE_STATUS_POR_PAGAMENTO_MIN,
        60.0,
    ):
        raise HTTPException(
            status_code=429,
            detail="Muitas consultas para esta cobrança; aguarde um instante.",
            headers={"Retry-After": "60"},
        )

    pagamento_id = pagamento.id
    serial_db = pagamento.serial
    operacao = pagamento.operacao
    status_atual = pagamento.status

    if status_atual not in SEM_CONSULTA:
        # Libera a conexão/transação de leitura antes da chamada externa.
        db.rollback()
        status_confirmado = status_atual
        try:
            data = consultar_status(payment_id=payload.payment_id)
            status = str(data.get("status") or "unknown").lower()
            if status not in STATUS_VALIDOS:
                raise HTTPException(
                    status_code=502,
                    detail="Painel Linkssh retornou status não reconhecido.",
                )
            if status_atual == "approved":
                # Após aprovar, só estorno/cancelamento revoga; pending/expired/rejected
                # atrasados do provedor não rebaixam a autorização já concedida.
                if status in {"refunded", "cancelled"}:
                    db.execute(
                        update(PagamentoCentral)
                        .where(
                            PagamentoCentral.id == pagamento_id,
                            PagamentoCentral.status == "approved",
                        )
                        .values(status=status, active_key=None, atualizado_em=agora())
                    )
                    db.commit()
            else:
                valores = {"status": status, "atualizado_em": agora()}
                if status in TERMINAIS:
                    valores["active_key"] = None
                # Transição condicional: estado terminal nunca regride.
                db.execute(
                    update(PagamentoCentral)
                    .where(
                        PagamentoCentral.id == pagamento_id,
                        PagamentoCentral.status.notin_(TERMINAIS),
                    )
                    .values(**valores)
                )
                db.commit()
        except LinksshPaymentError as exc:
            if status_atual != "approved":
                raise HTTPException(
                    status_code=502, detail="Falha ao consultar o pagamento."
                ) from exc
            log.warning(
                "Falha transitória ao reconferir status de pagamento já aprovado (%s)",
                payload.payment_id,
            )
        db.expire_all()
        pagamento = db.get(PagamentoCentral, pagamento_id)
        if not pagamento:
            raise HTTPException(status_code=404, detail="Cobrança não encontrada para este aparelho.")
        status_atual = pagamento.status

    return CentralPixStatusOut(
        payment_id=payload.payment_id,
        serial=serial_db,
        operacao=operacao,
        status=status_atual,
        autorizado=status_atual == "approved",
    )


@router.get("/admin/pendentes", response_model=list[CentralAdminItemOut])
def listar_pendentes_admin(
    _: None = Depends(_admin_autorizado),
    db: Session = Depends(get_db),
):
    linhas = db.scalars(
        select(PagamentoCentral)
        .where(PagamentoCentral.status.notin_(TERMINAIS))
        .order_by(PagamentoCentral.id)
    ).all()
    return [_item_admin(linha) for linha in linhas]


@router.post("/admin/reconciliar", response_model=CentralAdminItemOut)
def reconciliar_admin(
    payload: CentralAdminReconcileIn,
    _: None = Depends(_admin_autorizado),
    db: Session = Depends(get_db),
):
    pagamento = _buscar_por_request(db, payload.request_id)
    if not pagamento:
        raise HTTPException(status_code=404, detail="Tentativa de cobrança não encontrada.")

    informado = (payload.payment_id or "").strip()
    if pagamento.payment_id and informado and informado != pagamento.payment_id:
        raise HTTPException(
            status_code=409,
            detail="payment_id divergente do PIX já vinculado a esta cobrança.",
        )
    if pagamento.status == "approved" and payload.acao == "concluir":
        return _item_admin(pagamento)
    if pagamento.status in TERMINAIS:
        raise HTTPException(status_code=409, detail="Cobrança já está em estado terminal.")

    novo_status = "approved" if payload.acao == "concluir" else "cancelled"
    novo_payment_id = pagamento.payment_id
    if payload.acao == "concluir":
        novo_payment_id = pagamento.payment_id or informado
        if not novo_payment_id:
            raise HTTPException(
                status_code=422,
                detail="Informe payment_id para concluir uma tentativa sem PIX registrado.",
            )
    elif pagamento.status == "criando" and pagamento.criado_em is not None:
        criado = pagamento.criado_em
        if criado.tzinfo is None:
            criado = criado.replace(tzinfo=timezone.utc)
        if (agora() - criado).total_seconds() < ESPERA_CANCELAR_CRIANDO:
            raise HTTPException(
                status_code=409,
                detail="Cobrança ainda em criação; aguarde antes de cancelar.",
            )

    valores = {
        "status": novo_status,
        "active_key": None,
        "atualizado_em": agora(),
    }
    if novo_payment_id and novo_payment_id != pagamento.payment_id:
        valores["payment_id"] = novo_payment_id
    try:
        alterado = db.execute(
            update(PagamentoCentral)
            .where(
                PagamentoCentral.id == pagamento.id,
                PagamentoCentral.status == pagamento.status,
            )
            .values(**valores)
        )
        if alterado.rowcount != 1:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Estado da cobrança mudou durante a conciliação; tente novamente.",
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="payment_id já vinculado a outra cobrança."
        ) from exc
    db.expire_all()
    pagamento = db.get(PagamentoCentral, pagamento.id)
    if not pagamento:
        raise HTTPException(status_code=404, detail="Tentativa de cobrança não encontrada.")
    return _item_admin(pagamento)
