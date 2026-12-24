# Changelog

## 2026-12-24
- `feat` — Criados no LinkSSH os planos ativos de cobrança avulsa do Central Android: Preparação (R$100, ID 585), Parte 2 (R$200, ID 583) e recompra da Parte 2 (R$130, ID 584). Descrições informam que não renovam nem concedem assinatura SSH/IPTV.
- `feat` — Adicionado serviço FastAPI standalone `central_api.py` e endpoints `/central/pagamentos/pix` e `/central/pagamentos/pix/status`. O pagamento fica vinculado ao serial e operação, a recompra usa o plano de R$130 após uma aprovação anterior, e o status só autoriza com `approved`; sem `assinatura_id`, sem renovação e sem lançamento financeiro.
- `fix` — Revisão do fluxo Central: poll concorrente não rebaixa mais `approved`; `expired` é terminal; `criando`/`incerto` têm mensagem própria; exceção inesperada vira `incerto`; endpoint admin `pendentes`/`reconciliar` com `CENTRAL_ADMIN_TOKEN` libera ou aprova tentativas manualmente.
- `fix` — Correções após GPT-6.2 Sol/GPT-6 Sol 6.0: estorno após `approved` revoga e remove desconto; admin não substitui `payment_id` vinculado, não cancela `criando` recente e usa CAS; cancelamento durante criação não vira `pending`; plano reavaliado após slot (R$200/R$130); alias de `request_id` em PIX pendente; comprador diferente bloqueado por `cliente_hash`; serial/token não ASCII; valores fixos 100/200/130.
- `feat` — Proteção contra abuso no endpoint público sem segredo no APK: throttle em memória por IP/pagamento e quotas horárias por serial e por hash de IP no banco (429 + `Retry-After`), com `CENTRAL_TRUST_PROXY` para proxy reverso; reuso idempotente de PIX pendente não é limitado.
- `feat` — `migrar_schema()` aplica colunas/índices novos (`active_key`, `cliente_hash`, `ip_hash`, timestamps) e cria `pagamentos_central_requests` em banco existente; `GET /health`; `requirements-central.txt` e `DEPLOY-CENTRAL-API.md` (Render Free + Neon Postgres).
- `fix` — PIX aprovado não se perde se a Activity for recriada/reaberta durante o polling: `reconciliarPixPendente()` no `onResume` consulta o pendente salvo e libera (approved) ou limpa (terminal), com `pixLiberando` contra liberação dupla.
- `fix` — Aviso de liberação PIX persistido (`aviso_op`/`aviso_pag`) e `mostrarLiberacaoOk` idempotente: se a Activity for recriada durante a liberação (janela root), a nova instância mostra o diálogo de pagamento aprovado e atualiza o cartão; `pixLiberando` é zerado antes do guard de Activity destruída.
- `fix` — Falha de liberação PIX persistida (`falha_op`/`falha_pag`) e reemitida por `mostrarFalhaLiberacao` no `ui.post`/reconciliação com botão "Tentar liberar"; `pixDlgFalha` evita dismiss de diálogo antigo limpar a falha nova.
- `fix` — Criação de PIX serializada no processo (`_criacao_lock`) e fallback de `IntegrityError` aprimorado para não gerar cobrança duplicada/órfã; `X-Forwarded-For` só de proxies confiáveis (`CENTRAL_TRUSTED_PROXIES`); `migrar_schema` limpa `active_key` duplicado antes do índice único.
- `feat` — Integração PIX no Central Android (cliente `PagamentoPix`, UI de dados/QR/copia e cola/polling, licença persistente de Preparação, liberação de Parte 2 só na janela normal de 30 min presa a serial+payment_id, botões neutros nos gates, `central_api_url` em `strings.xml` vazia até publicar; APK de validação em `I:\motog20\tmp-testes\CentralAndroid-pix.apk`).
- `test` — 32 testes do fluxo Central / 116 PASS na suíte completa (inclui concorrência de criação, proxy XFF e dedupe de migração); nenhuma cobrança real criada. APK compila com aapt2/javac/d8/apksigner.
- `review` — Revisão `testes` do backend (116 PASS) e do Android: PASS final após correções B-1/B-2/B-3 (recriação da Activity durante polling/liberação/falha).
- `ops` — Deploy preparado: `render.yaml` (Blueprint free), branch `central-api-pix` publicada (`8a0a5db`), bundle `central-api-deploy.zip` (`487B16D5...745E9C`), smoke local do bundle OK sem PIX real.
- `fix` — `requirements-central.txt` ganhou `psycopg[binary]>=3.2` (commit `66e6827`) para o SQLAlchemy 2.1 do Render; deploy Live em `https://central-android-api.onrender.com` (Blueprint `Central android`, source `66e6827`), verificado `/health` 200, admin sem token 401, `POST /pix` incompleto 422 e status desconhecido 404 (nenhum PIX real).
- `feat` — Central Android 1.41 (versionCode 42, `I:\motog20\tmp-testes\CentralAndroid-1.41-pix.apk` `6DCBDEF9...87B662`): `central_api_url` = `https://central-android-api.onrender.com`, `READ_MS` do `PagamentoPix` 30 s -> 75 s (cold start do Render Free), rodapé 1.41.
- `review` — Revisão `testes` do APK 1.41: PASS, 0 bloqueante (URL/versão/timeouts/assinatura v3/`Modo.TESTE=false`/sem segredo no APK; backend coerente). Pendências: teste ao vivo com PIX real (autorização explícita).
- `fix` — Senha do Postgres Neon rotacionada (apareceu no chat) via `ALTER ROLE neondb_owner PASSWORD`; `CENTRAL_DATABASE_URL` regravada no Render via API e deploy `dep-dcmhp9142hec73el7seg` Live; admin com token 200 `[]` usando o banco com a senha nova.\n- `fix` — Render Environment regravado via API: `CENTRAL_ADMIN_TOKEN` = `05b190...a1d3` (48 chars) e `LINKSSH_PAYMENT_REF` sem `\\n` final (65 → 64 chars); deploy `dep-dcmhmq2vcj2c739hkjp0` Live; `/admin/pendentes` com token 200 `[]` e sem token 401.

## 2026-12-13
- `fix` — Pergunta solta ("vocês aceitam cartão?", "aceita pix?") é tratada como dúvida/base antes de cair na IA livre; `parece_pergunta` reconhece plural e cartão/boleto.
- `fix` — Pedido de humano e transferência pela IA preservam a etapa e devolvem a pergunta do fluxo (ou a oferta, no menu) depois do aviso; antes `transferir` trocava a etapa e a pergunta sumia.
- `fix` — Saudação no menu devolve as boas-vindas completas (preço e teste grátis) em vez do menu seco; saudação no meio do fluxo mantém o menu curto.
- `fix` — Dúvida sem resposta no menu repete a oferta completa em vez do menu seco, para cliente de anúncio não ficar parado.
- `change` — `ATENDIMENTO_TRANSFERIR_DUVIDA=1` no `.env`; dúvida fora do catálogo transfere ao humano e ainda repete a pergunta da etapa.
- `test` — Suíte fixa `ATENDIMENTO_TRANSFERIR_DUVIDA=0` e cobre dúvida no menu com preço e teste (55 testes).

## 2026-12-12
- change — Copia e Cola do PIX sai sozinho, sem texto de introdução e sem link de checkout.
- eat — Confirmação pós-pagamento renova o mesmo login do teste via pi/usuario/renovar.php e reenvia login, senha e nova validade.
- eat — Conector Node consulta /whatsapp/pagamentos-pendentes a cada 15s e envia a confirmação sozinho.
- eat — Senha do teste passa a ser salva em 	este_ssh_senha para ser reenviada na confirmação.
- ix — Rota /whatsapp/pagamentos-pendentes liberada para a credencial de serviço em login_local.py.
- 	est — 28 testes passando, incluindo renovação do login de teste e fallback para credencial paga.

## 2026-12-11
- `fix` — Corrigido `TypeError` em produção: o `_msg` do motor não aceitava `imagem`, então o envio do QR derrubava a rota `/whatsapp/receber` com HTTP 500. `_msg` agora grava `tipo="imagem"` e o base64 em `metadados`.
- `fix` — Corrigido mojibake nos textos do resumo de transferência (`Serviço`, `últimos`, `Teste grátis de 3h`) e nas saudações de operadora/TV.
- `fix` — `Pagar`/`Pagamento`/`PIX`/`QR` em conversa com teste ativo reenviam Copia e Cola, link e QR em balões separados, sem cair no menu de contratação.
- `test` — Fluxo de qualificação atualizado para o comportamento novo (cria teste + PIX sem transferir) com mocks de SSH/PIX; 26 testes passando.
- `fix` — Conector de produção corrigido: `whatsapp-web/index.cjs` agora envia cada resposta em um balão separado e anexa imagens via `MessageMedia`. Antes ele juntava tudo em `.join('\n\n')` e descartava imagens, por isso o QR nunca aparecia.
- `feat` — Geração local de QR (PNG base64 via `segno`) quando o gateway não retorna `qr_code_base64`; também recupera conversas antigas a partir do PIX salvo.
- `feat` — Conector Node usa Chrome do sistema (`PUPPETEER_EXECUTABLE_PATH` ou caminho padrão) porque o Chrome do Puppeteer não está instalado.
- `feat` — Integração de cobrança PIX com o Painel Linkssh/Mercado Pago, incluindo QR, Copia e Cola, consulta de status e registro local.
- `feat` — Bot cria cobrança do plano pago após criar o teste SSH; e-mail técnico aleatório controlado por configuração.
- `fix` — Confirmações como “baixei”, “instalei”, “download concluído” e “pronto” seguem para o fluxo automático em vez de transferir imediatamente.
- `fix` — Credenciais do teste e pagamento são enviados em mensagens separadas; QR é transportado como imagem.
- `change` — Teste grátis padronizado para 3 horas.
- `ops` — Registrado o estado atual e as pendências de validação real do WhatsApp.
- `fix` — Cliente com teste ativo que pede pagar/contratar recebe novamente o PIX e o QR, sem transferência automática.
- `fix` — Copia e Cola e link de checkout passaram a ser mensagens separadas.
# Fluxo IPTV
- Menu contextual de TV, seleção separada de aplicativo/instalador, duas respostas inválidas levam ao suporte; internet não aparece durante o atendimento IPTV.
- Reuso de teste ativo por contato e bloqueio de novo teste durante 48h; pagamento aprovado não é confundido com ativação do painel da TV.
- Integração BRPRO alinhada ao OpenAPI: `POST /customers` cria teste com pacote/servidor configuráveis, `POST /customers/{id}/renew` converte para pacote pago; sem token/IDs o atendimento encaminha ao suporte.
- `fix` — WhatsApp para de responder após transferência ao humano; estados IPTV legados migram ao menu connectv, sem retornar às perguntas de Smart/foto/modelo ou ao roteiro de internet.
- `fix` — Consulta automática de PIX não envia confirmações a conversas entregues ao humano; marca do menu IPTV corrigida para `connectv` sem alterar a oferta de internet.
- `change` — Menu IPTV da ConnectTV reordenado (teste, renovação, credenciais, suporte), suporte de conexão com quatro passos baseados em fabricantes e isolamento de opções numéricas entre internet e TV.
