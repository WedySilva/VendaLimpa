import csv
import io
from flask import Blueprint, Response, flash, jsonify, redirect, render_template, request, url_for
from app.repositories import vendas_repo
from app.services.quality_gate import decodificar_e_validar_csv, validar_linhas

main_bp = Blueprint("main", __name__)


@main_bp.get("/")
def index():
    dados = vendas_repo.obter_dashboard_sql()
    return render_template("index.html", **dados)


@main_bp.post("/upload")
def upload_csv():
    arquivo = request.files.get("arquivo_csv")
    if not arquivo or not arquivo.filename:
        flash("Selecione um arquivo .csv antes de enviar.", "warning")
        return redirect(url_for("main.index"))

    if not arquivo.filename.lower().endswith(".csv"):
        flash("Formato inválido. Envie apenas arquivos com extensão .csv.", "danger")
        return redirect(url_for("main.index"))

    try:
        codigos_existentes = vendas_repo.buscar_codigos_existentes()
        validas, rejeitadas, total_lidas = decodificar_e_validar_csv(
            arquivo.read(), codigos_existentes
        )
    except ValueError as err:
        flash(f"Erro na estrutura do CSV: {err}", "danger")
        return redirect(url_for("main.index"))

    if total_lidas == 0:
        flash("O arquivo CSV não contém linhas de dados.", "warning")
        return redirect(url_for("main.index"))

    lote_id, aceitas, barradas = vendas_repo.registrar_lote(
        origem="CSV",
        nome_arquivo=arquivo.filename,
        total_linhas=total_lidas,
        validas=validas,
        rejeitadas=rejeitadas,
    )

    tipo_alerta = "success" if barradas == 0 else "warning"
    flash(
        f"Lote #{lote_id} processado: {aceitas} venda(s) aceita(s) e {barradas} enviada(s) para quarentena.",
        tipo_alerta,
    )
    return redirect(url_for("main.index"))


@main_bp.post("/vendas/manual")
def cadastro_manual():
    registro = {
        "codigo_pedido": request.form.get("codigo_pedido", ""),
        "data_venda": request.form.get("data_venda", ""),
        "produto": request.form.get("produto", ""),
        "categoria": request.form.get("categoria", ""),
        "quantidade": request.form.get("quantidade", ""),
        "valor_unitario": request.form.get("valor_unitario", ""),
    }

    codigos_existentes = vendas_repo.buscar_codigos_existentes()
    validas, rejeitadas, total_lidas = validar_linhas([registro], codigos_existentes)

    _, aceitas, barradas = vendas_repo.registrar_lote(
        origem="MANUAL",
        nome_arquivo="cadastro_manual_web",
        total_linhas=total_lidas,
        validas=validas,
        rejeitadas=rejeitadas,
    )

    if aceitas == 1:
        flash("Venda validada e registrada com sucesso no banco!", "success")
    else:
        motivo = rejeitadas[0].motivo_erro if rejeitadas else "Conflito de registro"
        flash(f"Registro enviado para quarentena. Motivo: {motivo}", "danger")

    return redirect(url_for("main.index"))


@main_bp.get("/quarentena")
def quarentena():
    lotes, rejeitadas = vendas_repo.listar_auditoria_quarentena()
    return render_template("quarentena.html", lotes=lotes, rejeitadas=rejeitadas)


@main_bp.get("/exportar-limpo")
def exportar_limpo():
    vendas = vendas_repo.listar_todas_vendas_limpas()

    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";")
    escritor.writerow(
        ["codigo_pedido", "data_venda", "produto", "categoria", "quantidade", "valor_unitario", "valor_total"]
    )
    for v in vendas:
        escritor.writerow(
            [
                v["codigo_pedido"],
                v["data_venda"].strftime("%Y-%m-%d"),
                v["produto"],
                v["categoria"],
                v["quantidade"],
                str(v["valor_unitario"]).replace(".", ","),
                str(v["valor_total"]).replace(".", ","),
            ]
        )

    csv_bytes = ("\ufeff" + saida.getvalue()).encode("utf-8")
    return Response(
        csv_bytes,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=vendas_limpas.csv"},
    )


@main_bp.get("/api/v1/metricas")
def api_metricas():
    dados = vendas_repo.obter_dashboard_sql()
    return jsonify(
        {
            "kpis": dados["kpis"],
            "por_categoria": dados["por_categoria"],
            "evolucao_diaria": dados["evolucao_diaria"],
        }
    )


@main_bp.get("/health")
def health():
    try:
        ok = vendas_repo.verificar_saude_banco()
        if ok:
            return jsonify({"status": "ok", "database": "connected"}), 200
    except Exception:
        pass
    return jsonify({"status": "error", "database": "disconnected"}), 503