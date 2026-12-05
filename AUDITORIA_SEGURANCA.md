# Auditoria e correções de segurança — Junior WhatsApp AI

## Correções implementadas nesta versão

| Área | Implementação |
|---|---|
| Webhook da Meta | Validação HMAC SHA-256 com comparação em tempo constante |
| Token de verificação | Falha fechada quando `WHATSAPP_VERIFY_TOKEN` está ausente |
| Corpo do webhook | Limite de tamanho aplicado durante a leitura do corpo |
| Payload | Validação do JSON e da estrutura básica do evento |
| Requisições | Rate limit local para webhook e chat de teste |
| Mensagens duplicadas | Cache local de IDs com expiração e liberação em caso de falha |
| Chat de teste | Exige `CHAT_API_TOKEN` por cabeçalho `X-API-Key` |
| Entrada | Limites de tamanho e validação do histórico do chat |
| Erros | Respostas genéricas sem detalhes internos para o cliente |
| Logs | Exceções registradas no servidor sem retornar stack trace ao usuário |
| Docker | Processo executado com usuário sem privilégios |
| Arquivos | `.gitignore` e `.dockerignore` para reduzir publicação acidental de segredos e ambientes locais |

## Testes executados

Comando: `python -m unittest discover -s tests -v`

Resultado: **15 testes aprovados** (mais os de fila, que exigem `fakeredis`).

Os testes cobrem assinatura HMAC válida/inválida, falha fechada do token do webhook,
limite de requisições, deduplicação e rejeição de acesso ao chat sem chave válida.
Também foi executada compilação de sintaxe Python com `compileall`.

## Riscos ainda não resolvidos / requisitos para produção

1. **Rate limit e deduplicação são locais à instância.** Reiniciar o processo apaga o estado e múltiplos workers não compartilham os dados. Usar Redis para rate limit e Redis/PostgreSQL com restrição única para idempotência.
2. **Não há fila durável.** O webhook processa mensagens sequencialmente. Para produção, usar fila, retentativas e confirmação de processamento.
3. **Não há banco de dados de conversas/clientes.** Implementar política de retenção, controle de acesso, criptografia e atendimento à LGPD conforme os dados armazenados.
4. **O chat de teste é ferramenta local.** Deve ser iniciado com `--host 127.0.0.1`, não publicado diretamente na internet.
5. **HTTPS e proxy reverso continuam necessários.** Configure TLS, firewall e cabeçalhos de proxy apenas para IPs confiáveis.
6. **Credenciais reais não foram fornecidas para teste.** É necessário preencher `.env` com segredos próprios e verificar a configuração do aplicativo Meta.
7. **A segurança do modelo não é garantida apenas pelo prompt.** Não permita que o LLM execute ações privilegiadas sem validação e autorização no servidor.
8. **Transferência humana ainda depende de integração externa.** As instruções das skills não criam, sozinhas, um ticket ou transferência operacional.

## Antes de colocar no ar

- Gere tokens aleatórios fortes e exclusivos.
- Nunca envie `.env` para Git ou para o pacote público.
- Configure uma versão real e suportada em `GRAPH_API_VERSION`.
- Configure o segredo de assinatura da Meta e confirme o webhook no painel Meta.
- Use HTTPS, firewall e proxy reverso confiável.
- Adote Redis/PostgreSQL e fila de mensagens antes de atender volume real.
- Execute os testes em ambiente de homologação com credenciais de teste.

## Escopo

Esta é uma revisão estática acompanhada de testes unitários locais. Não é pentest,
scanner de dependências, revisão de infraestrutura, teste de carga ou certificação
formal de segurança. Não foi possível validar credenciais, conta Meta, Ollama remoto
ou ambiente de hospedagem porque esses acessos não foram fornecidos.

## Atualização (28/11/2026)

- `.env` agora é lido por caminho fixo (raiz do projeto) em `app/main.py`, `app/services.py` e `chat_app.py`.
  Antes, a API iniciada por `uvicorn app.main:app` não lia o `.env`: webhook respondia 503 e a geocodificação ficava desativada.
- Chat de teste ganhou versão para Cloudflare Workers (`cloudflare/junior-chat`): chave obrigatória em secret,
  comparação em tempo constante, validação do corpo e limite por IP (aproximado, por instância).
- Pendência: `send_whatsapp` apenas registra aviso e retorna quando as credenciais da Meta estão incompletas;
  o job é confirmado e a resposta se perde. Em produção, prefira falhar para acionar a retentativa.
