
"""Login rápido, navegação inicial e encerramento de sessão."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from models.exceptions import RegraNegocioError
from models.operacao_diaria import OperacaoDiaria
from models.usuario import Usuario

auth = Blueprint("auth", __name__)


@auth.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        matricula = request.form.get("matricula", "").strip()
        senha = request.form.get("senha", "")

        try:
            usuario = Usuario.buscar_por_matricula(matricula)

            # Diagnóstico temporário
            print("===== DEBUG LOGIN =====")
            print("Matrícula recebida:", repr(matricula))
            print("Perfil recebido:", repr(request.form.get("perfil")))
            print("Usuário encontrado:", usuario is not None)
            print("Perfil no banco:", getattr(usuario, "tipo", None))
            print(
                "Senha válida:",
                usuario.verificar_senha(senha) if usuario else False
            )
            print("=======================")

            if (
                usuario is None
                or usuario.tipo != request.form.get("perfil")
                or not usuario.verificar_senha(senha)
            ):
                raise RegraNegocioError(
                    "Matrícula, perfil ou senha inválidos."
                )

            if usuario.esta_bloqueado(OperacaoDiaria.agora()):
                raise RegraNegocioError(
                    "Este usuário está bloqueado e não pode acessar o benefício."
                )

            session.clear()
            session["usuario_id"] = str(usuario.id)
            session["perfil"] = usuario.tipo
            session["nome"] = usuario.nome

            if usuario.tipo == "nutricionista":
                return redirect(url_for("nutricionista.painel"))

            if usuario.tipo == "servidor":
                return redirect(url_for("portaria.painel"))

            return redirect(url_for("estudante.painel"))

        except RegraNegocioError as erro:
            flash(str(erro), "danger")

    return render_template("login.html")


@auth.route("/sair", methods=["POST"])
def sair():
    session.clear()
    flash("Sessão encerrada.", "success")
    return redirect(url_for("auth.login"))
