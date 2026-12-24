# Roadmap

## Central Android — cobrança PIX avulsa
- [x] Criar planos LinkSSH ativos: preparação R$ 100 (585), Parte 2 primeira compra R$ 200 (583), recompra R$ 130 (584).
- [x] Criar API standalone para os dois endpoints, com mapeamento fixo, serial/operação, status aprovado e idempotência por `request_id` e por cobrança pendente serial/operação; transições terminais monotônicas e conciliação administrativa com token.
- [x] Implementar tela PIX, QR/Copia e Cola, polling e liberação local no Central Android (compilado em `I:\motog20\tmp-testes\CentralAndroid-pix.apk`; `central_api_url` ainda vazia até publicar).
- [x] Limites contra abuso sem segredo no APK (throttle por IP/pagamento em memória + quotas por serial/IP em 1h no banco) e migração de schema (`migrar_schema`: colunas/índices e tabela de aliases).
- [ ] Publicar em hospedagem HTTPS gratuita com banco persistente (recomendado Render Free + Neon Postgres, passos em `DEPLOY-CENTRAL-API.md`); configurar credenciais apenas no servidor.
- [ ] Testar com mocks; só depois, com autorização, emitir uma cobrança de teste controlada.
- [ ] Não renovar SSH/IPTV nem criar lançamentos de assinatura.

## Prioridade alta
- [x] Validar no WhatsApp real: credenciais, PIX e QR em balões separados.
- [x] Confirmar o mapeamento entre pagamento aprovado no Painel Linkssh e assinatura local.

## Prioridade média
- [ ] Evitar cobranças duplicadas em conversas concorrentes.
- [ ] Registrar recibo/status do PIX na conversa e no painel local.
- [ ] Criar teste automatizado do fluxo de confirmação de download sem chamar a API real.

## Backlog futuro (internet)
- [ ] Planos diário e semanal, além do mensal de R$15.
- [ ] Integrar a contratação feita pelo cliente no painel de atendimento (registrar o plano contratado e cruzar com o pagamento).
- [ ] Avaliar se o painel próprio deve gerar o PIX em vez do checkout público do Linkssh.

## Dependências
- Sessão WhatsApp Web válida em `.wwebjs_auth`.
- Plano remoto 556 ativo no Painel Linkssh.
- `LINKSSH_PAYMENT_REF`, `LINKSSH_PAYMENT_BYID` e credenciais do ambiente configurados.

