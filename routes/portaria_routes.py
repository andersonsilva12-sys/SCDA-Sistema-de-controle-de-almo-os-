"""Operação de presença e chamada da lista de reserva."""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from models.exceptions import RegraNegocioError
from models.operacao_diaria import OperacaoDiaria
from models.usuario import Nutricionista, Servidor
from routes.common import exigir_perfil

portaria = Blueprint("portaria", __name__, url_prefix="/portaria")


@portaria.route("/")
@exigir_perfil(Servidor.TIPO, Nutricionista.TIPO)
def painel():
    return render_template(
        "portaria.html",
        quadro=OperacaoDiaria.abrir().painel(),
    )


@portaria.route("/presenca", methods=["POST"])
@exigir_perfil(Servidor.TIPO, Nutricionista.TIPO)
def presenca():
    try:
        OperacaoDiaria.abrir().confirmar_presenca(
            request.form.get("aluno_id", ""), OperacaoDiaria.agora()
        )
        flash("Presença registrada.", "success")
    except RegraNegocioError as erro:
        flash(str(erro), "danger")
    return redirect(url_for("portaria.painel"))


@portaria.route("/liberar-vaga", methods=["POST"])
@exigir_perfil(Servidor.TIPO, Nutricionista.TIPO)
def liberar_vaga():
    try:
        convocado = OperacaoDiaria.abrir().liberar_vaga_por_nao_comparecimento(
            request.form.get("aluno_id", ""), OperacaoDiaria.agora()
        )
        mensagem = (
            "Vaga liberada e próxima pessoa da reserva convocada."
            if convocado
            else "Vaga liberada; a lista de espera está vazia."
        )
        flash(mensagem, "success")
    except RegraNegocioError as erro:
        flash(str(erro), "danger")
    return redirect(url_for("portaria.painel"))
