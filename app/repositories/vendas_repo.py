import json
from app.db import get_connection
from app.services.quality_gate import VendaValida, VendaRejeitada


def buscar_codigos_existentes() -> set[str]:
    """Retorna os códigos de pedido já gravados para checar idempotência."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT codigo_pedido FROM vendas;")
            return {row["codigo_pedido"] for row in cur.fetchall()}


def registrar_lote(
    origem: str,
    nome_arquivo: str,
    total_linhas: int,
    validas: list[VendaValida],
    rejeitadas: list[VendaRejeitada],
) -> tuple[int, int, int]:
    """
    Grava lote, vendas válidas e rejeitadas na mesma transação atômica.
    Retorna (lote_id, qtd_aceitas_efetivas, qtd_rejeitadas_efetivas).
    """
    rejeitadas_finais = list(rejeitadas)
    aceitas_efetivas = 0

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO lotes_ingestao (origem, nome_arquivo, total_linhas)
                VALUES (%s, %s, %s)
                RETURNING id;
                """,
                (origem, nome_arquivo, total_linhas),
            )
            lote_id = cur.fetchone()["id"]

            for idx, v in enumerate(validas, start=1):
                cur.execute(
                    """
                    INSERT INTO vendas (
                        lote_id, codigo_pedido, data_venda, produto,
                        categoria, quantidade, valor_unitario, valor_total
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (codigo_pedido) DO NOTHING
                    RETURNING id;
                    """,
                    (
                        lote_id,
                        v.codigo_pedido,
                        v.data_venda,
                        v.produto,
                        v.categoria,
                        v.quantidade,
                        v.valor_unitario,
                        v.valor_total,
                    ),
                )
                inserido = cur.fetchone()
                if inserido:
                    aceitas_efetivas += 1
                else:
                    # Proteção extra contra concorrência simultânea
                    rejeitadas_finais.append(
                        VendaRejeitada(
                            numero_linha=idx,
                            codigo_pedido_bruto=v.codigo_pedido,
                            conteudo_bruto=json.dumps(
                                {
                                    "codigo_pedido": v.codigo_pedido,
                                    "produto": v.produto,
                                    "valor_total": str(v.valor_total),
                                },
                                ensure_ascii=False,
                            ),
                            motivo_erro="codigo_pedido duplicado (concorrência no banco)",
                        )
                    )

            for r in rejeitadas_finais:
                cur.execute(
                    """
                    INSERT INTO vendas_rejeitadas (
                        lote_id, numero_linha, codigo_pedido_bruto,
                        conteudo_bruto, motivo_erro
                    )
                    VALUES (%s, %s, %s, %s, %s);
                    """,
                    (
                        lote_id,
                        r.numero_linha,
                        r.codigo_pedido_bruto,
                        r.conteudo_bruto,
                        r.motivo_erro,
                    ),
                )

            cur.execute(
                """
                UPDATE lotes_ingestao
                SET linhas_aceitas = %s, linhas_rejeitadas = %s
                WHERE id = %s;
                """,
                (aceitas_efetivas, len(rejeitadas_finais), lote_id),
            )

    return lote_id, aceitas_efetivas, len(rejeitadas_finais)


def obter_dashboard_sql() -> dict:
    """Executa consultas analíticas em SQL para alimentar KPIs e gráficos."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            # KPIs gerais das vendas limpas
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total_pedidos,
                    COALESCE(SUM(quantidade), 0) AS itens_vendidos,
                    COALESCE(SUM(valor_total), 0) AS faturamento_total,
                    COALESCE(AVG(valor_total), 0) AS ticket_medio
                FROM vendas;
                """
            )
            kpis_vendas = cur.fetchone()

            # Taxa de qualidade dos dados acumulada nos lotes
            cur.execute(
                """
                SELECT
                    COALESCE(SUM(total_linhas), 0) AS total_linhas,
                    COALESCE(SUM(linhas_aceitas), 0) AS linhas_aceitas,
                    COALESCE(SUM(linhas_rejeitadas), 0) AS linhas_rejeitadas,
                    CASE
                        WHEN COALESCE(SUM(total_linhas), 0) = 0 THEN 100.0
                        ELSE ROUND((SUM(linhas_aceitas)::NUMERIC / SUM(total_linhas)) * 100, 1)
                    END AS taxa_qualidade
                FROM lotes_ingestao;
                """
            )
            kpis_qualidade = cur.fetchone()

            # Faturamento por categoria
            cur.execute(
                """
                SELECT
                    categoria,
                    SUM(valor_total) AS receita,
                    SUM(quantidade) AS unidades
                FROM vendas
                GROUP BY categoria
                ORDER BY receita DESC;
                """
            )
            por_categoria = [
                {
                    "categoria": row["categoria"],
                    "receita": float(row["receita"]),
                    "unidades": int(row["unidades"]),
                }
                for row in cur.fetchall()
            ]

            # Evolução diária de vendas
            cur.execute(
                """
                SELECT
                    data_venda,
                    SUM(valor_total) AS receita
                FROM vendas
                GROUP BY data_venda
                ORDER BY data_venda ASC;
                """
            )
            evolucao_diaria = [
                {
                    "data": row["data_venda"].strftime("%d/%m/%Y"),
                    "receita": float(row["receita"]),
                }
                for row in cur.fetchall()
            ]

            # Top 5 produtos por faturamento
            cur.execute(
                """
                SELECT
                    produto,
                    categoria,
                    SUM(quantidade) AS unidades,
                    SUM(valor_total) AS receita
                FROM vendas
                GROUP BY produto, categoria
                ORDER BY receita DESC
                LIMIT 5;
                """
            )
            top_produtos = cur.fetchall()

            # Últimas 10 vendas válidas
            cur.execute(
                """
                SELECT
                    codigo_pedido, data_venda, produto, categoria,
                    quantidade, valor_unitario, valor_total
                FROM vendas
                ORDER BY data_venda DESC, id DESC
                LIMIT 10;
                """
            )
            ultimas_vendas = cur.fetchall()

    return {
        "kpis": {
            "total_pedidos": int(kpis_vendas["total_pedidos"]),
            "itens_vendidos": int(kpis_vendas["itens_vendidos"]),
            "faturamento_total": float(kpis_vendas["faturamento_total"]),
            "ticket_medio": float(kpis_vendas["ticket_medio"]),
            "taxa_qualidade": float(kpis_qualidade["taxa_qualidade"]),
            "linhas_rejeitadas": int(kpis_qualidade["linhas_rejeitadas"]),
        },
        "por_categoria": por_categoria,
        "evolucao_diaria": evolucao_diaria,
        "top_produtos": top_produtos,
        "ultimas_vendas": ultimas_vendas,
    }


def listar_auditoria_quarentena() -> tuple[list[dict], list[dict]]:
    """Lista os lotes processados e os registros barrados em quarentena."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, origem, nome_arquivo, total_linhas,
                       linhas_aceitas, linhas_rejeitadas, criado_em
                FROM lotes_ingestao
                ORDER BY id DESC
                LIMIT 30;
                """
            )
            lotes = cur.fetchall()

            cur.execute(
                """
                SELECT r.id, r.lote_id, l.nome_arquivo, r.numero_linha,
                       r.codigo_pedido_bruto, r.conteudo_bruto,
                       r.motivo_erro, r.criado_em
                FROM vendas_rejeitadas r
                JOIN lotes_ingestao l ON l.id = r.lote_id
                ORDER BY r.id DESC
                LIMIT 100;
                """
            )
            rejeitadas = cur.fetchall()

    return lotes, rejeitadas


def listar_todas_vendas_limpas() -> list[dict]:
    """Consulta completa para exportação em CSV limpo."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT codigo_pedido, data_venda, produto, categoria,
                       quantidade, valor_unitario, valor_total
                FROM vendas
                ORDER BY data_venda DESC, id DESC;
                """
            )
            return cur.fetchall()


def verificar_saude_banco() -> bool:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1;")
            return cur.fetchone() is not None