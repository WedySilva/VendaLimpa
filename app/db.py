import os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row


def get_database_url() -> str:
    """Lê a URL do PostgreSQL da variável de ambiente e normaliza o prefixo."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError(
            "Variável DATABASE_URL não definida. Configure o arquivo .env ou o painel do Render."
        )
    # Alguns provedores entregam 'postgres://', mas o driver espera 'postgresql://'
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def get_connection() -> psycopg.Connection:
    """Abre conexão com PostgreSQL retornando linhas como dicionários."""
    return psycopg.connect(get_database_url(), row_factory=dict_row)


def init_db() -> None:
    """Executa o schema.sql de forma idempotente na inicialização da aplicação."""
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    schema_sql = schema_path.read_text(encoding="utf-8")

    with get_connection() as conn:
        with conn.cursor() as cur:
            # Lock consultivo evita condição de corrida caso dois processos iniciem juntos
            cur.execute("SELECT pg_advisory_xact_lock(90210);")
            cur.execute(schema_sql)