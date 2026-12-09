"""Auxiliares de autorização para as rotas."""

from functools import wraps
from typing import Any, Callable

from flask import abort, session

from models.usuario import Usuario


def usuario_atual() -> Usuario | None:
    """Carrega o usuário da sessão por meio da camada de domínio."""
    usuario_id = session.get("usuario_id")
    return Usuario.buscar_por_id(usuario_id) if usuario_id else None


def exigir_perfil(*perfis: str) -> Callable[..., Any]:
    """Protege uma rota exigindo sessão válida e perfil permitido."""

    def decorar(funcao: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(funcao)
        def protegida(*args: Any, **kwargs: Any) -> Any:
            usuario = usuario_atual()
            if usuario is None:
                session.clear()
                abort(401)
            if usuario.tipo not in perfis:
                abort(403)
            return funcao(*args, **kwargs)

        return protegida

    return decorar
