# Estado do projeto

## PIX do Central Android (2026-12-24)
- No painel LinkSSH foram criados e ativados três planos descritos como cobrança avulsa (não renovam SSH/IPTV): Preparação R$100, ID 585; Parte 2 primeira compra R$200, ID 583; Parte 2 recompra R$130, ID 584.
- Backend local em desenvolvimento: `central_api.py` é entrypoint separado; `app/clientes/routers/central.py` fixa os planos, vincula cada pagamento a serial/operação, aceita repetição idempotente por UUID `request_id` e reaproveita um PIX pendente por serial/operação. Só retorna `autorizado=true` após consultar `approved`. Tabela isolada `pagamentos_central` usa `CENTRAL_DATABASE_URL`; não altera o banco de assinaturas.
- Decisão do fluxo: após aprovação, cliente abrirá manutenção normal por 30 minutos, sem ADB/depuração, e liberará só a operação comprada.
- Após revisões do GPT-6.2 Sol e GPT-6 Sol 6.0: transições condicionais por estado, `approved` continua consultável para revogar em `refunded`/`cancelled` (sem rebaixar por `pending`/`expired`), `expired`/`refunded`/`rejected`/`cancelled` terminais não consultam mais o LinkSSH; admin usa CAS por estado, não troca `payment_id` já vinculado, só cancela `criando` após `LINKSSH_PAYMENT_TIMEOUT+30s`; criação usa `UPDATE` condicional (cancelamento em voo não vira `pending`), reavalia o plano após adquirir o slot (corrida R$200/R$130), compara tokens/serial em bytes (não ASCII não quebra), valida `request_id` no fallback, bloqueia PIX pendente para outro comprador (`cliente_hash`) e registra aliases de `request_id` (`pagamentos_central_requests`). Valores hardcoded 100/200/130 espelhando os planos 585/583/584 (envs de valor removidas). `central_store.py` ganhou coluna `cliente_hash` e tabela `pagamentos_central_requests`.
- Proteção contra abuso adicionada sem segredo no APK: throttle em memória por minuto (`CENTRAL_THROTTLE_CRIAR_POR_IP_MIN`=10, `CENTRAL_THROTTLE_STATUS_POR_IP_MIN`=120, `CENTRAL_THROTTLE_STATUS_POR_PAGAMENTO_MIN`=40) e quotas por banco em 1h (`CENTRAL_THROTTLE_CRIAR_POR_SERIAL_HORA`=4, `CENTRAL_THROTTLE_CRIAR_POR_IP_HORA`=12, usando `ip_hash` SHA-256 persistido; `CENTRAL_TRUST_PROXY=true` para X-Forwarded-For atrás de proxy). Reuso idempotente de PIX pendente não consome quota; excedente retorna 429 com `Retry-After`; valores `0` desligam o limite. `migrar_schema()` em `central_store.py` cria tabelas novas e adiciona colunas/índices ausentes (`active_key`, `cliente_hash`, `ip_hash`, `criado_em`, `atualizado_em`) em banco legado; `central_api.py` chama no lifespan e expõe `GET /health`. `requirements-central.txt` (com `psycopg2-binary`) e `DEPLOY-CENTRAL-API.md` (Render Free + Neon Postgres, variáveis de servidor, ping anti-sleep e checklist) criados.
- Correções adicionais (2026-12-24): `_criacao_lock` serializa a aquisição do slot no processo (entre processos vale o índice único de `active_key`); `_ip_cliente` só aceita `X-Forwarded-For` quando `CENTRAL_TRUST_PROXY=true` e, se `CENTRAL_TRUSTED_PROXIES` estiver definido, apenas de proxies listados (senão usa o peer); `migrar_schema` anula `active_key` duplicado em banco legado (mantém o maior id por chave) antes de criar o índice único.
- Integração Android (Centro `I:\motog20\projeto apk android`): `PagamentoPix.java` (cliente HTTP create/status, URL só HTTPS ou loopback, prefs de cliente/pendente/liberação, `ErroApi`); `Licenca.ativarLicencaPix`/`temLicencaPix` (licença persistente presa a serial+payment_id); `MainActivity` com formulário (nome/e-mail/telefone/CPF), QR + copia e cola, polling 4 s em thread própria (`pixPararAtual`/onDestroy), retomada de pendente, tratamento de `approved` só com payment_id/serial/operação/autorizado conferindo, terminais limpam pendente, 429/5xx/rede seguem tentando, 404 limpa pendente; liberação: Preparação grava `Licenca.ativarLicencaPix` antes de `Protecao.abrirLicenca(30)` e botão "Iniciar preparação" (`iniciarResetUber`); Parte 2 usa `Protecao.desbloquear(30,false)` + `PagamentoPix.registrarLiberacao` + `ultimoTipoSenha=TIPO_PARTE2` (vale só com manutenção normal ativa e sem debug) e botão "Continuar" (`aplicar()`); botões "Pagar com PIX" neutros nos gates de licença/Parte 2 quando `central_api_url` está preenchida; `central_api_url` vazia = PIX oculto.
- Verificado: `python -m pytest` (suíte completa) → 116 PASS (novos testes: criação concorrente sem duplicata, XFF de proxy não confiável ignorado, dedupe de `active_key` na migração). `criar_pix`/`consultar_status` foram mockados; nenhum PIX real foi criado ou consultado. APK de validação compilado em `I:\motog20\tmp-testes\CentralAndroid-pix.apk` (`69A99958...B2239269`, 103398 B; `out\` de 1.40 não sobrescrito). Revisão `testes`: B-1 (PIX aprovado sumia se a Activity fosse recriada durante o polling) corrigido com `reconciliarPixPendente()` no `onResume` + `pixLiberando`; B-2 (Activity recriada durante `liberarOperacaoPix` deixava a liberação sem aviso) corrigido com aviso persistido `aviso_op`/`aviso_pag` (`avisoOperacao`/`limparAviso`) e `mostrarLiberacaoOk` idempotente; B-3 (falha de liberação sem diálogo após recriação) corrigido com `falha_op`/`falha_pag` (`marcarFalhaLiberacao`/`falhaPendente`/`limparFalha`), `mostrarFalhaLiberacao` com botão "Tentar liberar" e guarda `pixDlgFalha`; revalidação `testes`: PASS (0 bloqueante; não-bloqueantes: botão "Tentar liberar" com serial vazio fecha sem toast, diálogo pode abrir sobre tela de aplicação, operação persistida não é filtrada).
- Deploy pronto (2026-12-24): `render.yaml` (Blueprint: `plan: free`, `autoDeployTrigger: off`, envs seguros `sync: false` + `CENTRAL_TRUST_PROXY=true`); branch `central-api-pix` publicada em `cllaytom/ia-atendimento-whatsapp` só com os arquivos do PIX (32 testes passando no worktree; `produtos-e-recebimentos` intacta); bundle mínimo `I:\motog20\tmp-testes\central-api-deploy.zip` (`487B16D5...745E9C`, 15374 B); smoke local do bundle com SQLite temporário OK (`/health` 200, admin 401 sem token, 422 em payload incompleto, 404 em status desconhecido, migração no boot; nenhum PIX real).
- **Publicado em 2026-12-24**: `https://central-android-api.onrender.com` Live no Render Blueprint `Central android` (source `66e6827`; `psycopg[binary]>=3.2` adicionado ao `requirements-central.txt` para SQLAlchemy 2.1 no Render, commit `66e6827`). Verificado ao vivo sem PIX real: `/health` 200 `{"ok":true}`, admin sem token 401, `POST /pix` incompleto 422, status desconhecido 404. Resolvido (2026-12-24 10:18 local): via Render API (chave `central android` com escrita) regravados `CENTRAL_ADMIN_TOKEN` (`05b190...a1d3`, 48 chars) e `LINKSSH_PAYMENT_REF` (tinha `\n` no fim, 65 → 64 chars); deploy `dep-dcmhmq2vcj2c739hkjp0` Live; `GET /admin/pendentes` com token → 200 `[]` e sem token → 401. Senha do Neon rotacionada em 2026-12-24 10:23 local (via `ALTER ROLE neondb_owner PASSWORD`, nova senha 32 hex só no Neon e no `CENTRAL_DATABASE_URL` do Render; valor não gravado em docs) e `CENTRAL_DATABASE_URL` atualizada via Render API; deploy `dep-dcmhp9142hec73el7seg` Live; `GET /admin/pendentes` com token → 200 `[]` usando o banco novo. Pendência: (a) APK 1.41 PIX compilado em `I:\motog20\tmp-testes\CentralAndroid-1.41-pix.apk` (`6DCBDEF97B8AD31C56F20132ED70F37EF1A986416FE48BDBDC3E28C96687B662`, 103398 B, versionCode 42/1.41, assinatura v3 do cofre) com `central_api_url` = `https://central-android-api.onrender.com`, `READ_MS` 75 s (cold start do Render) e rodapé 1.41; revisão `testes` PASS (0 bloqueante; confirmou URL/versão/timeouts/assinatura/`Modo.TESTE=false`/sem segredo no APK; não-bloqueantes: admin 401 e revisão estática). Falta instalar em aparelho e testar PIX real controlado com autorização explícita; `out\CentralAndroid.apk` segue 1.40 e a 1.41 não foi publicada no catálogo/release.
- Próxima ação: confirmar revisão do APK 1.41, instalar no aparelho autorizado, teste PIX real controlado (autorização explícita) e publicar/atualizar a 1.41 no catálogo/release após validação.

## Avisos de renovação (2026-12-21)
- Rotina construída e **desligada** por padrão (`AVISOS_RENOVACAO_ATIVO` ausente/`0`); nenhum disparo real autorizado ou executado. O botão `Prévia de avisos` lista destinatários elegíveis hoje sem enviar. Após validação explícita, a ativação exigirá a chave nos processos da API e do conector, além de `WHATSAPP_ENVIAR=1`.
- Seleção por assinatura ATIVA com telefone válido e único, exatamente 5, 3 e 1 dia antes do vencimento; mensagem exclusiva de renovação (sem oferta ou preço). O conector confirma a validade novamente imediatamente antes do envio. Renovação, mudança de telefone ou status cancelam o aviso reservado.
- Registro separado em `dados/avisos_renovacao.db`, criado apenas quando o envio for ativado: chave única `(assinatura_id, vencimento, marco)`, estados `reservado`, `enviado`, `incerto`, `cancelado`. Falhas ambíguas não têm reenvio automático; limite de 20 avisos por dia e janela local 09:00–18:00. Sem envio retroativo para dias perdidos. O banco de assinaturas e a campanha anterior não são alterados.
- Validação offline: testes com banco temporário cobrem desligado, 5/3/1, duplicatas, cancelamento pós-renovação e ausência/duplicação de número. Ainda falta validar o texto com o operador e um envio supervisionado antes de ligar a chave.
- 84 testes direcionados passaram; sintaxe do conector e do JavaScript do painel conferida. API 8033 reiniciada para expor apenas a prévia, sem reiniciar o conector. Leitura local posterior: `ativo=False`, zero destinatários elegíveis hoje, banco de avisos inexistente (nenhum envio ou reserva real).

## Importação NewBR (2026-12-21)
- Importação LinkSSH também ganhou prévia/confirmação/backup e sincronização apenas de vencimentos posteriores para cadastros com ID externo e login únicos da mesma origem. Preserva preço, status, nome e histórico; não cria recebimentos. Leitura real sem gravação: 13 remotos, 0 novos, 3 vencimentos mais recentes; confirmação ainda necessária no painel.
- A importação agora também oferece sincronizar somente vencimentos mais recentes de cadastros ativos com vínculo inequívoco ao NewBR ou à migração `brpro-iptv` (login legado único). A prévia lista os logins e as datas de/para. Não altera preço, nome, status, credenciais ou lançamentos; requer backup e confirmação. Leitura sem gravação: 20 remotos, 0 novos e 10 vencimentos elegíveis; Paulo `213727183` passaria de 2026-12-24 para 2027-01-22. Nenhuma renovação real foi aplicada nesta etapa.
- O painel de assinaturas ganhou `Importar do NewBR`: prévia mostra contagens, exige confirmação vinculada aos mesmos candidatos e consulta novamente antes da gravação. Só importa clientes não-testes sem login/ID já cadastrado; não altera contas no NewBR nem sobrescreve clientes locais.
- Token `TV_PANEL_TOKEN` precisa do escopo `customers.read`. A consulta paginada usa a API oficial `GET /customers`; senha, playlist e dados de acesso não são gravados. Valor comercial fica em R$ 0,00 até conferência, sem criar lançamentos.
- Backup verificado do SQLite é criado em `dados/backups-importacao` antes de qualquer importação. Na leitura real (sem importar), o painel retornou 20 clientes elegíveis ao filtro remoto, dos quais 4 apareceram como novos e 16 tinham login local coincidente. Revalidar na prévia antes do clique; nenhuma gravação real foi executada.
- Testes: 71 passaram com banco temporário. Uma execução anterior de testes, antes de isolar `DATA_DIR`/`DATABASE_URL`, pode ter gravado conversas de teste em `dados/atendimento.db`; encontrados 5 contatos usados pelos testes na leitura posterior. Não remover sem confirmar quais registros são novos e quais já existiam.

## Atendimento por Venice Web (2026-12-20)
- Provedor primário de IA configurado no `.env` para o proxy local do OpenCode (`127.0.0.1:3456/v1`), modelo `deepseek-v4-1-flash-free`; chave não registrada neste documento. Gemini deixou de ser o provedor primário.
- `app/atendimento/ia.py` força resposta JSON (`stream: false`) para aceitar o retorno desse proxy. Regras do motor, FAQ, catálogo, transferência e WhatsApp não foram alterados.
- Verificação isolada: chamada fictícia pelo cliente HTTP do atendimento retornou HTTP 200 com conteúdo em 4,15 s; não houve mensagem enviada ao WhatsApp. O proxy precisa estar ativo durante o atendimento.
- API local na porta 8033 reiniciada para carregar o `.env`; startup concluído e porta escutando (PID 15872). `/health` sem sessão respondeu 401 pelo middleware de login; nenhuma conversa real foi disparada. `tests/test_atendimento.py` e `tests/test_whatsapp.py`: 57 testes passaram.
- Correção após teste no simulador: `ATENDIMENTO_TRANSFERIR_DUVIDA=0` impede transferência automática por dúvida sem resposta; pergunta geral sobre TV agora consulta FAQ/base/IA antes da decisão de fallback. Prompt permite explicações gerais sobre TV, mas mantém preços e dados internos vinculados ao catálogo; valores IPTV foram alinhados aos de `oferta.py`. Chamada isolada à Venice para “Como funciona a TV?” respondeu sem pedir transferência em 4,21 s; 58 testes direcionados passaram. API 8033 reiniciada novamente (PID 22120) e `/atendimento/config` respondeu com o modelo Venice. Conversa de teste já transferida precisa ser devolvida à IA ou recriada no painel; nenhuma mensagem real de WhatsApp foi enviada.

## Objetivo
Atendimento automático da ConnectTV com qualificação de internet/IPTV, criação de teste SSH e cobrança via Mercado Pago/Painel Linkssh.

## Arquitetura
- FastAPI em `app/`.
- Motor de atendimento em `app/atendimento/motor.py`.
- **Conector WhatsApp em produção: `whatsapp-web/index.cjs` (Node + whatsapp-web.js)**. Os conectores Selenium (`whatsapp_local.py`, `conector_whatsapp.py`) são alternativas e não devem rodar junto.
- Pagamentos Linkssh em `app/clientes/pagamento_linkssh.py` e `app/clientes/routers/pagamentos.py`.

## Implementado
- Fluxo de internet reconhece confirmações de download/instalação e não transfere automaticamente.
- Confirmação positiva cria o teste SSH de 3 horas.
- Após o teste, cria PIX real do plano pago de R$15 (plano remoto 556).
- E-mail técnico aleatório pode ser usado com `LINKSSH_PAGAMENTO_EMAIL_FAKE=true`.
- Copia e Cola, link de checkout e QR enviados em mensagens separadas.
- QR é gerado localmente com `segno` quando o gateway não devolve `qr_code_base64`, inclusive para conversas antigas já com PIX salvo.
- Após o teste, mensagens `pagar`, `contratar` e `pix` recuperam o PIX existente sem transferir para humano.
- O conector Node envia cada resposta em um balão e anexa as imagens como mídia (`MessageMedia`).
- Plano de teste remoto: ID 579. Plano pago: ID 556.

## Verificado
- Compilação Python e `node --check` passaram após as últimas alterações.
- PIX real de R$0,50 foi criado e confirmado como `approved` em 11/12/2026.
- QR local gerado com sucesso a partir de string PIX (PNG base64).
- `Pagar` em conversa com teste ativo retorna três mensagens: Copia e Cola, link e imagem.
- Suíte `tests/test_atendimento.py`: 26 testes passando.

## Problemas conhecidos
- O webhook do Painel Linkssh atualiza o painel remoto; a confirmação local da assinatura ainda não está ligada ao fluxo do bot.
- Há muitas alterações locais preexistentes não relacionadas; não foram descartadas.

## Ponto de retomada
Objetivo atual: concluir a validação do fluxo IPTV no WhatsApp real e manter a internet estável.

Concluído: menu IPTV em ordem 1 teste grátis, 2 renovação, 3 erro de credenciais, 4 suporte (ConnectTV); suporte IPTV com quatro passos e transferência só se o cliente responder que não resolveu; números digitados fora do escopo não devem trocar de serviço (coberto por testes); `dados/conhecimento.json` tem entrada com fontes de fabricantes.

Verificado: `python -m pytest -q` (51 testes), `node --test whatsapp-web/respostas.test.cjs` (3 testes), `node --check whatsapp-web/index.cjs`. API local reiniciada na porta `8033` em ciclos anteriores; integração BRPRO ainda sem credenciais reais.

Em aberto: confirmar entrega real no WhatsApp do novo roteiro IPTV (especialmente opção 4); confirmar estado `ready` do conector Node após o último `Start-Process` (PID citado no log de operação: 25812, não confirmado `CONECTADO - ENVIO ATIVO` no mesmo contexto); validar criação/renovação reais no BRPRO com token/IDs; conferir persistência de assinatura após webhook Linkssh.

Próxima ação executável: (1) checar logs de `Temp\opencode\connecttv-whatsapp.out.log`/`.err.log` e só então definir se o `index.cjs` está `ready`; (2) em conversa nova no WhatsApp testar `2` → menu IPTV → `4` → responder `sim` e depois `não`, sem intervir manualmente no bot após transferência; (3) preencher `.env` com `TV_PANEL_*` apenas quando houver credenciais oficiais e validar um teste real.

## Atualização 2026-12-13 — preparação para tráfego pago (Facebook Ads)
- Canal escolhido para o anúncio: WhatsApp clique-para-conversa, número (11) 94243-2179, já ligado ao conector. Sem conector Meta por enquanto.
- `ATENDIMENTO_TRANSFERIR_DUVIDA=1` no `.env` (backup `.env.bak-20261213-ads`). Dúvida fora do catálogo agora transfere e ainda repete a pergunta da etapa.
- Saudação com a conversa no menu devolve `oferta.boas_vindas()` (preço + teste grátis) em vez do menu seco; saudação no meio do fluxo mantém `menu_curto()`. Isso cobre o texto pré-preenchido do anúncio e o cliente que manda "oi" repetido.
- Dúvida sem resposta no menu repete a oferta completa, não o menu seco.
- Testes fixam `ATENDIMENTO_TRANSFERIR_DUVIDA=0` (modo padrão) e há caso novo para dúvida no menu. Verificado: `python -m pytest tests/ -q` → 55 passaram.
- Página do anúncio: `facebook.com/acsupernet` (nome Xdigital, 884 seguidores). Divergência de marca: página "Xdigital" vs bot `connectv` — padronizar antes de subir campanha.
- Validado na API real: dúvida no menu transfere com motivo "Dúvida fora do catálogo" e devolve a oferta com preço; dúvida no meio do fluxo de internet transfere e devolve a pergunta da etapa; "aceita cartao?" e "pix" respondem pela base sem transferir.
- `subir-tudo.ps1` criado: mata a porta 8033 com `-Recarregar`, sobe a API, abre o `/painel` e inicia o conector; aborta se a API não responder em 60s. Substitui os quatro terminais manuais.
- Pendente: corrigir a bio da página (produto anunciado precisa citar Android + chip TIM/Vivo + recarga); padronizar nome da página Xdigital com a marca do bot; criar BM, conta de anúncio e verificação do negócio; validar conversa real pelo WhatsApp, não só pela API.
- Limitação conhecida: com `TRANSFERIR_DUVIDA=0` o ramo de `_duvida_sem_resposta` ainda lê `pergunta_da_etapa` depois de `transferir`; sem efeito com a flag em `1`.

## Atualização 2026-12-12
- PIX Copia e Cola enviado sozinho, sem introdução e sem link de checkout.
- Pagamento aprovado renova o login do teste no painel (`renovar.php`, +30 dias) e a confirmação reenvia login, senha e validade.
- Conector Node busca confirmações em `/whatsapp/pagamentos-pendentes` a cada 15s.
- Confirmado no WhatsApp real (registro anterior): correção enviada com `teste2497` e validade nova.
- Limitação: `renovar.php` sempre soma 30 dias e não aceita data exata; `editar.php` recusa por limite de conexões da categoria.

## Atualização do fluxo IPTV
- IPTV usa menu connectv de quatro opções e estados separados para aparelho, aplicativo/instalador e confirmação; `menu`/`0` não mostram opções de internet quando o serviço é TV.
- No WhatsApp, o conector Node continua consumindo a API Python; o fluxo IPTV não requer mudança no conector.
- Teste de 4h é reaproveitado enquanto ativo e novo teste é bloqueado por 48h. Confirmação de pagamento IPTV não anuncia ativação se o painel da TV não confirmar a renovação.
- Verificado: `python -m pytest -q` (40 testes). Teste real de liberação e renovação IPTV pendente: URL, caminhos e credenciais do painel da TV não foram fornecidos/configurados.
- Integração BRPRO implementada contra o OpenAPI do painel: `POST /customers` com `trial_hours`, servidor e pacote de teste; `POST /customers/{id}/renew` com pacote pago. ID do cliente é persistido junto ao teste; sem confirmação de validade nova e `is_trial=NO`, a renovação não é anunciada.
- Verificado após integração: `python -m pytest -q` (43 passaram); API local reiniciada na porta 8033 e endpoint autenticado `/whatsapp/status/...` respondeu. Fluxo real BRPRO/WhatsApp ainda não verificado.
- Pendência operacional: `TV_PANEL_TOKEN`, `TV_PANEL_SERVER_ID`, `TV_PANEL_TEST_PACKAGE_ID`, `TV_PANEL_PAID_PACKAGE_ID` e `LINKSSH_IPTV_PLANO_ID` ausentes. Nenhum teste/renovação real foi executado no BRPRO e nenhum PIX IPTV foi emitido. Criar token com escopos `customers.create` e `customers.renew` e confirmar IDs no painel antes de habilitar.
- Próxima ação: configurar token e IDs reais, validar em conta autorizada uma criação e uma renovação após PIX aprovado; conferir o resultado no painel e no WhatsApp.

## Correção de emergência — silêncio após transferência
- O conector `whatsapp-web/index.cjs` forçava “Aguarde um momento” para toda mensagem posterior ao encaminhamento; agora `respostas.cjs` retorna zero mensagens quando o estado anterior era `aguardando_humano` ou `humano`.
- Estados antigos IPTV (Smart/foto/TV Box/modelo) migram ao menu IPTV da connectv; respostas em contexto TV entram diretamente no roteiro novo antes de FAQ, teste SSH e suporte de internet. O texto do menu compartilhado não anuncia mais “IPTV Completo/Básico”; a entrada de internet permanece.
- Verificado: 46 testes Python (antes do ajuste textual da marca), 43 testes direcionados após marca `connectv`, 3 testes Node do envio e `node --check` no conector. O poll de pagamento ignora conversas já entregues ao humano. API reiniciada em `8033` (PID 17820); conector reiniciado uma só vez (PID 23276), log confirmou `CONECTADO - ENVIO ATIVO`.
- Pendente: validar conversa real nova e observar se a entrega corresponde à API; conversas já entregues ao humano permanecem silenciosas, sem retorno automático ao bot. Painel BRPRO segue sem token/IDs configurados.
- Correção da verificação operacional: os testes Python usam `DATABASE_URL` temporário; um contato usado nos testes não pode ser tratado como conversa transferida no banco da API real. Leitura real na API confirmou conversa 50 em `aguardando_humano`. O conector foi parado durante o diagnóstico e reiniciado no PID 25812; Chrome abriu com o perfil do WhatsApp, mas o log deste reinício ainda não confirmou `CONECTADO - ENVIO ATIVO` (`ready` pendente). Não declarar entrega real validada.
- Novo contrato solicitado: menu IPTV da ConnectTV em ordem 1 teste grátis, 2 renovação, 3 erro de credenciais, 4 suporte. Suporte oferece quatro passos curtos de conexão, espera aproximada de cinco minutos após reiniciar modem/roteador e só transfere ao humano se o cliente disser que não resolveu. Resposta e referências de fabricantes em `dados/conhecimento.json`; fluxo de internet só recebe bloqueio de desvio por opção numérica.
