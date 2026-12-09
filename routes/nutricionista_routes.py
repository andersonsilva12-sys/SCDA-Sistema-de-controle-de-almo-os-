"""Painel administrativo e curadoria da nutricionista."""

from datetime import datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for

from models.exceptions import RegraNegocioError
from models.operacao_diaria import OperacaoDiaria
from models.usuario import (
    Bolsista,
    NaoBolsista,
    Nutricionista,
    Servidor,
    Usuario,
)
from routes.common import exigir_perfil

nutricionista = Blueprint(
    "nutricionista", __name__, url_prefix="/nutricionista"
)


@nutricionista.route("/")
@exigir_perfil(Nutricionista.TIPO)
def painel():
    operacao = OperacaoDiaria.abrir()
    return render_template(
        "painel_nutricionista.html",
        quadro=operacao.painel(),
        estudantes=Usuario.listar_todos(Bolsista.TIPO)
        + Usuario.listar_todos(NaoBolsista.TIPO),
        agora_simulado=OperacaoDiaria.agora(),
        simulado=OperacaoDiaria.obter_horario_simulado(),
    )


@nutricionista.route("/cadastros", methods=["GET", "POST"])
@exigir_perfil(Nutricionista.TIPO)
def cadastros():
    if request.method == "POST":
        try:
            nome = request.form.get("nome", "")
            matricula = request.form.get("matricula", "")
            email = request.form.get("email", "")
            senha = request.form.get("senha", "")
            tipo = request.form.get("tipo")
            if tipo == Bolsista.TIPO:
                usuario = Bolsista(nome, matricula, email)
            elif tipo == NaoBolsista.TIPO:
                usuario = NaoBolsista(
                    nome,
                    matricula,
                    email,
                    vulnerabilidade=request.form.get("vulnerabilidade") == "on",
                    observacao_vulnerabilidade=request.form.get(
                        "observacao_vulnerabilidade", ""
                    ),
                )
            elif tipo == Servidor.TIPO:
                usuario = Servidor(
                    nome,
                    matricula,
                    email,
                    setor=request.form.get("setor", "Portaria"),
                )
            else:
                raise RegraNegocioError("Selecione um tipo de cadastro válido.")
            usuario.definir_senha(senha)
            usuario.salvar()
            flash(f"Cadastro de {usuario.nome} realizado.", "success")
            return redirect(url_for("nutricionista.cadastros"))
        except RegraNegocioError as erro:
            flash(str(erro), "danger")
    return render_template(
        "cadastros.html",
        usuarios=Usuario.listar_todos(),
    )


@nutricionista.route("/vagas", methods=["POST"])
@exigir_perfil(Nutricionista.TIPO)
def vagas():
    try:
        quantidade = int(request.form.get("vagas_extras", "0"))
        OperacaoDiaria.abrir().definir_vagas_extras(
            quantidade, OperacaoDiaria.agora()
        )
        flash(f"{quantidade} vaga(s) extra(s) definidas para hoje.", "success")
    except (ValueError, RegraNegocioError) as erro:
        flash(str(erro) or "Informe uma quantidade inteira válida.", "danger")
    return redirect(url_for("nutricionista.painel"))


@nutricionista.route("/curadoria", methods=["POST"])
@exigir_perfil(Nutricionista.TIPO)
def curadoria():
    try:
        OperacaoDiaria.abrir().curar(
            request.form.get("recusar_id", ""),
            request.form.get("aprovar_id") or None,
        )
        flash("Curadoria aplicada; a vaga foi redistribuída.", "success")
    except RegraNegocioError as erro:
        flash(str(erro), "danger")
    return redirect(url_for("nutricionista.painel"))


@nutricionista.route("/bloqueio", methods=["POST"])
@exigir_perfil(Nutricionista.TIPO)
def editar_bloqueio():
    try:
        data_texto = request.form.get("bloqueado_ate", "").strip()
        data_liberacao = (
            datetime.combine(datetime.strptime(data_texto, "%Y-%m-%d").date(), datetime.min.time())
            if data_texto
            else None
        )
        Usuario.atualizar_bloqueio(request.form.get("aluno_id", ""), data_liberacao)
        flash("Data de desbloqueio atualizada.", "success")
    except (ValueError, RegraNegocioError) as erro:
        flash(str(erro) or "Informe uma data válida.", "danger")
    return redirect(url_for("nutricionista.painel"))


@nutricionista.route("/simulador", methods=["POST"])
@exigir_perfil(Nutricionista.TIPO)
def simulador():
    try:
        valor = (
            ""
            if request.form.get("reset_simulador")
            else request.form.get("simulated_at", "").strip()
        )
        data_simulada = datetime.fromisoformat(valor) if valor else None
        OperacaoDiaria.configurar_horario_simulado(data_simulada)
        flash(
            "Horário simulado atualizado."
            if data_simulada
            else "Relógio real do sistema restaurado.",
            "success",
        )
    except ValueError:
        flash("Informe data e horário válidos.", "danger")
    return redirect(url_for("nutricionista.painel"))


@nutricionista.route("/encerrar", methods=["POST"])
@exigir_perfil(Nutricionista.TIPO)
def encerrar_turno():
    try:
        resultado = OperacaoDiaria.abrir().encerrar_turno(OperacaoDiaria.agora())
        flash(
            f"Turno encerrado. {resultado['faltas']} falta(s) registrada(s); "
            f"{resultado['bloqueios']} bloqueio(s) automático(s).",
            "success",
        )
    except RegraNegocioError as erro:
        flash(str(erro), "danger")
    return redirect(url_for("nutricionista.painel"))
