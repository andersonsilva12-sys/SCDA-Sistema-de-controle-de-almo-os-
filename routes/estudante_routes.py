"""Painel e ações dos perfis estudantis."""

from flask import Blueprint, flash, redirect, render_template, url_for

from models.exceptions import RegraNegocioError
from models.operacao_diaria import OperacaoDiaria
from models.usuario import Bolsista, NaoBolsista
from routes.common import exigir_perfil, usuario_atual

estudante = Blueprint("estudante", __name__, url_prefix="/estudante")


@estudante.route("/")
@exigir_perfil(Bolsista.TIPO, NaoBolsista.TIPO)
def painel():
    usuario = usuario_atual()
    operacao = OperacaoDiaria.abrir()
    quadro = operacao.painel()
    situacao = operacao.situacao_aluno(usuario.id)
    return render_template(
        "painel_estudante.html", usuario=usuario, quadro=quadro, situacao=situacao
    )


@estudante.route("/ausencia", methods=["POST"])
@exigir_perfil(Bolsista.TIPO)
def avisar_ausencia():
    try:
        OperacaoDiaria.abrir().avisar_ausencia(
            usuario_atual().id, OperacaoDiaria.agora()
        )
        flash("Aviso registrado. Sua vaga foi liberada para outro estudante.", "success")
    except RegraNegocioError as erro:
        flash(str(erro), "danger")
    return redirect(url_for("estudante.painel"))


@estudante.route("/inscricao", methods=["POST"])
@exigir_perfil(NaoBolsista.TIPO)
def inscrever():
    try:
        status = OperacaoDiaria.abrir().inscrever(
            usuario_atual().id, OperacaoDiaria.agora()
        )
        mensagem = (
            "Vaga confirmada para hoje."
            if status == "confirmado"
            else "Inscrição registrada na lista de espera."
        )
        flash(mensagem, "success")
    except RegraNegocioError as erro:
        flash(str(erro), "danger")
    return redirect(url_for("estudante.painel"))
