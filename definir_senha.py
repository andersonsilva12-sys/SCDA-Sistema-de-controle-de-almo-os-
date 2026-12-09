"""Define uma senha sem expô-la nos argumentos ou no terminal."""

from getpass import getpass

from models.exceptions import RegraNegocioError
from models.usuario import Usuario


def main() -> None:
    """Atualiza a senha de uma conta existente."""
    matricula = input("Matrícula: ").strip()
    usuario = Usuario.buscar_por_matricula(matricula)
    if usuario is None:
        raise SystemExit("Matrícula não encontrada.")
    senha = getpass("Nova senha (mínimo 12 caracteres): ")
    confirmacao = getpass("Confirme a senha: ")
    if senha != confirmacao:
        raise SystemExit("As senhas não correspondem.")
    try:
        usuario.definir_senha(senha)
    except RegraNegocioError as erro:
        raise SystemExit(str(erro)) from erro
    print("Senha atualizada com sucesso.")


if __name__ == "__main__":
    main()
