# Especificação Funcional e Técnica — VendaLimpa (v1.0)

## 1. Propósito
Portal web para ingestão, validação de qualidade e análise de vendas de pequeno comércio.
Garante que registros inválidos ou duplicados não contaminem a base analítica.

## 2. Personas e Atores
- **Ana (Dona do Comércio):** Sobe planilhas diárias de vendas e acompanha faturamento e produtos mais vendidos.
- **Lucas (Analista de Dados Júnior):** Audita registros barrados na quarentena, monitora a taxa de qualidade dos dados e exporta a base limpa para Excel/Power BI.

## 3. Requisitos Funcionais (RF)
- **RF01 — Ingestão de CSV:** Permitir upload de planilha `.csv` (delimitador `,` ou `;`, UTF-8 ou Latin-1).
- **RF02 — Lançamento Manual:** Permitir cadastro unitário de venda pela interface web, passando pelas mesmas regras de qualidade.
- **RF03 — Portão de Qualidade (*Quality Gate*):** Validar cada registro antes da gravação, separando linhas válidas (`vendas`) de inválidas (`vendas_rejeitadas`) com registro do motivo.
- **RF04 — Auditoria e Quarentena:** Listar histórico de lotes processados (`lotes_ingestao`) e detalhar registros rejeitados com motivo do erro.
- **RF05 — Dashboard Analítico (SQL):** Exibir KPIs (faturamento, pedidos válidos, ticket médio, taxa de qualidade %) e gráficos calculados via consultas SQL.
- **RF06 — Exportação da Base Limpa:** Permitir download da tabela validada `vendas` em CSV compatível com Excel.

## 4. Requisitos Não Funcionais (RNF)
- **RNF01 — Arquitetura Modular:** Separação estrita em camadas (Apresentação -> Serviço de Qualidade -> Repositório SQL -> PostgreSQL).
- **RNF02 — Segurança de Credenciais:** Conexão com banco via variável de ambiente `DATABASE_URL`; zero senhas no código.
- **RNF03 — Consultas Parametrizadas:** Prevenção contra SQL Injection usando placeholders `%s` do driver `psycopg`.
- **RNF04 — Observabilidade Básica:** Endpoint `GET /health` retornando status da aplicação e conectividade com o banco.

## 5. Regras de Negócio (RN)
- **RN01 — Campos Obrigatórios:** `codigo_pedido`, `data_venda`, `produto`, `categoria`, `quantidade` e `valor_unitario` não podem ser vazios.
- **RN02 — Data Válida:** Aceitar `AAAA-MM-DD` ou `DD/MM/AAAA`, normalizando para tipo `DATE` no PostgreSQL.
- **RN03 — Valores Positivos:** `quantidade` deve ser inteiro `> 0` e `valor_unitario` numérico `> 0`.
- **RN04 — Idempotência de Pedido:** `codigo_pedido` já existente no banco ou repetido no mesmo lote vai para quarentena sem duplicar faturamento.

## 6. Critérios de Aceitação (CT)
- **CT01:** Enviar CSV com linha válida -> registro salvo em `vendas`, KPI atualizado.
- **CT02:** Enviar linha com preço `<= 0` ou letra -> registro barrado em `vendas_rejeitadas` com motivo explícito.
- **CT03:** Enviar data inválida (ex.: `31/02/2026`) -> barrado em quarentena.
- **CT04:** Reenviar o mesmo `codigo_pedido` -> bloqueado pela RN04 sem erro 500 e sem duplicar venda.
- **CT05:** Acessar `/health` com banco ativo -> HTTP 200 `{ "status": "ok", "database": "connected" }`.