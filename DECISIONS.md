# Decisões técnicas

## D-010 — Cobrança avulsa do Central Android
**Data:** 2026-12-24  
**Status:** Aprovada  
**Decisão:** Cobrar via `criar_pix`/`consultar_status` já existentes no cliente LinkSSH, por uma API separada da API local do painel. O backend fixa operação e plano, persiste o vínculo payment_id/serial/operação e só informa autorização quando o LinkSSH retornar `approved`.  
**Motivo:** O servidor local exige host e sessão do painel e não pode ser chamado pelo celular; o fluxo antigo de status renova assinatura quando há `assinatura_id`. PIX aprovado abre manutenção normal por 30 minutos (sem ADB/depuração) e libera apenas a operação comprada.  
**Alternativas consideradas:** Chamar Mercado Pago do APK; reutilizar endpoint atual de status; expor a API local do painel.  
**Restrição:** Nunca enviar API_KEY ou credenciais LinkSSH no APK; não criar/consultar PIX real durante desenvolvimento; sem publicação até haver persistência, proteção contra abuso e URL HTTPS estável. Uma cobrança pendente por serial/operação; falha ambígua exige conciliação manual e não pode ser repetida automaticamente. Transições para estados terminais (`approved`, `rejected`, `cancelled`, `refunded`, `expired`) são monotônicas; exceção: `approved` continua consultável e pode virar `refunded`/`cancelled` (nunca regride para `pending`/`expired`). Recompra/reuso de pendente é por serial/operação e comprador (`cliente_hash`); valores fixos 100/200/130 espelham os planos 585/583/584. Conciliação administrativa exige `CENTRAL_ADMIN_TOKEN` (nunca no APK). Proteção do endpoint público sem segredo no APK: throttle em memória por IP/pagamento + quotas horárias no banco por serial e hash de IP (`ip_hash`); migração de schema idempotente no boot (`migrar_schema`). Hospedagem recomendada: Render Free (web service HTTPS) + Neon Postgres Free (persistente); credenciais somente em variáveis de ambiente do servidor. Criação concorrente serializada por lock no processo + índice único de `active_key` (entre processos); `X-Forwarded-For` só quando `CENTRAL_TRUST_PROXY=true` e, com `CENTRAL_TRUSTED_PROXIES`, só de IP de proxy listado. Entitlement Android: Preparação grava licença PIX persistente (serial+payment_id) antes de abrir a janela de licença de 30 min (`Protecao.abrirLicenca` exige `Licenca.estaAtiva`); Parte 2 registra liberação local por 30 min e só vale com manutenção normal ativa e sem debug; o servidor só devolve `autorizado=true` com `approved` e o app confere payment_id/serial/operação antes de liberar.

## D-008 — Canal do anúncio é WhatsApp clique-para-conversa
**Data:** 2026-12-13  
**Status:** Aprovada  
**Decisão:** A primeira campanha paga aponta para WhatsApp clique-para-conversa no número já ligado ao conector. Sem webhook do Messenger/Instagram e sem conector Graph API nesta etapa.  
**Motivo:** O bot e o conector já entregam nesse canal; conector Meta exigiria app, permissões `pages_messaging`/`instagram_manage_messages`, token de página e URL HTTPS pública antes de qualquer campanha.  
**Alternativas consideradas:** Anúncio no Messenger/Instagram DM; adiada até haver conector Meta.  
**Restrição:** Acima de ~50 conversas/dia o número fora da API oficial começa a ser bloqueado; nesse volume migrar para Cloud API.

## D-009 — Dúvida fora do catálogo transfere, mas não deixa o cliente parado
**Data:** 2026-12-13  
**Status:** Aprovada  
**Decisão:** `ATENDIMENTO_TRANSFERIR_DUVIDA=1`. A dúvida é registrada, a conversa vai para o humano e o cliente ainda recebe a pergunta da etapa; no menu, recebe a oferta completa.  
**Motivo:** Tráfego pago gera pergunta fora do catálogo e "vou confirmar" sem humano de plantão é clique pago jogado fora.  
**Restrição:** Exige atendente olhando o painel no horário da campanha.

## D-001 — Mercado Pago através do Painel Linkssh
**Data:** 2026-12-11  
**Status:** Aprovada  
**Decisão:** Usar os endpoints públicos de checkout do Painel Linkssh, sem duplicar o Access Token do Mercado Pago neste projeto.  
**Motivo:** A configuração, webhook e catálogo já existem no Painel Linkssh.  
**Alternativas consideradas:** Integração direta com a API Mercado Pago; descartada para evitar duplicação de credenciais e regras.  
**Restrição:** Não mover credenciais do Painel Linkssh para o código.

## D-002 — Cobrança após criação do teste
**Data:** 2026-12-11  
**Status:** Aprovada  
**Decisão:** Depois de criar o teste SSH, o bot gera PIX do plano pago de R$15 e envia Copia e Cola e QR.  
**Motivo:** Atendimento deve seguir automaticamente; humano só entra em falha técnica.

## D-003 — E-mail técnico opcional
**Data:** 2026-12-11  
**Status:** Aprovada  
**Decisão:** `LINKSSH_PAGAMENTO_EMAIL_FAKE=true` permite gerar e-mail técnico aleatório para APIs que exigem e-mail, sem solicitar e-mail do cliente.  
**Motivo:** O canal usado é WhatsApp e o pagamento é entregue na conversa.  
**Restrição:** A opção deve permanecer explícita na configuração; não usar e-mail fake silenciosamente quando estiver desativada.

## D-004 — Teste grátis de 3 horas
**Data:** 2026-12-11  
**Status:** Aprovada  
**Decisão:** Todas as mensagens ativas do produto usam 3 horas, não 4.  
**Motivo:** Regra atual do produto definida pelo responsável.

## D-005 — Conector WhatsApp de produção é o Node
**Data:** 2026-12-11  
**Status:** Aprovada  
**Decisão:** O conector ativo é `whatsapp-web/index.cjs` (whatsapp-web.js). Os conectores Selenium não devem rodar ao mesmo tempo.  
**Motivo:** É o processo realmente em execução; o comportamento observado (mensagens juntadas, sem imagem) vinha dele, não do Python.  
**Alternativas consideradas:** Migrar para o conector Selenium; descartada por reescrever um transporte que já está funcionando.  
**Restrição:** Qualquer mudança de formato de envio precisa ser feita também nesse arquivo.

## D-006 — QR gerado localmente
**Data:** 2026-12-11  
**Status:** Aprovada  
**Decisão:** Se o gateway não devolver `qr_code_base64`, o QR PNG é gerado localmente a partir da string PIX Copia e Cola com `segno`.  
**Motivo:** Independe do formato de resposta do Painel Linkssh e corrige conversas antigas que só têm o PIX salvo.  
**Alternativas consideradas:** Exigir base64 do gateway; descartada por não ser garantido.

## D-007 — Renovação do login de teste após pagamento
**Data:** 2026-12-12  
**Status:** Aprovada  
**Decisão:** Após o pagamento aprovado, o bot chama POST /api/usuario/renovar.php com o login do teste e envia a confirmação com esse mesmo login, senha e nova validade.  
**Motivo:** O checkout público cria um usuário novo (ex. user2308), mas o cliente deve continuar usando o login que já recebeu no teste.  
**Alternativas consideradas:** Enviar as credenciais do usuário pago; descartada por quebrar o login já em uso.  
**Restrição:** O endpoint soma 30 dias por chamada e ignora plano_id/dias; não há como definir data exata.
