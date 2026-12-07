import csv
import io
import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


COLUNAS_OBRIGATORIAS = {
    "codigo_pedido",
    "data_venda",
    "produto",
    "categoria",
    "quantidade",
    "valor_unitario",
}


@dataclass
class VendaValida:
    codigo_pedido: str
    data_venda: date
    produto: str
    categoria: str
    quantidade: int
    valor_unitario: Decimal
    valor_total: Decimal


@dataclass
class VendaRejeitada:
    numero_linha: int
    codigo_pedido_bruto: str
    conteudo_bruto: str
    motivo_erro: str


def _parse_data(texto: str) -> date:
    """Aceita datas nos formatos ISO (AAAA-MM-DD) ou brasileiro (DD/MM/AAAA)."""
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise ValueError("data_venda inválida (use AAAA-MM-DD ou DD/MM/AAAA)")


def _parse_decimal(texto: str) -> Decimal:
    """Converte preço aceitando vírgula ou ponto decimal (ex.: '15,90' ou '1.250,90')."""
    limpo = texto.replace("R$", "").replace(" ", "").strip()
    if not limpo:
        raise ValueError("valor_unitario vazio")

    # Trata formato brasileiro (ponto de milhar + vírgula decimal)
    if "," in limpo and "." in limpo:
        if limpo.rfind(",") > limpo.rfind("."):
            limpo = limpo.replace(".", "").replace(",", ".")
        else:
            limpo = limpo.replace(",", "")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")

    try:
        valor = Decimal(limpo).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise ValueError("valor_unitario não numérico")

    if valor <= 0:
        raise ValueError("valor_unitario deve ser maior que zero")
    return valor


def _parse_inteiro_positivo(texto: str) -> int:
    try:
        qtd = int(texto)
    except ValueError:
        raise ValueError("quantidade deve ser um número inteiro")
    if qtd <= 0:
        raise ValueError("quantidade deve ser maior que zero")
    return qtd


def validar_linhas(
    linhas_brutas: list[dict],
    codigos_existentes: set[str],
    linha_inicial: int = 1,
) -> tuple[list[VendaValida], list[VendaRejeitada], int]:
    """
    Aplica as regras RN01–RN04 em um conjunto de registros.
    Retorna (validas, rejeitadas, total_lidas).
    """
    validas: list[VendaValida] = []
    rejeitadas: list[VendaRejeitada] = []
    codigos_vistos_lote: set[str] = set()
    total_lidas = 0

    for indice, bruto in enumerate(linhas_brutas, start=linha_inicial):
        # Normaliza nomes das colunas e limpa espaços nas extremidades
        linha = {
            (k.strip().lower() if k else "_extra"): (v.strip() if isinstance(v, str) else "")
            for k, v in bruto.items()
        }

        # Ignora linhas completamente em branco no fim do CSV
        if all(valor == "" for valor in linha.values()):
            continue

        total_lidas += 1
        erros: list[str] = []

        codigo = linha.get("codigo_pedido", "")
        data_str = linha.get("data_venda", "")
        produto = linha.get("produto", "")
        categoria = linha.get("categoria", "")
        qtd_str = linha.get("quantidade", "")
        valor_str = linha.get("valor_unitario", "")

        # RN01: Campos obrigatórios
        for campo, valor in (
            ("codigo_pedido", codigo),
            ("data_venda", data_str),
            ("produto", produto),
            ("categoria", categoria),
            ("quantidade", qtd_str),
            ("valor_unitario", valor_str),
        ):
            if not valor:
                erros.append(f"'{campo}' obrigatório")

        # RN04: Idempotência (não duplicar pedido nem no lote nem no banco)
        if codigo:
            if codigo in codigos_existentes or codigo in codigos_vistos_lote:
                erros.append("codigo_pedido duplicado")

        # RN02: Data válida
        data_ok = None
        if data_str:
            try:
                data_ok = _parse_data(data_str)
            except ValueError as err:
                erros.append(str(err))

        # RN03: Quantidade e valor unitário positivos
        qtd_ok = None
        if qtd_str:
            try:
                qtd_ok = _parse_inteiro_positivo(qtd_str)
            except ValueError as err:
                erros.append(str(err))

        valor_ok = None
        if valor_str:
            try:
                valor_ok = _parse_decimal(valor_str)
            except ValueError as err:
                erros.append(str(err))

        if erros:
            rejeitadas.append(
                VendaRejeitada(
                    numero_linha=indice,
                    codigo_pedido_bruto=codigo[:100],
                    conteudo_bruto=json.dumps(linha, ensure_ascii=False),
                    motivo_erro="; ".join(erros),
                )
            )
        else:
            codigos_vistos_lote.add(codigo)
            valor_total = (valor_ok * qtd_ok).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            validas.append(
                VendaValida(
                    codigo_pedido=codigo,
                    data_venda=data_ok,
                    produto=produto,
                    categoria=categoria,
                    quantidade=qtd_ok,
                    valor_unitario=valor_ok,
                    valor_total=valor_total,
                )
            )

    return validas, rejeitadas, total_lidas


def decodificar_e_validar_csv(
    conteudo_bytes: bytes,
    codigos_existentes: set[str],
) -> tuple[list[VendaValida], list[VendaRejeitada], int]:
    """Decodifica bytes do CSV (UTF-8 ou Latin-1), detecta separador e valida."""
    texto = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            texto = conteudo_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if texto is None or not texto.strip():
        raise ValueError("Arquivo vazio ou com codificação ilegível.")

    primeira_linha = next((ln for ln in texto.splitlines() if ln.strip()), "")
    delimitador = ";" if primeira_linha.count(";") > primeira_linha.count(",") else ","

    leitor = csv.DictReader(io.StringIO(texto), delimiter=delimitador)
    if not leitor.fieldnames:
        raise ValueError("Cabeçalho do CSV não encontrado.")

    colunas_arquivo = {col.strip().lower() for col in leitor.fieldnames if col}
    faltantes = COLUNAS_OBRIGATORIAS - colunas_arquivo
    if faltantes:
        raise ValueError(
            "Colunas obrigatórias ausentes no CSV: " + ", ".join(sorted(faltantes))
        )

    # Linha 1 é o cabeçalho; os dados começam na linha 2
    return validar_linhas(list(leitor), codigos_existentes, linha_inicial=2)