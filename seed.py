"""Popula MongoDB com perfis de demonstração; execução idempotente."""

import os

from config.settings import Config
from models.exceptions import RegraNegocioError
from models.usuario import Bolsista, NaoBolsista, Nutricionista, Servidor, Usuario


def popular() -> None:
    """Cria usuários de teste sem substituir cadastros já existentes."""
    if Config.APP_ENV != "development":
        raise RegraNegocioError(
            "O seed de demonstração só pode ser executado com APP_ENV=development."
        )
    senha_demo = os.getenv("DEMO_USER_PASSWORD", "")
    if len(senha_demo) < 12:
        raise RegraNegocioError(
            "Defina DEMO_USER_PASSWORD com pelo menos 12 caracteres no ambiente."
        )
    Usuario.garantir_indices()
    amostras = [
        (Nutricionista, "Ana Nutricionista", "nutri001", {"email": "ana@campus.edu"}),
        (Servidor, "Carlos Portaria", "portaria001", {"setor": "Portaria"}),
        (Bolsista, "Beatriz Santos", "bolsista001", {}),
        (Bolsista, "Diego Oliveira", "bolsista002", {}),
        (
            NaoBolsista,
            "Elisa Ferreira",
            "naobol001",
            {"vulnerabilidade": True, "observacao_vulnerabilidade": "Triagem social prioritária"},
        ),
        (
            NaoBolsista,
            "Felipe Costa",
            "naobol002",
            {"vulnerabilidade": False, "observacao_vulnerabilidade": ""},
        ),
        (
            NaoBolsista,
            "Gabriela Lima",
            "naobol003",
            {"vulnerabilidade": True, "observacao_vulnerabilidade": "Solicitou avaliação"},
        ),
    ]
    cadastrados = 0
    for classe, nome, matricula, extras in amostras:
        existente = Usuario.buscar_por_matricula(matricula)
        if existente:
            if not existente.senha_configurada:
                existente.definir_senha(senha_demo)
            continue
        usuario = classe(nome=nome, matricula=matricula, **extras)
        usuario.definir_senha(senha_demo)
        usuario.salvar()
        cadastrados += 1
    print(f"Seed concluído: {cadastrados} usuário(s) criado(s).")
    print("Matrículas de demonstração: nutri001, portaria001, bolsista001/2, naobol001-3.")
    print("Use a senha configurada em DEMO_USER_PASSWORD para entrar.")


if __name__ == "__main__":
    try:
        popular()
    except RegraNegocioError as erro:
        raise SystemExit(f"Falha ao criar dados iniciais: {erro}") from erro
