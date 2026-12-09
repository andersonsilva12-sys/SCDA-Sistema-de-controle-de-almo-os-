"""Regras e persistência da operação diária do refeitório."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument

from config.database import get_database
from models.exceptions import (
    AlunoBloqueadoError,
    InscricaoFechadaError,
    OperacaoConcorrenteError,
    PrazoAusenciaExpiradoError,
    RegraNegocioError,
)
from models.usuario import Bolsista, NaoBolsista, Usuario


class OperacaoDiaria:
    """Encapsula vagas, fila, curadoria, presença e fechamento de cada turno."""

    COLECAO = "operacoes_diarias"
    ABERTURA_INSCRICOES = time(10, 0)

    def __init__(self, data_operacao: date, documento: dict[str, Any]) -> None:
        self._data = data_operacao
        self._documento = documento
        self._versao = int(documento.get("versao", 0))

    @property
    def data(self) -> date:
        return self._data

    @classmethod
    def agora(cls) -> datetime:
        """Retorna o horário simulado, se ativo, ou o horário local."""
        return cls.obter_horario_simulado() or datetime.now()

    @classmethod
    def obter_horario_simulado(cls) -> datetime | None:
        """Retorna o relógio de demonstração persistido, se estiver ativo."""
        simulador = get_database()[cls.COLECAO].find_one({"_id": "system_clock"})
        return simulador.get("simulated_at") if simulador else None

    @classmethod
    def configurar_horario_simulado(cls, valor: datetime | None) -> None:
        """Ativa ou desativa o relógio de demonstração."""
        get_database()[cls.COLECAO].update_one(
            {"_id": "system_clock"},
            {"$set": {"simulated_at": valor}},
            upsert=True,
        )

    @classmethod
    def abrir(cls, data_operacao: date | None = None) -> OperacaoDiaria:
        """Carrega ou cria o documento persistido para o dia."""
        data_operacao = data_operacao or cls.agora().date()
        chave = data_operacao.isoformat()
        doc = get_database()[cls.COLECAO].find_one_and_update(
            {"_id": chave},
            {
                "$setOnInsert": {
                    "data": chave,
                    "vagas_extras": 0,
                    "ausencias_bolsistas": [],
                    "inscricoes": [],
                    "presencas": [],
                    "vagas_liberadas": [],
                    "encerrada": False,
                    "encerrada_em": None,
                    "encerrando": False,
                    "encerramento_lock_ate": None,
                    "alunos_com_falta": [],
                    "faltas_processadas": [],
                    "bloqueios_aplicados": [],
                    "resumo_encerramento": None,
                    "versao": 0,
                }
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return cls(data_operacao, doc)

    @property
    def encerrada(self) -> bool:
        return bool(self._documento.get("encerrada", False))

    @property
    def vagas_extras(self) -> int:
        return int(self._documento.get("vagas_extras", 0))

    @property
    def total_vagas_imediatas(self) -> int:
        return (
            len(self._documento.get("ausencias_bolsistas", []))
            + self.vagas_extras
            + len(self._documento.get("vagas_liberadas", []))
        )

    @property
    def inscricoes(self) -> list[dict[str, Any]]:
        return list(self._documento.get("inscricoes", []))

    @property
    def ausencias_bolsistas(self) -> list[str]:
        return list(self._documento.get("ausencias_bolsistas", []))

    def _persistir(self) -> None:
        nova_versao = self._versao + 1
        documento = dict(self._documento)
        documento["versao"] = nova_versao
        resultado = get_database()[self.COLECAO].replace_one(
            {
                "_id": self._documento["_id"],
                "$or": [
                    {"versao": self._versao},
                    {"versao": {"$exists": False}},
                ],
            },
            documento,
        )
        if resultado.matched_count != 1:
            raise OperacaoConcorrenteError(
                "A operação foi atualizada por outra pessoa. Recarregue a página e tente novamente."
            )
        self._documento = documento
        self._versao = nova_versao

    def definir_vagas_extras(self, quantidade: int, agora: datetime) -> None:
        """Define as vagas extras antes da abertura das inscrições."""
        self._validar_turno_aberto()
        if agora.time() >= self.ABERTURA_INSCRICOES:
            raise InscricaoFechadaError(
                "Vagas extras só podem ser definidas antes das 10h00."
            )
        if quantidade < 0:
            raise RegraNegocioError("A quantidade de vagas extras não pode ser negativa.")
        self._documento["vagas_extras"] = quantidade
        self._persistir()

    def avisar_ausencia(self, aluno_id: str | ObjectId, agora: datetime) -> None:
        """Libera a vaga fixa de bolsista com aviso realizado antes das 10h."""
        self._validar_turno_aberto()
        if agora.time() >= self.ABERTURA_INSCRICOES:
            raise PrazoAusenciaExpiradoError(
                "O aviso de ausência deve ser registrado antes das 10h00."
            )
        aluno = Usuario.buscar_por_id(aluno_id)
        if not isinstance(aluno, Bolsista):
            raise RegraNegocioError("Aviso de ausência disponível apenas para bolsistas.")
        self._validar_nao_bloqueado(aluno, agora)
        aluno_key = str(aluno.id)
        if aluno_key in self.ausencias_bolsistas:
            raise RegraNegocioError("Seu aviso de ausência já foi registrado.")
        self._documento.setdefault("ausencias_bolsistas", []).append(aluno_key)
        self._persistir()

    def inscrever(self, aluno_id: str | ObjectId, agora: datetime) -> str:
        """Inscreve não bolsista, atribuindo vaga imediata ou posição na espera."""
        self._validar_turno_aberto()
        if agora.time() < self.ABERTURA_INSCRICOES:
            raise InscricaoFechadaError("As inscrições abrem às 10h00.")
        aluno = Usuario.buscar_por_id(aluno_id)
        if not isinstance(aluno, NaoBolsista):
            raise RegraNegocioError("Somente alunos não bolsistas podem se inscrever.")
        self._validar_nao_bloqueado(aluno, agora)
        aluno_key = str(aluno.id)
        inscricoes = self._documento.setdefault("inscricoes", [])
        if any(item["aluno_id"] == aluno_key for item in inscricoes):
            raise RegraNegocioError("Você já possui uma inscrição para hoje.")
        confirmados = sum(
            item["status"] == "confirmado" for item in inscricoes
        )
        status = (
            "confirmado"
            if confirmados < self.total_vagas_imediatas
            else "espera"
        )
        inscricoes.append(
            {
                "aluno_id": aluno_key,
                "solicitado_em": agora.isoformat(timespec="seconds"),
                "status": status,
            }
        )
        self._persistir()
        return status

    def curar(
        self,
        recusar_id: str | ObjectId,
        aprovar_id: str | ObjectId | None = None,
    ) -> None:
        """Recusa uma vaga confirmada e promove o indicado ou o próximo da fila."""
        self._validar_turno_aberto()
        recusar_key = str(recusar_id)
        item_recusado = next(
            (
                item
                for item in self._documento.get("inscricoes", [])
                if item["aluno_id"] == recusar_key
                and item["status"] == "confirmado"
            ),
            None,
        )
        if item_recusado is None:
            raise RegraNegocioError("A inscrição selecionada não está confirmada.")
        if recusar_key in self._documento.get("presencas", []):
            raise RegraNegocioError(
                "Uma vaga já utilizada não pode ser recusada pela curadoria."
            )
        item_recusado["status"] = "recusado"
        fila = [
            item
            for item in self._documento.get("inscricoes", [])
            if item["status"] == "espera"
        ]
        escolhido = None
        if aprovar_id:
            aprovar_key = str(aprovar_id)
            escolhido = next(
                (item for item in fila if item["aluno_id"] == aprovar_key), None
            )
            if escolhido is None:
                raise RegraNegocioError("O aluno escolhido não está na lista de espera.")
        elif fila:
            escolhido = fila[0]
        if escolhido:
            aluno = Usuario.buscar_por_id(escolhido["aluno_id"])
            if aluno is None or aluno.esta_bloqueado(self.agora()):
                raise AlunoBloqueadoError(
                    "O aluno da lista de espera está bloqueado e não pode ser promovido."
                )
            escolhido["status"] = "confirmado"
        self._persistir()

    def confirmar_presenca(self, aluno_id: str | ObjectId, agora: datetime) -> None:
        """Registra presença para bolsista fixo ou não bolsista confirmado."""
        self._validar_turno_aberto()
        aluno = Usuario.buscar_por_id(aluno_id)
        if aluno is None:
            raise RegraNegocioError("Estudante não encontrado.")
        self._validar_nao_bloqueado(aluno, agora)
        aluno_key = str(aluno.id)
        if aluno_key in self.ausencias_bolsistas:
            raise RegraNegocioError("Este bolsista avisou que não compareceria hoje.")
        if aluno_key in self._documento.get("vagas_liberadas", []):
            raise RegraNegocioError(
                "A vaga já foi liberada por não comparecimento."
            )
        elegivel = isinstance(aluno, Bolsista) or any(
            item["aluno_id"] == aluno_key and item["status"] == "confirmado"
            for item in self._documento.get("inscricoes", [])
        )
        if not elegivel:
            raise RegraNegocioError("O estudante não possui vaga confirmada hoje.")
        presencas = self._documento.setdefault("presencas", [])
        if aluno_key in presencas:
            raise RegraNegocioError("A presença deste estudante já foi registrada.")
        presencas.append(aluno_key)
        self._persistir()

    def liberar_vaga_por_nao_comparecimento(
        self, aluno_id: str | ObjectId, agora: datetime
    ) -> str | None:
        """Libera uma vaga de um estudante ausente e promove o próximo da reserva."""
        self._validar_turno_aberto()
        if agora.time() < self.ABERTURA_INSCRICOES:
            raise InscricaoFechadaError(
                "A lista de espera só pode ser convocada após as 10h00."
            )
        aluno_key = str(aluno_id)
        if aluno_key in self._documento.get("presencas", []):
            raise RegraNegocioError("Não é possível liberar uma vaga já ocupada.")
        fixos = {
            str(aluno.id)
            for aluno in Usuario.listar_todos(Bolsista.TIPO)
            if not aluno.esta_bloqueado(agora)
            and str(aluno.id) not in self.ausencias_bolsistas
        }
        item = next(
            (
                inscricao
                for inscricao in self._documento.get("inscricoes", [])
                if inscricao["aluno_id"] == aluno_key
                and inscricao["status"] == "confirmado"
            ),
            None,
        )
        if aluno_key not in fixos and item is None:
            raise RegraNegocioError("O estudante não possui uma vaga a liberar.")
        liberadas = self._documento.setdefault("vagas_liberadas", [])
        if aluno_key in liberadas:
            raise RegraNegocioError("A vaga deste estudante já foi liberada.")
        liberadas.append(aluno_key)
        if item is not None:
            item["status"] = "ausente"
        fila = sorted(
            (
                inscricao
                for inscricao in self._documento.get("inscricoes", [])
                if inscricao["status"] == "espera"
            ),
            key=lambda inscricao: inscricao["solicitado_em"],
        )
        promovido_id: str | None = None
        for candidato in fila:
            candidato_obj = Usuario.buscar_por_id(candidato["aluno_id"])
            if candidato_obj and not candidato_obj.esta_bloqueado(agora):
                candidato["status"] = "confirmado"
                promovido_id = candidato["aluno_id"]
                break
            candidato["status"] = "recusado"
        self._persistir()
        return promovido_id

    def encerrar_turno(self, agora: datetime) -> dict[str, int]:
        """Fecha o turno com retomada e penalidades idempotentes por data."""
        colecao = get_database()[self.COLECAO]
        lease_agora = datetime.now()
        if self.encerrada:
            return self._documento.get(
                "resumo_encerramento", {"faltas": 0, "bloqueios": 0}
            )

        chave_dia = self._data.isoformat()
        if self._documento.get("encerrando"):
            limite = self._documento.get("encerramento_lock_ate")
            if limite and lease_agora < limite:
                raise RegraNegocioError(
                    "O fechamento deste turno já está em andamento. Tente novamente em instantes."
                )
            resultado_lock = colecao.update_one(
                {
                    "_id": self._documento["_id"],
                    "encerrada": {"$ne": True},
                    "encerrando": True,
                    "$or": [
                        {"encerramento_lock_ate": {"$lte": agora}},
                        {"encerramento_lock_ate": None},
                        {"encerramento_lock_ate": {"$exists": False}},
                    ],
                },
                {
                    "$set": {
                        "encerramento_lock_ate": lease_agora + timedelta(minutes=1)
                    }
                },
            )
            if resultado_lock.matched_count != 1:
                self._documento = colecao.find_one({"_id": self._documento["_id"]})
                self._versao = int(self._documento.get("versao", 0))
                if self.encerrada:
                    return self._documento.get(
                        "resumo_encerramento", {"faltas": 0, "bloqueios": 0}
                    )
                raise OperacaoConcorrenteError(
                    "Outro processo está fechando o turno. Recarregue e tente novamente."
                )
            self._documento = colecao.find_one({"_id": self._documento["_id"]})
            self._versao = int(self._documento.get("versao", 0))
        else:
            ausencias = set(self.ausencias_bolsistas)
            presencas = set(self._documento.get("presencas", []))
            fixos = [
                aluno
                for aluno in Usuario.listar_todos(Bolsista.TIPO)
                if str(aluno.id) not in ausencias and not aluno.esta_bloqueado(agora)
            ]
            confirmados = [
                item
                for item in self._documento.get("inscricoes", [])
                if item["status"] in {"confirmado", "ausente"}
            ]
            garantidos = {str(aluno.id) for aluno in fixos}
            garantidos.update(item["aluno_id"] for item in confirmados)
            alunos_com_falta = sorted(garantidos - presencas)
            self._documento["encerrando"] = True
            self._documento["encerramento_lock_ate"] = (
                lease_agora + timedelta(minutes=1)
            )
            self._documento["encerrada_em"] = agora
            self._documento["alunos_com_falta"] = alunos_com_falta
            self._documento["faltas_processadas"] = []
            self._documento["bloqueios_aplicados"] = []
            self._persistir()

        instante_fechamento = self._documento.get("encerrada_em") or agora
        for aluno_id in self._documento.get("alunos_com_falta", []):
            if aluno_id in self._documento.get("faltas_processadas", []):
                continue
            lease_agora = datetime.now()
            renovacao = colecao.update_one(
                {
                    "_id": self._documento["_id"],
                    "encerrando": True,
                    "encerrada": {"$ne": True},
                },
                {
                    "$set": {
                        "encerramento_lock_ate": lease_agora + timedelta(minutes=1)
                    }
                },
            )
            if renovacao.matched_count != 1:
                raise OperacaoConcorrenteError(
                    "O fechamento perdeu sua reserva de processamento; tente novamente."
                )
            bloqueado = Usuario.registrar_falta(
                aluno_id, instante_fechamento, chave_dia
            )
            atualizacao: dict[str, Any] = {
                "$addToSet": {"faltas_processadas": aluno_id},
            }
            if bloqueado:
                atualizacao["$addToSet"]["bloqueios_aplicados"] = aluno_id
            resultado = colecao.update_one(
                {
                    "_id": self._documento["_id"],
                    "encerrando": True,
                    "encerrada": {"$ne": True},
                },
                atualizacao,
            )
            if resultado.matched_count != 1:
                raise OperacaoConcorrenteError(
                    "O estado do fechamento mudou. Recarregue para verificar o resultado."
                )
            self._documento["faltas_processadas"].append(aluno_id)
            if bloqueado:
                self._documento["bloqueios_aplicados"].append(aluno_id)

        estado = colecao.find_one({"_id": self._documento["_id"]})
        resumo = {
            "faltas": len(estado.get("faltas_processadas", [])),
            "bloqueios": len(estado.get("bloqueios_aplicados", [])),
        }
        resultado_final = colecao.update_one(
            {
                "_id": self._documento["_id"],
                "encerrando": True,
                "encerrada": {"$ne": True},
            },
            {
                "$set": {
                    "encerrando": False,
                    "encerrada": True,
                    "encerramento_lock_ate": None,
                    "resumo_encerramento": resumo,
                }
            },
        )
        if resultado_final.matched_count != 1:
            self._documento = colecao.find_one({"_id": self._documento["_id"]})
            if self.encerrada:
                return self._documento.get("resumo_encerramento", resumo)
            raise OperacaoConcorrenteError(
                "Não foi possível concluir o fechamento. Tente novamente."
            )
        self._documento = colecao.find_one({"_id": self._documento["_id"]})
        self._versao = int(self._documento.get("versao", 0))
        return resumo

    def painel(self, agora: datetime | None = None) -> dict[str, Any]:
        """Monta as listas do dia já enriquecidas com dados de domínio."""
        agora = agora or self.agora()
        ausencias = set(self.ausencias_bolsistas)
        presencas = set(self._documento.get("presencas", []))
        fixos = [
            aluno
            for aluno in Usuario.listar_todos(Bolsista.TIPO)
            if str(aluno.id) not in ausencias and not aluno.esta_bloqueado(agora)
        ]
        grupos: dict[str, list[dict[str, Any]]] = {
            "confirmados": [],
            "espera": [],
            "recusados": [],
            "ausentes": [],
        }
        for item in sorted(
            self._documento.get("inscricoes", []),
            key=lambda registro: registro["solicitado_em"],
        ):
            aluno = Usuario.buscar_por_id(item["aluno_id"])
            if aluno is None:
                continue
            registro = {
                "aluno": aluno,
                "status": item["status"],
                "solicitado_em": item["solicitado_em"],
                "presente": item["aluno_id"] in presencas,
            }
            grupo = {
                "confirmado": "confirmados",
                "espera": "espera",
                "recusado": "recusados",
                "ausente": "ausentes",
            }.get(item["status"])
            if grupo:
                grupos[grupo].append(registro)
        return {
            "data": self._data,
            "agora": agora,
            "fixos": fixos,
            "ausencias_bolsistas": ausencias,
            "presencas": presencas,
            "vagas_liberadas": set(self._documento.get("vagas_liberadas", [])),
            "total_vagas": self.total_vagas_imediatas,
            "vagas_extras": self.vagas_extras,
            "inscricoes_abertas": agora.time() >= self.ABERTURA_INSCRICOES,
            "encerrada": self.encerrada,
            **grupos,
        }

    def situacao_aluno(self, aluno_id: str | ObjectId) -> dict[str, Any]:
        """Retorna a inscrição pessoal do estudante para o painel individual."""
        aluno_key = str(aluno_id)
        item = next(
            (
                registro
                for registro in self._documento.get("inscricoes", [])
                if registro["aluno_id"] == aluno_key
            ),
            None,
        )
        return {
            "avisou_ausencia": aluno_key in self.ausencias_bolsistas,
            "inscricao": item,
            "presente": aluno_key in self._documento.get("presencas", []),
            "inscricoes_abertas": self.agora().time() >= self.ABERTURA_INSCRICOES,
            "encerrada": self.encerrada,
        }

    def _validar_turno_aberto(self) -> None:
        if self.encerrada or self._documento.get("encerrando"):
            raise InscricaoFechadaError("O atendimento deste dia já foi encerrado.")

    @staticmethod
    def _validar_nao_bloqueado(aluno: Usuario, agora: datetime) -> None:
        if aluno.esta_bloqueado(agora):
            data = aluno.bloqueado_ate.strftime("%d/%m/%Y")
            raise AlunoBloqueadoError(
                f"Benefício bloqueado até {data}; não é possível continuar."
            )
