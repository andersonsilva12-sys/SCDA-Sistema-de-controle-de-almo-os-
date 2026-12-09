"""Testes de autenticação, CSRF e idempotência das faltas."""

from __future__ import annotations

import os
import re
import unittest
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from bson import ObjectId

os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "test-key-not-used-outside-tests"

from app import create_app
from models.exceptions import OperacaoConcorrenteError, RegraNegocioError
from models.operacao_diaria import OperacaoDiaria
from models.usuario import Bolsista, Usuario


class SecurityControlsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.app.config.update(
            TESTING=True,
            WTF_CSRF_ENABLED=True,
            SESSION_COOKIE_SECURE=False,
        )
        self.client = self.app.test_client()

    def test_post_without_csrf_token_is_rejected(self) -> None:
        response = self.client.post(
            "/",
            data={"matricula": "student-1", "perfil": "bolsista", "senha": "invalid"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Formul\xc3\xa1rio expirado", response.data)

    def test_login_requires_password_even_for_matching_profile(self) -> None:
        usuario = SimpleNamespace(
            tipo="bolsista",
            verificar_senha=lambda senha: senha == "expected-password",
            esta_bloqueado=lambda agora: agora.year < 1,
        )
        token = self._csrf_token()
        with patch(
            "routes.auth_routes.Usuario.buscar_por_matricula",
            return_value=usuario,
        ):
            response = self.client.post(
                "/",
                data={
                    "csrf_token": token,
                    "matricula": "student-1",
                    "perfil": "bolsista",
                    "senha": "wrong-password",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Matr\xc3\xadcula, perfil ou senha inv\xc3\xa1lidos", response.data)

    def test_valid_password_creates_authenticated_session(self) -> None:
        user_id = ObjectId()
        usuario = SimpleNamespace(
            id=user_id,
            nome="Pessoa Teste",
            tipo="bolsista",
            verificar_senha=lambda senha: senha == "expected-password",
            esta_bloqueado=lambda agora: agora.year < 1,
        )
        token = self._csrf_token()
        with (
            patch(
                "routes.auth_routes.Usuario.buscar_por_matricula",
                return_value=usuario,
            ),
            patch(
                "routes.auth_routes.OperacaoDiaria.agora",
                return_value=datetime(2026, 12, 9, 9),
            ),
        ):
            response = self.client.post(
                "/",
                data={
                    "csrf_token": token,
                    "matricula": "student-1",
                    "perfil": "bolsista",
                    "senha": "expected-password",
                },
            )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/estudante/"))
        with self.client.session_transaction() as flask_session:
            self.assertEqual(flask_session["usuario_id"], str(user_id))

    def test_role_panel_redirects_unauthenticated_users(self) -> None:
        response = self.client.get("/nutricionista/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/"))

    def test_password_is_hashed_and_minimum_length_is_enforced(self) -> None:
        user = Bolsista("Pessoa Teste", "student-1")
        with self.assertRaises(RegraNegocioError):
            user.definir_senha("curta")
        password = "uma-senha-segura-123"
        user.definir_senha(password)
        self.assertTrue(user.verificar_senha(password))
        self.assertFalse(user.verificar_senha("senha-incorreta"))
        self.assertNotEqual(user._para_documento()["password_hash"], password)

    def test_stale_daily_document_write_is_rejected(self) -> None:
        collection = _ReplaceCollection()
        database = _Database(collection)
        operation = OperacaoDiaria(
            date(2026, 12, 9),
            {"_id": "2026-12-09", "versao": 4, "vagas_extras": 0},
        )
        with patch("models.operacao_diaria.get_database", return_value=database):
            with self.assertRaises(OperacaoConcorrenteError):
                operation._persistir()

    def test_duplicate_daily_absence_does_not_increment_twice(self) -> None:
        user_id = ObjectId()
        collection = _UserCollection(
            {
                "_id": user_id,
                "faltas_injustificadas": 2,
                "faltas_totais": 2,
            }
        )
        database = _Database(collection)
        dia = "2026-12-09"
        instante = datetime(2026, 12, 9, 14)
        with patch("models.usuario.get_database", return_value=database):
            self.assertTrue(Usuario.registrar_falta(user_id, instante, dia))
            self.assertTrue(Usuario.registrar_falta(user_id, instante, dia))
        self.assertEqual(collection.documento["faltas_totais"], 3)
        self.assertEqual(collection.documento["faltas_injustificadas"], 0)
        self.assertEqual(
            collection.documento["bloqueado_ate"], instante + timedelta(days=30)
        )

    def test_closed_turn_returns_saved_summary_without_reprocessing(self) -> None:
        day = date(2026, 12, 9)
        student_id = str(ObjectId())
        now = datetime.now()
        document = {
            "_id": day.isoformat(),
            "versao": 4,
            "encerrada": False,
            "encerrando": True,
            "encerramento_lock_ate": now - timedelta(seconds=1),
            "alunos_com_falta": [student_id],
            "faltas_processadas": [],
            "bloqueios_aplicados": [],
        }
        collection = _DailyCollection(document)
        database = _Database(collection)
        operation = OperacaoDiaria(
            day,
            deepcopy(document),
        )
        with (
            patch("models.operacao_diaria.get_database", return_value=database),
            patch(
                "models.operacao_diaria.Usuario.registrar_falta",
                return_value=True,
            ) as registrar_falta,
        ):
            resultado = operation.encerrar_turno(now)
            operation_reaberta = OperacaoDiaria(day, deepcopy(collection.documento))
            repetido = operation_reaberta.encerrar_turno(now)
        expected = {"faltas": 1, "bloqueios": 1}
        self.assertEqual(resultado, expected)
        self.assertEqual(repetido, expected)
        registrar_falta.assert_called_once_with(student_id, now, day.isoformat())
        self.assertTrue(collection.documento["encerrada"])

    def test_every_post_form_contains_a_csrf_token(self) -> None:
        template_dir = Path(__file__).parents[1] / "app" / "templates"
        for template in template_dir.glob("*.html"):
            contents = template.read_text(encoding="utf-8")
            form_count = len(re.findall(r"<form\b", contents))
            token_count = contents.count('name="csrf_token"')
            self.assertEqual(
                token_count,
                form_count,
                f"{template.name} must include one token per POST form",
            )

    def _csrf_token(self) -> str:
        response = self.client.get("/")
        match = re.search(
            rb'name="csrf_token" value="([^"]+)"',
            response.data,
        )
        self.assertIsNotNone(match, "login form should include a CSRF token")
        return match.group(1).decode("ascii")


class _UserCollection:
    def __init__(self, documento: dict) -> None:
        self.documento = deepcopy(documento)

    def find_one_and_update(self, filtro: dict, atualizacao: dict, **kwargs):
        self.assert_after_update(kwargs)
        if self.documento["_id"] != filtro["_id"]:
            return None
        dia = filtro["ultima_falta_dia"]["$ne"]
        if self.documento.get("ultima_falta_dia") == dia:
            return None
        for campo, valor in atualizacao["$inc"].items():
            self.documento[campo] = self.documento.get(campo, 0) + valor
        self.documento.update(atualizacao["$set"])
        return deepcopy(self.documento)

    @staticmethod
    def assert_after_update(kwargs: dict) -> None:
        if "return_document" not in kwargs:
            raise AssertionError("return_document must be explicit")

    def find_one(self, filtro: dict):
        if self.documento["_id"] == filtro["_id"]:
            return deepcopy(self.documento)
        return None

    def update_one(self, filtro: dict, atualizacao: dict):
        permitido = (
            self.documento["_id"] == filtro["_id"]
            and self.documento["ultima_falta_dia"] == filtro["ultima_falta_dia"]
            and self.documento["faltas_injustificadas"]
            >= filtro["faltas_injustificadas"]["$gte"]
        )
        if not permitido:
            return SimpleNamespace(matched_count=0)
        self.documento.update(atualizacao["$set"])
        return SimpleNamespace(matched_count=1)


class _Database:
    def __init__(self, collection) -> None:
        self.collection = collection

    def __getitem__(self, nome: str):
        if not nome:
            raise AssertionError("collection name must be provided")
        return self.collection


class _ReplaceCollection:
    def replace_one(self, filtro: dict, documento: dict):
        if not filtro or not documento:
            raise AssertionError("replacement must include a filter and document")
        return SimpleNamespace(matched_count=0)


class _DailyCollection:
    def __init__(self, documento: dict) -> None:
        self.documento = deepcopy(documento)

    def find_one(self, filtro: dict):
        return deepcopy(self.documento) if self.documento["_id"] == filtro["_id"] else None

    def update_one(self, filtro: dict, atualizacao: dict):
        if not self._matches(filtro):
            return SimpleNamespace(matched_count=0)
        for campo, valor in atualizacao.get("$set", {}).items():
            self.documento[campo] = deepcopy(valor)
        for campo, valor in atualizacao.get("$addToSet", {}).items():
            self.documento.setdefault(campo, [])
            if valor not in self.documento[campo]:
                self.documento[campo].append(deepcopy(valor))
        return SimpleNamespace(matched_count=1)

    def replace_one(self, filtro: dict, documento: dict):
        if not self._matches(filtro):
            return SimpleNamespace(matched_count=0)
        self.documento = deepcopy(documento)
        return SimpleNamespace(matched_count=1)

    def _matches(self, filtro: dict) -> bool:
        for campo, esperado in filtro.items():
            if campo == "$or":
                if not any(self._matches(alternativa) for alternativa in esperado):
                    return False
            elif isinstance(esperado, dict):
                valor = self.documento.get(campo)
                if "$ne" in esperado and valor == esperado["$ne"]:
                    return False
                if "$lte" in esperado and not (
                    valor is not None and valor <= esperado["$lte"]
                ):
                    return False
                if "$exists" in esperado:
                    existe = campo in self.documento
                    if existe != esperado["$exists"]:
                        return False
            elif self.documento.get(campo) != esperado:
                return False
        return True


if __name__ == "__main__":
    unittest.main()
