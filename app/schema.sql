-- Registro de cada envio de CSV ou cadastro manual
CREATE TABLE IF NOT EXISTS lotes_ingestao (
    id SERIAL PRIMARY KEY,
    origem VARCHAR(30) NOT NULL,
    nome_arquivo VARCHAR(255) NOT NULL,
    total_linhas INTEGER NOT NULL DEFAULT 0,
    linhas_aceitas INTEGER NOT NULL DEFAULT 0,
    linhas_rejeitadas INTEGER NOT NULL DEFAULT 0,
    criado_em TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Camada limpa: somente registros aprovados pelo Quality Gate
CREATE TABLE IF NOT EXISTS vendas (
    id SERIAL PRIMARY KEY,
    lote_id INTEGER NOT NULL REFERENCES lotes_ingestao(id) ON DELETE CASCADE,
    codigo_pedido VARCHAR(50) NOT NULL UNIQUE,
    data_venda DATE NOT NULL,
    produto VARCHAR(120) NOT NULL,
    categoria VARCHAR(80) NOT NULL,
    quantidade INTEGER NOT NULL CHECK (quantidade > 0),
    valor_unitario NUMERIC(12, 2) NOT NULL CHECK (valor_unitario > 0),
    valor_total NUMERIC(12, 2) NOT NULL CHECK (valor_total > 0),
    criado_em TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Quarentena (Dead-letter): linhas barradas e o motivo exato da falha
CREATE TABLE IF NOT EXISTS vendas_rejeitadas (
    id SERIAL PRIMARY KEY,
    lote_id INTEGER NOT NULL REFERENCES lotes_ingestao(id) ON DELETE CASCADE,
    numero_linha INTEGER NOT NULL,
    codigo_pedido_bruto VARCHAR(100),
    conteudo_bruto TEXT NOT NULL,
    motivo_erro VARCHAR(255) NOT NULL,
    criado_em TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);