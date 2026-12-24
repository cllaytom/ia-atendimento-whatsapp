from __future__ import annotations

import threading
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text, update
from sqlalchemy.orm import sessionmaker

from app.clientes.central_store import (
    Base,
    PagamentoCentral,
    get_db,
    migrar_schema,
)
from app.clientes.routers import central


def _app(tmp_path):
    central._reset_throttle()
    engine = create_engine(
        f"sqlite:///{tmp_path / 'central.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    fabrica = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def banco():
        with fabrica() as db:
            yield db

    app = FastAPI()
    app.include_router(central.router)
    app.dependency_overrides[get_db] = banco
    return TestClient(app), fabrica


def _payload(request_id, operation="parte2"):
    return {
        "request_id": request_id,
        "serial": "zf523n3m77",
        "operacao": operation,
        "cliente": {
            "nome": "Comprador de teste",
            "email": "teste@example.invalid",
            "telefone": "",
            "cpf": "",
        },
    }


def test_cria_pix_parte2_primeira_compra_sem_assinatura(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    chamadas = []
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: (
            chamadas.append(kw)
            or {"success": True, "data": {"payment_id": "pay-1", "qr_code": "pix-copy"}}
        ),
    )
    response = app.post(
        "/central/pagamentos/pix",
        json=_payload("c1c03d69-8e18-4ad3-95b4-d463c763821e"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["plano_id"] == central.config.CENTRAL_PLANO_PARTE2_PRIMEIRA
    assert response.json()["valor"] == 200.0
    assert response.json()["qr_code"] == "pix-copy"
    assert len(chamadas) == 1
    with fabrica() as db:
        registro = db.scalar(select(PagamentoCentral))
        assert (registro.serial, registro.operacao, registro.status) == ("ZF523N3M77", "parte2", "pending")
        assert db.scalar(select(PagamentoCentral.payment_id)) == "pay-1"


def test_request_id_repetido_reutiliza_pix_sem_nova_cobranca(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    chamadas = []
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: (
            chamadas.append(kw)
            or {"success": True, "data": {"payment_id": "pay-idempotent", "qr_code": "pix-copy"}}
        ),
    )
    payload = _payload("e507a436-dcc7-44d5-ad8a-f9f7fc16b6ac", "preparacao")
    first = app.post("/central/pagamentos/pix", json=payload)
    second = app.post("/central/pagamentos/pix", json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert len(chamadas) == 1


def test_request_id_novo_reutiliza_pix_pendente_da_mesma_operacao(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    chamadas = []
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: (
            chamadas.append(kw)
            or {"success": True, "data": {"payment_id": "pay-one-open", "qr_code": "pix-copy"}}
        ),
    )
    first = app.post(
        "/central/pagamentos/pix",
        json=_payload("52195368-8f3a-4f51-a8bb-a87a3f584408"),
    )
    second = app.post(
        "/central/pagamentos/pix",
        json=_payload("a9d2c248-cc25-4c8c-b625-a2f2f3a3f123"),
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["payment_id"] == second.json()["payment_id"] == "pay-one-open"
    assert len(chamadas) == 1


def test_status_aprovado_autoriza_so_serial_e_operacao_vinculados(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: {"success": True, "data": {"payment_id": "pay-approved"}},
    )
    monkeypatch.setattr(central, "consultar_status", lambda **kw: {"status": "approved"})
    created = app.post(
        "/central/pagamentos/pix",
        json=_payload("f1126feb-19e9-45d7-b523-636922d0cc28", "preparacao"),
    )
    assert created.status_code == 200, created.text

    wrong_serial = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-approved", "serial": "outro-aparelho"},
    )
    assert wrong_serial.status_code == 404
    approved = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-approved", "serial": "ZF523N3M77"},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json() == {
        "payment_id": "pay-approved",
        "serial": "ZF523N3M77",
        "operacao": "preparacao",
        "status": "approved",
        "autorizado": True,
    }
    with fabrica() as db:
        assert db.scalar(select(PagamentoCentral)).status == "approved"


def test_recompra_parte2_usa_plano_130_apos_aprovacao(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: {"success": True, "data": {"payment_id": f"pay-{kw['plano_id']}"}},
    )
    first = app.post(
        "/central/pagamentos/pix",
        json=_payload("161f1373-4a9d-4774-8f2b-4bb87d137780"),
    )
    assert first.status_code == 200
    monkeypatch.setattr(central, "consultar_status", lambda **kw: {"status": "approved"})
    approved = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": first.json()["payment_id"], "serial": "ZF523N3M77"},
    )
    assert approved.json()["autorizado"] is True
    second = app.post(
        "/central/pagamentos/pix",
        json=_payload("a5f5a5bf-1af6-46e5-bd02-63a5cc27f93a"),
    )
    assert second.status_code == 200, second.text
    assert second.json()["plano_id"] == central.config.CENTRAL_PLANO_PARTE2_RECOMPRA
    assert second.json()["valor"] == 130.0


def test_falha_ambigua_nao_repete_criacao_com_mesmo_request_id(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    calls = []

    def erro(**_kwargs):
        calls.append(True)
        raise central.LinksshPaymentError("timeout simulado")

    monkeypatch.setattr(central, "criar_pix", erro)
    payload = _payload("a6db23c3-d76f-4563-9241-e3239b1596ae")
    assert app.post("/central/pagamentos/pix", json=payload).status_code == 502
    repeat = app.post("/central/pagamentos/pix", json=payload)
    assert repeat.status_code == 409
    assert len(calls) == 1


def test_request_id_invalido_nao_chama_linkssh(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: (_ for _ in ()).throw(AssertionError("não deveria chamar")),
    )
    response = app.post("/central/pagamentos/pix", json=_payload("nao-e-uuid"))
    assert response.status_code == 422


def test_criacao_nao_envia_assinatura_id_ao_linkssh(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    chamadas = []
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: (
            chamadas.append(kw)
            or {"success": True, "data": {"payment_id": "pay-no-sub"}}
        ),
    )
    response = app.post(
        "/central/pagamentos/pix",
        json=_payload("8d8c8e1a-15d0-4a44-b522-b194c31f3ef8", "preparacao"),
    )
    assert response.status_code == 200
    assert "assinatura_id" not in chamadas[0]


def test_poll_concorrente_nao_rebaixa_approved(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: {"success": True, "data": {"payment_id": "pay-race"}},
    )
    created = app.post(
        "/central/pagamentos/pix",
        json=_payload("5e45d79e-a92c-4d44-850e-f8a6f8b0e2e3"),
    )
    assert created.status_code == 200

    def outro_poll_aprova(**_kw):
        with fabrica() as db:
            db.execute(
                update(PagamentoCentral)
                .where(PagamentoCentral.payment_id == "pay-race")
                .values(status="approved", active_key=None)
            )
            db.commit()
        return {"status": "pending"}

    monkeypatch.setattr(central, "consultar_status", outro_poll_aprova)
    status = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-race", "serial": "ZF523N3M77"},
    )
    assert status.status_code == 200, status.text
    assert status.json()["status"] == "approved"
    assert status.json()["autorizado"] is True
    with fabrica() as db:
        assert db.scalar(select(PagamentoCentral)).status == "approved"


def test_expired_e_terminal_nao_volta_para_pending(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: {"success": True, "data": {"payment_id": "pay-exp"}},
    )
    created = app.post(
        "/central/pagamentos/pix",
        json=_payload("4af4da8f-5ee5-4467-9bc4-c7d2e79a1f5a", "preparacao"),
    )
    assert created.status_code == 200
    monkeypatch.setattr(central, "consultar_status", lambda **_kw: {"status": "expired"})
    first = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-exp", "serial": "ZF523N3M77"},
    )
    assert first.json()["status"] == "expired"
    assert first.json()["autorizado"] is False
    with fabrica() as db:
        row = db.scalar(select(PagamentoCentral))
        assert row.status == "expired"
        assert row.active_key is None

    monkeypatch.setattr(
        central,
        "consultar_status",
        lambda **_kw: (_ for _ in ()).throw(AssertionError("não deveria consultar status terminal")),
    )
    second = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-exp", "serial": "ZF523N3M77"},
    )
    assert second.status_code == 200
    assert second.json()["status"] == "expired"
    assert second.json()["autorizado"] is False


def test_excecao_inesperada_marca_incerto_e_bloqueia_slot(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    payload = _payload("3ab2d69f-99d6-47a5-a52f-0d8e42f0e6e7")
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    response = app.post("/central/pagamentos/pix", json=payload)
    assert response.status_code == 502
    with fabrica() as db:
        row = db.scalar(select(PagamentoCentral))
        assert row.status == "incerto"
        assert row.active_key == "ZF523N3M77:parte2"
    outage = app.post(
        "/central/pagamentos/pix",
        json=_payload("5e8f7f2a-4d0e-4ba7-9c27-3f2e1d0c9b11"),
    )
    assert outage.status_code == 409


def test_admin_reconciliacao(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_ADMIN_TOKEN", "")
    assert app.get("/central/pagamentos/admin/pendentes").status_code == 503
    assert app.post(
        "/central/pagamentos/admin/reconciliar",
        json={"request_id": "1017e0a5-7f87-4b9a-8dac-76a7b08b1a3c", "acao": "cancelar"},
    ).status_code == 503

    monkeypatch.setattr(central.config, "CENTRAL_ADMIN_TOKEN", "token-teste")
    payload = _payload("9c0dd40e-4dae-4b5a-9e5d-73bf3a5eb1aa")
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: (_ for _ in ()).throw(central.LinksshPaymentError("timeout")),
    )
    assert app.post("/central/pagamentos/pix", json=payload).status_code == 502

    headers = {"X-Admin-Token": "token-teste"}
    assert app.get(
        "/central/pagamentos/admin/pendentes",
        headers={"X-Admin-Token": "errado"},
    ).status_code == 401
    lista = app.get("/central/pagamentos/admin/pendentes", headers=headers)
    assert lista.status_code == 200
    assert lista.json()[0]["status"] == "incerto"
    assert lista.json()[0]["request_id"] == payload["request_id"]

    cancel = app.post(
        "/central/pagamentos/admin/reconciliar",
        headers=headers,
        json={"request_id": payload["request_id"], "acao": "cancelar"},
    )
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"
    with fabrica() as db:
        row = db.scalar(select(PagamentoCentral))
        assert row.active_key is None

    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: {"success": True, "data": {"payment_id": f"pay-{kw['plano_id']}"}},
    )
    novo = app.post(
        "/central/pagamentos/pix",
        json=_payload("cd33804c-9715-44d4-b88b-9ed1e11b8a71"),
    )
    assert novo.status_code == 200
    assert novo.json()["plano_id"] == central.config.CENTRAL_PLANO_PARTE2_PRIMEIRA


def test_admin_concluir_libera_recompra_e_aprova_offline(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_ADMIN_TOKEN", "token-teste")
    headers = {"X-Admin-Token": "token-teste"}
    payload = _payload("6e9f8cc4-c3bd-4d8b-a91b-83f1aac4e2d7")
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: (_ for _ in ()).throw(central.LinksshPaymentError("timeout")),
    )
    assert app.post("/central/pagamentos/pix", json=payload).status_code == 502
    sem_payment = app.post(
        "/central/pagamentos/admin/reconciliar",
        headers=headers,
        json={"request_id": payload["request_id"], "acao": "concluir"},
    )
    assert sem_payment.status_code == 422

    concluido = app.post(
        "/central/pagamentos/admin/reconciliar",
        headers=headers,
        json={
            "request_id": payload["request_id"],
            "acao": "concluir",
            "payment_id": "pay-manual-1",
        },
    )
    assert concluido.status_code == 200, concluido.text
    assert concluido.json()["status"] == "approved"

    monkeypatch.setattr(
        central,
        "consultar_status",
        lambda **_kw: {"status": "pending"},
    )
    status = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-manual-1", "serial": "ZF523N3M77"},
    )
    assert status.status_code == 200
    assert status.json()["status"] == "approved"
    assert status.json()["autorizado"] is True

    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: {"success": True, "data": {"payment_id": f"pay-{kw['plano_id']}"}},
    )
    nova = app.post(
        "/central/pagamentos/pix",
        json=_payload("1a470d0a-2fe0-44d4-9b4a-81b7f4e5d0b2"),
    )
    assert nova.status_code == 200, nova.text
    assert nova.json()["plano_id"] == central.config.CENTRAL_PLANO_PARTE2_RECOMPRA
    assert nova.json()["valor"] == 130.0


def test_creating_duplicado_retorna_em_criacao(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    with fabrica() as db:
        db.add(
            PagamentoCentral(
                request_id="d99b34a1-2e2e-4b5e-9e6c-8c4ffc45bf64",
                active_key="ZF523N3M77:parte2",
                serial="ZF523N3M77",
                operacao="parte2",
                plano_id=central.config.CENTRAL_PLANO_PARTE2_PRIMEIRA,
                valor=200.0,
                status="criando",
            )
        )
        db.commit()
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: (_ for _ in ()).throw(AssertionError("não deveria chamar")),
    )
    response = app.post(
        "/central/pagamentos/pix",
        json=_payload("3f8d5a10-8dc5-4be9-a7c3-c1f8ad99b1f6"),
    )
    assert response.status_code == 409
    assert "criação" in response.json()["detail"]


def test_estorno_apos_aprovacao_revoga_e_remove_desconto(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    novo_id = {"n": 0}

    def cria(**kw):
        novo_id["n"] += 1
        return {"success": True, "data": {"payment_id": f"pay-{kw['plano_id']}-{novo_id['n']}"}}

    monkeypatch.setattr(central, "criar_pix", cria)
    created = app.post(
        "/central/pagamentos/pix",
        json=_payload("2f0d4b1a-1be4-4c78-87b6-1a9f2aaff101"),
    )
    assert created.status_code == 200
    monkeypatch.setattr(central, "consultar_status", lambda **_kw: {"status": "approved"})
    approved = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": created.json()["payment_id"], "serial": "ZF523N3M77"},
    )
    assert approved.json()["autorizado"] is True

    monkeypatch.setattr(central, "consultar_status", lambda **_kw: {"status": "refunded"})
    refunded = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": created.json()["payment_id"], "serial": "ZF523N3M77"},
    )
    assert refunded.status_code == 200
    assert refunded.json()["status"] == "refunded"
    assert refunded.json()["autorizado"] is False

    monkeypatch.setattr(
        central,
        "consultar_status",
        lambda **_kw: (_ for _ in ()).throw(AssertionError("refunded é terminal")),
    )
    again = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": created.json()["payment_id"], "serial": "ZF523N3M77"},
    )
    assert again.json()["status"] == "refunded"

    nova = app.post(
        "/central/pagamentos/pix",
        json=_payload("e5d9e95c-a7e8-4ad5-9a40-b9e6a0a0d102"),
    )
    assert nova.status_code == 200, nova.text
    assert nova.json()["plano_id"] == central.config.CENTRAL_PLANO_PARTE2_PRIMEIRA
    assert nova.json()["valor"] == 200.0


def test_admin_nao_troca_payment_id_de_pix_ja_vinculado(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_ADMIN_TOKEN", "token-teste")
    headers = {"X-Admin-Token": "token-teste"}
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: {"success": True, "data": {"payment_id": "pay-original"}},
    )
    created = app.post(
        "/central/pagamentos/pix",
        json=_payload("5b523a86-c973-4fc6-8e6f-ffb8ec3c1103"),
    )
    assert created.status_code == 200
    response = app.post(
        "/central/pagamentos/admin/reconciliar",
        headers=headers,
        json={
            "request_id": "5b523a86-c973-4fc6-8e6f-ffb8ec3c1103",
            "acao": "concluir",
            "payment_id": "pay-outro",
        },
    )
    assert response.status_code == 409
    monkeypatch.setattr(central, "consultar_status", lambda **_kw: {"status": "pending"})
    status = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-original", "serial": "ZF523N3M77"},
    )
    assert status.status_code == 200
    assert status.json()["operacao"] == "parte2"


def test_pendente_com_outro_comprador_e_recusado(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: {"success": True, "data": {"payment_id": "pay-buyer"}},
    )
    first = app.post(
        "/central/pagamentos/pix",
        json=_payload("db1a7d4a-e1b6-4d2e-b605-40a1d1270104"),
    )
    assert first.status_code == 200
    outro = _payload("4a77be0a-09b5-4a65-b2d7-1c27e5ba0105")
    outro["cliente"]["email"] = "outro@example.invalid"
    second = app.post("/central/pagamentos/pix", json=outro)
    assert second.status_code == 409
    assert "outro comprador" in second.json()["detail"]


def test_request_id_novo_reutilizado_continua_idempotente_apos_aprovacao(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    chamadas = []
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: (
            chamadas.append(kw)
            or {"success": True, "data": {"payment_id": "pay-alias"}}
        ),
    )
    request_a = "c01f2b46-b38e-4c15-888d-31a40ed80106"
    request_b = "f5e8e3f8-27bb-4f0d-a302-3ec2a1c10107"
    created = app.post("/central/pagamentos/pix", json=_payload(request_a))
    alias = app.post("/central/pagamentos/pix", json=_payload(request_b))
    assert created.status_code == alias.status_code == 200
    assert alias.json()["payment_id"] == "pay-alias"
    monkeypatch.setattr(central, "consultar_status", lambda **_kw: {"status": "approved"})
    approved = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-alias", "serial": "ZF523N3M77"},
    )
    assert approved.json()["autorizado"] is True
    repeat_b = app.post("/central/pagamentos/pix", json=_payload(request_b))
    assert repeat_b.status_code == 200
    assert repeat_b.json()["payment_id"] == "pay-alias"
    assert repeat_b.json()["status"] == "approved"
    assert len(chamadas) == 1


def test_serial_nao_ascii_nao_quebra_status(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: {"success": True, "data": {"payment_id": "pay-utf8"}},
    )
    payload = _payload("653ad023-2a5e-4d3c-8e11-96a432f80108")
    payload["serial"] = "MÓTO1"
    payload["operacao"] = "preparacao"
    created = app.post("/central/pagamentos/pix", json=payload)
    assert created.status_code == 200, created.text
    monkeypatch.setattr(central, "consultar_status", lambda **_kw: {"status": "pending"})
    status = app.post(
        "/central/pagamentos/pix/status",
        json={"payment_id": "pay-utf8", "serial": "MÓTO1"},
    )
    assert status.status_code == 200, status.text
    assert status.json()["serial"] == "MÓTO1"


def test_cancelamento_admin_durante_criacao_nao_vira_pending(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)

    def cria_lento(**_kw):
        with fabrica() as db:
            db.execute(
                update(PagamentoCentral)
                .where(PagamentoCentral.status == "criando")
                .values(status="cancelled", active_key=None)
            )
            db.commit()
        return {"success": True, "data": {"payment_id": "pay-late"}}

    monkeypatch.setattr(central, "criar_pix", cria_lento)
    response = app.post(
        "/central/pagamentos/pix",
        json=_payload("fbe4c6d3-452f-457e-a9cb-305c86f80109"),
    )
    assert response.status_code == 409
    with fabrica() as db:
        row = db.scalar(select(PagamentoCentral))
        assert row.status == "cancelled"
        assert row.payment_id is None


def test_plano_reavaliado_apos_adquirir_slot(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    chamadas = []
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: (
            chamadas.append(kw)
            or {"success": True, "data": {"payment_id": "pay-recheck"}}
        ),
    )
    original = central._plano
    estado = {"n": 0}

    def plano_muda(*args, **kwargs):
        estado["n"] += 1
        if estado["n"] == 1:
            return original(*args, **kwargs)
        return central.config.CENTRAL_PLANO_PARTE2_RECOMPRA, central.VALOR_PARTE2_RECOMPRA

    monkeypatch.setattr(central, "_plano", plano_muda)
    response = app.post(
        "/central/pagamentos/pix",
        json=_payload("02d4d268-4e16-4594-95bd-16ae3ac6010a"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["plano_id"] == central.config.CENTRAL_PLANO_PARTE2_RECOMPRA
    assert response.json()["valor"] == 130.0
    assert chamadas[0]["plano_id"] == central.config.CENTRAL_PLANO_PARTE2_RECOMPRA
    with fabrica() as db:
        row = db.scalar(select(PagamentoCentral))
        assert row.valor == 130.0


def test_admin_nao_cancela_criando_recente(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_ADMIN_TOKEN", "token-teste")
    request_id = "0d8d8f5e-3c9d-4e86-8924-c7f8c9a1010b"
    with fabrica() as db:
        db.add(
            PagamentoCentral(
                request_id=request_id,
                active_key="ZF523N3M77:parte2",
                serial="ZF523N3M77",
                operacao="parte2",
                plano_id=central.config.CENTRAL_PLANO_PARTE2_PRIMEIRA,
                valor=200.0,
                status="criando",
            )
        )
        db.commit()
    response = app.post(
        "/central/pagamentos/admin/reconciliar",
        headers={"X-Admin-Token": "token-teste"},
        json={"request_id": request_id, "acao": "cancelar"},
    )
    assert response.status_code == 409
    assert "ainda em criação" in response.json()["detail"]


def test_token_admin_nao_ascii_nao_quebra(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_ADMIN_TOKEN", "segredó")
    response = app.get(
        "/central/pagamentos/admin/pendentes",
        headers={"X-Admin-Token": "errado"},
    )
    assert response.status_code == 401


def test_limite_criacao_por_serial_retorna_429(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_SERIAL_HORA", 1)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: {"success": True, "data": {"payment_id": f"pay-lim-{kw['plano_id']}"}},
    )
    first = app.post(
        "/central/pagamentos/pix",
        json=_payload("7b8d6c47-4a03-4e42-9f88-8a42c1e70111", "preparacao"),
    )
    assert first.status_code == 200, first.text
    second = app.post(
        "/central/pagamentos/pix",
        json=_payload("b2f6a3d3-21d9-4d7e-9a4a-3e7c2f0a0112", "parte2"),
    )
    assert second.status_code == 429
    assert second.headers.get("Retry-After") == "3600"


def test_limite_criacao_por_ip_minuto_retorna_429(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_IP_MIN", 1)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_SERIAL_HORA", 0)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_IP_HORA", 0)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: {"success": True, "data": {"payment_id": f"pay-ip-{kw['plano_id']}"}},
    )
    first = app.post(
        "/central/pagamentos/pix",
        json=_payload("c5b0d7e5-9d4a-4e14-8a8b-6f16c0d10113", "preparacao"),
    )
    assert first.status_code == 200, first.text
    outro = _payload("2a5c9a1a-7f6c-4f0e-b3c1-0d9c9f6c0114", "preparacao")
    outro["serial"] = "OUTROSERIAL"
    second = app.post("/central/pagamentos/pix", json=outro)
    assert second.status_code == 429
    assert second.headers.get("Retry-After") == "60"


def test_limite_criacao_por_ip_hora_persiste_no_banco(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_IP_MIN", 0)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_SERIAL_HORA", 0)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_IP_HORA", 1)
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: {"success": True, "data": {"payment_id": f"pay-db-{kw['plano_id']}"}},
    )
    first = app.post(
        "/central/pagamentos/pix",
        json=_payload("31f2e3b9-6f9f-4d8a-b5c2-2f7e6a2c0115", "preparacao"),
    )
    assert first.status_code == 200, first.text
    with fabrica() as db:
        row = db.scalar(select(PagamentoCentral))
        assert row.ip_hash == central._hash_ip("testclient")
    central._reset_throttle()
    outro = _payload("c94a1db1-87c6-4a55-9d3e-8f8a4b5d0116", "preparacao")
    outro["serial"] = "OUTROSERIAL2"
    second = app.post("/central/pagamentos/pix", json=outro)
    assert second.status_code == 429
    assert second.headers.get("Retry-After") == "3600"


def test_throttle_nao_bloqueia_reuso_de_pix_pendente(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_IP_MIN", 1)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_CRIAR_POR_SERIAL_HORA", 1)
    chamadas = []
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **kw: (
            chamadas.append(kw)
            or {"success": True, "data": {"payment_id": "pay-reuse-throttle"}}
        ),
    )
    first = app.post(
        "/central/pagamentos/pix",
        json=_payload("a1b2c3d4-5e6f-4a7b-8c9d-0e1f2a3b0117", "preparacao"),
    )
    second = app.post(
        "/central/pagamentos/pix",
        json=_payload("b2c3d4e5-6f7a-4b8c-9d0e-1f2a3b4c0118", "preparacao"),
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["payment_id"] == second.json()["payment_id"]
    assert len(chamadas) == 1


def test_limite_status_por_pagamento_retorna_429(monkeypatch, tmp_path):
    app, _ = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_THROTTLE_STATUS_POR_IP_MIN", 0)
    monkeypatch.setattr(
        central.config, "CENTRAL_THROTTLE_STATUS_POR_PAGAMENTO_MIN", 1
    )
    monkeypatch.setattr(
        central,
        "criar_pix",
        lambda **_kw: {"success": True, "data": {"payment_id": "pay-poll-lim"}},
    )
    monkeypatch.setattr(central, "consultar_status", lambda **_kw: {"status": "pending"})
    created = app.post(
        "/central/pagamentos/pix",
        json=_payload("d3e4f5a6-7b8c-4d9e-8f0a-1b2c3d4e0119", "preparacao"),
    )
    assert created.status_code == 200, created.text
    body = {"payment_id": "pay-poll-lim", "serial": "ZF523N3M77"}
    assert app.post("/central/pagamentos/pix/status", json=body).status_code == 200
    limited = app.post("/central/pagamentos/pix/status", json=body)
    assert limited.status_code == 429
    assert limited.headers.get("Retry-After") == "60"


def test_migrar_schema_adiciona_colunas_em_banco_legado(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'legado.db'}",
        connect_args={"check_same_thread": False},
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE pagamentos_central ("
                "id INTEGER PRIMARY KEY, "
                "request_id VARCHAR(80) NOT NULL UNIQUE, "
                "payment_id VARCHAR(120), "
                "serial VARCHAR(80) NOT NULL, "
                "operacao VARCHAR(30) NOT NULL, "
                "plano_id INTEGER NOT NULL, "
                "valor FLOAT NOT NULL, "
                "status VARCHAR(30) NOT NULL, "
                "qr_code TEXT, "
                "qr_code_base64 TEXT, "
                "expiracao VARCHAR(80)"
                ")"
            )
        )
        conn.execute(
            text(
                "INSERT INTO pagamentos_central "
                "(request_id, payment_id, serial, operacao, plano_id, valor, status) "
                "VALUES ('legado-1', NULL, 'SERIALX', 'parte2', 583, 200, 'pending')"
            )
        )
    migrar_schema(engine)
    migrar_schema(engine)
    colunas = {c["name"] for c in inspect(engine).get_columns("pagamentos_central")}
    assert {"active_key", "cliente_hash", "ip_hash", "criado_em", "atualizado_em"} <= colunas
    tabelas = set(inspect(engine).get_table_names())
    assert "pagamentos_central_requests" in tabelas
    fabrica = sessionmaker(bind=engine)
    with fabrica() as db:
        legado = db.scalar(
            select(PagamentoCentral).where(PagamentoCentral.request_id == "legado-1")
        )
        assert legado is not None
        legado.active_key = "SERIALX:parte2"
        legado.ip_hash = central._hash_ip("127.0.0.1")
        db.commit()


def test_migrar_schema_limpa_active_key_duplicada(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'legado-dup.db'}",
        connect_args={"check_same_thread": False},
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE pagamentos_central ("
                "id INTEGER PRIMARY KEY, "
                "request_id VARCHAR(80) NOT NULL UNIQUE, "
                "payment_id VARCHAR(120), "
                "active_key VARCHAR(120), "
                "serial VARCHAR(80) NOT NULL, "
                "operacao VARCHAR(30) NOT NULL, "
                "plano_id INTEGER NOT NULL, "
                "valor FLOAT NOT NULL, "
                "status VARCHAR(30) NOT NULL, "
                "qr_code TEXT, "
                "qr_code_base64 TEXT, "
                "expiracao VARCHAR(80)"
                ")"
            )
        )
        for i, rid in enumerate(("dup-1", "dup-2", "dup-3")):
            conn.execute(
                text(
                    "INSERT INTO pagamentos_central "
                    "(request_id, active_key, serial, operacao, plano_id, valor, status) "
                    "VALUES (:rid, 'SERIALX:parte2', 'SERIALX', 'parte2', 583, 200, 'pending')"
                ),
                {"rid": rid},
            )
    migrar_schema(engine)
    migrar_schema(engine)
    fabrica = sessionmaker(bind=engine)
    with fabrica() as db:
        linhas = db.scalars(
            select(PagamentoCentral).where(PagamentoCentral.request_id.in_(["dup-1", "dup-2", "dup-3"]))
        ).all()
        ativas = [linha for linha in linhas if linha.active_key]
        assert len(ativas) == 1
        assert ativas[0].request_id == "dup-3"
        assert len(linhas) == 3
    indices = {i["name"] for i in inspect(engine).get_indexes("pagamentos_central")}
    assert "ix_pagamentos_central_active_key" in indices


def test_criacao_concorrente_nao_gera_cobranca_duplicada(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    chamadas = []

    def pix_lento(**kw):
        chamadas.append(kw)
        time.sleep(0.25)
        return {"success": True, "data": {"payment_id": f"pay-conc-{len(chamadas)}"}}

    monkeypatch.setattr(central, "criar_pix", pix_lento)
    resultados = {}

    def dispara(nome, rid):
        resultados[nome] = app.post(
            "/central/pagamentos/pix", json=_payload(rid, "preparacao")
        )

    t1 = threading.Thread(target=dispara, args=("a", "11111111-1111-4111-8111-111111111101"))
    t2 = threading.Thread(target=dispara, args=("b", "22222222-2222-4222-8222-222222222202"))
    t1.start()
    time.sleep(0.05)
    t2.start()
    t1.join()
    t2.join()
    codigos = sorted([resultados["a"].status_code, resultados["b"].status_code])
    assert codigos == [200, 409], (resultados["a"].text, resultados["b"].text)
    assert len(chamadas) == 1
    with fabrica() as db:
        linhas = db.scalars(select(PagamentoCentral)).all()
        assert len(linhas) == 1
        assert linhas[0].status == "pending"


def test_ip_encaminhado_ignorado_fora_do_proxy_confiavel(monkeypatch, tmp_path):
    app, fabrica = _app(tmp_path)
    monkeypatch.setattr(central.config, "CENTRAL_TRUST_PROXY", True)
    monkeypatch.setattr(central.config, "CENTRAL_TRUSTED_PROXIES", ["10.0.0.1"])
    contador = {"n": 0}

    def pix_xff(**_kw):
        contador["n"] += 1
        return {"success": True, "data": {"payment_id": f"pay-xff-{contador['n']}"}}

    monkeypatch.setattr(central, "criar_pix", pix_xff)
    r = app.post(
        "/central/pagamentos/pix",
        json=_payload("33333333-3333-4333-8333-333333333303", "preparacao"),
        headers={"X-Forwarded-For": "9.9.9.9, 8.8.8.8"},
    )
    assert r.status_code == 200, r.text
    with fabrica() as db:
        row = db.scalar(select(PagamentoCentral))
        assert row.ip_hash == central._hash_ip("testclient")

    central._reset_throttle()
    monkeypatch.setattr(central.config, "CENTRAL_TRUSTED_PROXIES", ["testclient"])
    r2 = app.post(
        "/central/pagamentos/pix",
        json=_payload("44444444-4444-4444-8444-444444444404", "parte2"),
        headers={"X-Forwarded-For": "9.9.9.9, 8.8.8.8"},
    )
    assert r2.status_code == 200, r2.text
    with fabrica() as db:
        row = db.scalar(
            select(PagamentoCentral).where(PagamentoCentral.payment_id == "pay-xff-2")
        )
        assert row.ip_hash == central._hash_ip("8.8.8.8")
