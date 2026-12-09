"""Entidades de usuário e persistência de pessoas no MongoDB."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, ClassVar

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

from config.database import get_database
from models.exceptions import RegraNegocioError


class Usuario:
    """Superclasse de usuários, com identidade e persistência compartilhadas."""

    COLECAO: ClassVar[str] = "usuarios"
    TIPO: ClassVar[str] = "usuario"

    def __init__(
        self,
        nome: str,
        matricula: str,
        email: str = "",
        usuario_id: ObjectId | None = None,
        faltas_injustificadas: int = 0,
        faltas_totais: int = 0,
        bloqueado_ate: datetime | None = None,
        ativo: bool = True,
        password_hash: str | None = None,
    ) -> None:
        self._id = usuario_id
        self._nome = nome.strip()
        self._matricula = matricula.strip()
        self._email = email.strip()
        self._faltas_injustificadas = int(faltas_injustificadas)
        self._faltas_totais = int(faltas_totais)
        self._bloqueado_ate = bloqueado_ate
        self._ativo = bool(ativo)
        self._password_hash = password_hash
        if not self._nome or not self._matricula:
            raise RegraNegocioError("Nome e matrícula são obrigatórios.")

    @property
    def id(self) -> ObjectId | None:
        return self._id

    @property
    def nome(self) -> str:
        return self._nome

    @nome.setter
    def nome(self, valor: str) -> None:
        if not valor or not valor.strip():
            raise RegraNegocioError("O nome não pode ficar vazio.")
        self._nome = valor.strip()

    @property
    def matricula(self) -> str:
        return self._matricula

    @matricula.setter
    def matricula(self, valor: str) -> None:
        if not valor or not valor.strip():
            raise RegraNegocioError("A matrícula não pode ficar vazia.")
        self._matricula = valor.strip()

    @property
    def email(self) -> str:
        return self._email

    @property
    def tipo(self) -> str:
        return self.TIPO

    @property
    def faltas_injustificadas(self) -> int:
        return self._faltas_injustificadas

    @property
    def faltas_totais(self) -> int:
        return self._faltas_totais

    @property
    def bloqueado_ate(self) -> datetime | None:
        return self._bloqueado_ate

    @property
    def ativo(self) -> bool:
        return self._ativo

    @property
    def senha_configurada(self) -> bool:
        return bool(self._password_hash)

    def definir_senha(self, senha: str) -> None:
        """Armazena somente o hash de uma senha com tamanho mínimo."""
        if len(senha) < 12:
            raise RegraNegocioError("A senha deve ter pelo menos 12 caracteres.")
        self._password_hash = generate_password_hash(senha)
        if self._id is not None:
            resultado = get_database()[self.COLECAO].update_one(
                {"_id": self._id},
                {"$set": {"password_hash": self._password_hash}},
            )
            if resultado.matched_count == 0:
                raise RegraNegocioError("Usuário não encontrado ao atualizar a senha.")

    def verificar_senha(self, senha: str) -> bool:
        """Compara a senha recebida com o hash persistido."""
        return bool(
            self._password_hash
            and check_password_hash(self._password_hash, senha)
        )

    def esta_bloqueado(self, agora: datetime | None = None) -> bool:
        """Indica se a liberação está no futuro."""
        agora = agora or datetime.now()
        return bool(self._bloqueado_ate and agora < self._bloqueado_ate)

    def _para_documento(self) -> dict[str, Any]:
        return {
            "nome": self._nome,
            "matricula": self._matricula,
            "email": self._email,
            "tipo": self.TIPO,
            "faltas_injustificadas": self._faltas_injustificadas,
            "faltas_totais": self._faltas_totais,
            "bloqueado_ate": self._bloqueado_ate,
            "ativo": self._ativo,
            "password_hash": self._password_hash,
        }

    def salvar(self) -> ObjectId:
        """Insere ou atualiza o usuário e retorna seu identificador."""
        if not self._password_hash:
            raise RegraNegocioError(
                "Configure uma senha antes de salvar o cadastro."
            )
        colecao = get_database()[self.COLECAO]
        try:
            if self._id is None:
                resultado = colecao.insert_one(self._para_documento())
                self._id = resultado.inserted_id
            else:
                colecao.update_one(
                    {"_id": self._id}, {"$set": self._para_documento()}
                )
        except DuplicateKeyError as erro:
            raise RegraNegocioError(
                f"A matrícula {self._matricula} já está cadastrada."
            ) from erro
        return self._id

    @classmethod
    def garantir_indices(cls) -> None:
        """Garante unicidade da matrícula."""
        get_database()[cls.COLECAO].create_index("matricula", unique=True)

    @classmethod
    def _do_documento(cls, doc: dict[str, Any] | None) -> Usuario | None:
        if not doc:
            return None
        tipo = doc.get("tipo")
        argumentos = {
            "nome": doc["nome"],
            "matricula": doc["matricula"],
            "email": doc.get("email", ""),
            "usuario_id": doc["_id"],
            "faltas_injustificadas": doc.get("faltas_injustificadas", 0),
            "faltas_totais": doc.get("faltas_totais", 0),
            "bloqueado_ate": doc.get("bloqueado_ate"),
            "ativo": doc.get("ativo", True),
            "password_hash": doc.get("password_hash"),
        }
        if tipo == Bolsista.TIPO:
            return Bolsista(**argumentos)
        if tipo == NaoBolsista.TIPO:
            return NaoBolsista(
                **argumentos,
                vulnerabilidade=doc.get("vulnerabilidade", False),
                observacao_vulnerabilidade=doc.get(
                    "observacao_vulnerabilidade", ""
                ),
            )
        if tipo == Servidor.TIPO:
            return Servidor(**argumentos, setor=doc.get("setor", ""))
        if tipo == Nutricionista.TIPO:
            return Nutricionista(**argumentos)
        return Usuario(**argumentos)

    @classmethod
    def buscar_por_id(cls, usuario_id: str | ObjectId) -> Usuario | None:
        """Busca uma pessoa por ObjectId, rejeitando identificadores inválidos."""
        try:
            object_id = (
                usuario_id if isinstance(usuario_id, ObjectId) else ObjectId(usuario_id)
            )
        except (InvalidId, TypeError) as erro:
            raise RegraNegocioError("Identificador de usuário inválido.") from erro
        return cls._do_documento(
            get_database()[cls.COLECAO].find_one({"_id": object_id})
        )

    @classmethod
    def buscar_por_matricula(cls, matricula: str) -> Usuario | None:
        """Busca um usuário por matrícula."""
        doc = get_database()[cls.COLECAO].find_one(
            {"matricula": matricula.strip(), "ativo": True}
        )
        return cls._do_documento(doc)

    @classmethod
    def listar_todos(cls, tipo: str | None = None) -> list[Usuario]:
        """Lista usuários ativos, opcionalmente filtrados por perfil."""
        filtro: dict[str, Any] = {"ativo": True}
        if tipo:
            filtro["tipo"] = tipo
        return [
            usuario
            for doc in get_database()[cls.COLECAO].find(filtro).sort("nome", 1)
            if (usuario := cls._do_documento(doc)) is not None
        ]

    @classmethod
    def atualizar_bloqueio(
        cls, usuario_id: str | ObjectId, bloqueado_ate: datetime | None
    ) -> None:
        """Define manualmente a data de liberação do estudante."""
        try:
            object_id = (
                usuario_id if isinstance(usuario_id, ObjectId) else ObjectId(usuario_id)
            )
        except (InvalidId, TypeError) as erro:
            raise RegraNegocioError("Identificador de usuário inválido.") from erro
        resultado = get_database()[cls.COLECAO].update_one(
            {"_id": object_id},
            {"$set": {"bloqueado_ate": bloqueado_ate}},
        )
        if resultado.matched_count == 0:
            raise RegraNegocioError("Estudante não encontrado.")

    @classmethod
    def registrar_falta(
        cls, usuario_id: str | ObjectId, agora: datetime, dia: str
    ) -> bool:
        """Registra uma falta idempotente por dia e bloqueia a cada três."""
        try:
            object_id = (
                usuario_id if isinstance(usuario_id, ObjectId) else ObjectId(usuario_id)
            )
        except (InvalidId, TypeError) as erro:
            raise RegraNegocioError("Identificador de usuário inválido.") from erro
        colecao = get_database()[cls.COLECAO]
        doc = colecao.find_one_and_update(
            {"_id": object_id, "ultima_falta_dia": {"$ne": dia}},
            {
                "$inc": {
                    "faltas_injustificadas": 1,
                    "faltas_totais": 1,
                },
                "$set": {"ultima_falta_dia": dia},
            },
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            existente = colecao.find_one({"_id": object_id})
            if existente is None:
                raise RegraNegocioError("Estudante não encontrado ao registrar falta.")
            if existente.get("ultima_falta_dia") != dia:
                raise RegraNegocioError("Não foi possível registrar a falta.")
            if existente.get("ultima_bloqueio_dia") == dia:
                return True
            doc = existente
        bloqueado = doc.get("faltas_injustificadas", 0) >= 3
        if bloqueado:
            resultado = colecao.update_one(
                {
                    "_id": object_id,
                    "ultima_falta_dia": dia,
                    "faltas_injustificadas": {"$gte": 3},
                },
                {
                    "$set": {
                        "faltas_injustificadas": 0,
                        "bloqueado_ate": agora + timedelta(days=30),
                        "ultima_bloqueio_dia": dia,
                    }
                },
            )
            if resultado.matched_count:
                return True
            atualizado = colecao.find_one({"_id": object_id})
            return bool(atualizado and atualizado.get("ultima_bloqueio_dia") == dia)
        return False


class Estudante(Usuario):
    """Base para perfis estudantis."""

    pass


class Bolsista(Estudante):
    """Estudante com vaga fixa diária."""

    TIPO = "bolsista"


class NaoBolsista(Estudante):
    """Estudante que solicita vaga diária e pode ter triagem social."""

    TIPO = "nao_bolsista"

    def __init__(
        self,
        *args: Any,
        vulnerabilidade: bool = False,
        observacao_vulnerabilidade: str = "",
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._vulnerabilidade = bool(vulnerabilidade)
        self._observacao_vulnerabilidade = observacao_vulnerabilidade.strip()

    @property
    def vulnerabilidade(self) -> bool:
        return self._vulnerabilidade

    @property
    def observacao_vulnerabilidade(self) -> str:
        return self._observacao_vulnerabilidade

    def _para_documento(self) -> dict[str, Any]:
        documento = super()._para_documento()
        documento.update(
            {
                "vulnerabilidade": self._vulnerabilidade,
                "observacao_vulnerabilidade": self._observacao_vulnerabilidade,
            }
        )
        return documento


class Servidor(Usuario):
    """Funcionário de portaria ou do refeitório."""

    TIPO = "servidor"

    def __init__(self, *args: Any, setor: str = "", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._setor = setor.strip()

    @property
    def setor(self) -> str:
        return self._setor

    def _para_documento(self) -> dict[str, Any]:
        documento = super()._para_documento()
        documento["setor"] = self._setor
        return documento


class Nutricionista(Servidor):
    """Perfil administrativo de nutricionista."""

    TIPO = "nutricionista"
