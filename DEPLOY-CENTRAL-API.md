# Deploy da API de pagamentos Central (`central_api.py`)

Servico separado do painel local. Expoe apenas:

- `GET /health`
- `POST /central/pagamentos/pix`
- `POST /central/pagamentos/pix/status`
- `GET /central/pagamentos/admin/pendentes` (header `X-Admin-Token`)
- `POST /central/pagamentos/admin/reconciliar` (header `X-Admin-Token`)

Nenhuma credencial fica no APK. O celular so recebe a URL HTTPS publica.

## Arquivos prontos

- Branch publicada no repo `cllaytom/ia-atendimento-whatsapp`: `central-api-pix` (commit `8a0a5db`), com `central_api.py`, `requirements-central.txt`, `render.yaml`, `app/clientes/{central_store,pagamento_linkssh,config,schemas}.py`, `app/clientes/routers/central.py`, `app/config.py` e testes.
- Bundle minimo (sem o restante do repo): `I:\motog20\tmp-testes\central-api-deploy.zip` (`487B16D5...745E9C`, 15374 B) e pasta `I:\motog20\tmp-testes\central-api-deploy\` (13 arquivos, inclui `render.yaml` e este doc).
- Smoke local do bundle (SQLite temporario, sem PIX real): `GET /health` 200, admin sem token 401, `POST /pix` incompleto 422, status desconhecido 404, `migrar_schema` rodou no boot.

## Publicado (2026-12-24)

- API: `https://central-android-api.onrender.com` (Render Blueprint `Central android`, branch `central-api-pix`; servico `central-android-api` Live em 2026-12-24 09:38 GMT-3, source `66e6827`).
- `requirements-central.txt` passou a incluir `psycopg[binary]>=3.2` (commit `66e6827`): SQLAlchemy 2.1 no Render usa `psycopg` 3 para `postgresql://`.
- Verificado ao vivo (sem criar PIX real): `GET /health` -> 200 `{"ok":true}`; `GET /admin/pendentes` sem token -> 401; `POST /pix` com payload incompleto -> 422; `POST /pix/status` de cobranca desconhecida -> 404.
- Resolvido (2026-12-24): `CENTRAL_ADMIN_TOKEN` regravado via Render API com o token novo de 48 chars (`05b190...a1d3`); `LINKSSH_PAYMENT_REF` estava com `\n` no fim (65 chars) e foi regravado com 64 chars; deploy `dep-dcmhmq2vcj2c739hkjp0` Live. Validado: `GET /admin/pendentes` com token -> 200 `[]`; sem token -> 401. A chave API usada era somente leitura e foi promovida para escrita no painel; revogar ao terminar.
- Senha do Postgres Neon apareceu no chat: rotacionada em 2026-12-24 (`ALTER ROLE neondb_owner PASSWORD`; nova senha 32 hex não gravada em docs), `CENTRAL_DATABASE_URL` regravada pelo Render API e deploy `dep-dcmhp9142hec73el7seg` Live; admin com token 200 `[]`.

## Recomendacao gratuita (2026): Render Free + Neon Postgres

1. **Banco persistente**: criar projeto no Neon (https://neon.com, plano Free, sem cartao, 1 GB,
   scale-to-zero em 5 min). Copiar a connection string com `?sslmode=require`:
   `postgresql://USER:SENHA@HOST/DB?sslmode=require`.
2. **Web service**: criar Web Service no Render (https://render.com, plano Free, sem cartao,
   750 h/mes, HTTPS automatico).
   - **Blueprint (recomendado)**: New > Blueprint, apontar para o repo `cllaytom/ia-atendimento-whatsapp`
     e branch `central-api-pix`; o `render.yaml` define build (`pip install -r requirements-central.txt`),
     start (`uvicorn central_api:app --host 0.0.0.0 --port $PORT`), health `/health`, `plan: free` e
     `autoDeployTrigger: 'off'`; o Render pede os valores dos envs `sync: false` no momento da criacao.
   - **Manual** (se preferir configurar na mao): usar os dados abaixo.
   - Repositorio: o mesmo repo `I:\ia atendimento` (ou um repo/zip so com `app/`, `central_api.py`,
     `requirements-central.txt`).
   - Root Directory: raiz do repo.
   - Build Command: `pip install -r requirements-central.txt`
   - Start Command: `uvicorn central_api:app --host 0.0.0.0 --port $PORT`
   - Health Check Path: `/health`
3. **Variaveis de ambiente no Render** (nunca no APK nem no git):
   - `CENTRAL_DATABASE_URL` = connection string do Neon
   - `LINKSSH_PAYMENT_BYID` = valor do painel LinkSSH
   - `LINKSSH_PAYMENT_REF` = valor do painel LinkSSH
   - `CENTRAL_ADMIN_TOKEN` = segredo longo gerado por voce (ex.: `python -c "import secrets; print(secrets.token_urlsafe(32))"`)
   - `CENTRAL_TRUST_PROXY=true` (Render fica atras de proxy; sem isso o throttle por IP ve o proxy)
   - Opcional recomendado: `CENTRAL_TRUSTED_PROXIES=<IPs CSV dos proxies>` — com a lista, `X-Forwarded-For` so e aceito quando o peer e um desses IPs (o ultimo item do header vira o IP do cliente); vazio com `CENTRAL_TRUST_PROXY=true` confia em qualquer peer.
   - Opcionais: `CENTRAL_THROTTLE_*` (defaults no `.env.example`), `CENTRAL_PLANO_*`.
4. **Primeiro boot**: o lifespan roda `migrar_schema(engine)` (cria tabelas/colunas/indices).
   Conferir `GET https://<app>.onrender.com/health` -> `{"ok":true}`.
5. **Cold start**: plano Free do Render dorme apos 15 min sem trafego e acorda em ~1 min. Para
   ficar sempre acordado dentro das 750 h/mes, agendar um ping em `https://<app>/health` a cada
   10 min (ex.: cron-job.org) ou aceitar o cold start na primeira criacao de PIX.
6. **Operacao admin** (PC, nunca no celular):
   ```
   curl -X GET "https://<app>/central/pagamentos/admin/pendentes" -H "X-Admin-Token: $TOKEN"
   curl -X POST "https://<app>/central/pagamentos/admin/reconciliar" -H "X-Admin-Token: $TOKEN" -H "Content-Type: application/json" -d "{\"request_id\":\"<uuid>\",\"acao\":\"cancelar\"}"
   ```

## Alternativas

- **Railway Free** ($5 de uso/mes, sem cartao, dorme quando ocioso) + Neon.
- **VPS gratuita** (Oracle Cloud Always Free) com Caddy HTTPS + Postgres local: mais controle,
  porem exige cartao no cadastro e manutencao da VM.

Evitar para este fluxo: Vercel Hobby (serverless, uso nao comercial), hosts free sem persistencia
real de disco (SQLite local some no redeploy/restart) e planos que expiram o banco em 30 dias.

## Checklist antes de publicar

- [ ] `CENTRAL_DATABASE_URL` apontando para Postgres persistente (nao SQLite local).
- [ ] `CENTRAL_ADMIN_TOKEN` configurado e guardado fora do repo.
- [ ] `CENTRAL_TRUST_PROXY=true` somente quando atras de proxy confiavel (Render/Railway); com `CENTRAL_TRUSTED_PROXIES` preenchido, conferir os IPs de saida atuais do proxy.
- [ ] `GET /health` 200 com HTTPS valido.
- [ ] Teste com mock/local; so habilita cobranca real com autorizacao explicita.
- [ ] APK apontando para a URL HTTPS; nenhum token/segredo embutido.
