"""Aplicação Flask do sistema de refeições."""


from flask import Flask, flash, redirect, render_template, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect

from config.settings import Config

csrf = CSRFProtect()


def create_app() -> Flask:
    """Cria a aplicação e registra as rotas dos módulos."""
    app = Flask(__name__)
    app.config.from_object(Config)
    csrf.init_app(app)

    from routes.auth_routes import auth
    from routes.estudante_routes import estudante
    from routes.nutricionista_routes import nutricionista
    from routes.portaria_routes import portaria

    app.register_blueprint(auth)
    app.register_blueprint(estudante)
    app.register_blueprint(nutricionista)
    app.register_blueprint(portaria)

    @app.errorhandler(401)
    def nao_autorizado(erro):
        app.logger.info("Redirecting unauthorized request (HTTP %s).", erro.code)
        flash("Entre novamente para acessar essa área.", "warning")
        return redirect(url_for("auth.login"))

    @app.errorhandler(403)
    def acesso_negado(erro):
        app.logger.info("Redirecting forbidden request (HTTP %s).", erro.code)
        flash("Seu perfil não tem permissão para acessar essa página.", "danger")
        return redirect(url_for("auth.login"))

    @app.errorhandler(CSRFError)
    def csrf_invalido(erro):
        app.logger.warning("CSRF validation failed: %s", erro.description)
        flash("Formulário expirado ou inválido. Entre novamente e tente de novo.", "danger")
        return render_template("login.html"), 400

    return app
