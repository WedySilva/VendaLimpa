import os
from dotenv import load_dotenv
from flask import Flask
from app.db import init_db
from app.api.routes import main_bp


def create_app() -> Flask:
    load_dotenv()

    app = Flask(__name__, template_folder="templates")
    app.secret_key = os.environ.get("SECRET_KEY", "vendalimpa-chave-academica-local")

    # Filtro customizado para formatar moeda em Real (R$ 1.250,50) nos templates HTML
    @app.template_filter("brl")
    def format_brl(value) -> str:
        numero = float(value or 0)
        texto = f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"R$ {texto}"

    # Cria tabelas no PostgreSQL se ainda não existirem
    if os.environ.get("DATABASE_URL"):
        init_db()

    app.register_blueprint(main_bp)
    return app