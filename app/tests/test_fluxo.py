"""Fluxo do /ask com dublês, sem banco nem rede.

INC-02, ADR-0001: pergunta pessoal é classificada antes do cache e nunca lê nem grava cache.
Falha do hr-fake ou do provider: falhar fechado (503, nada inventado, nada cacheado).
"""

import json
import unittest
from unittest import mock

import httpx
from fastapi import HTTPException

from assistant import main
from assistant.schemas import AskRequest

CARLOS = {"name": "Carlos Lima", "cpf": "000.000.000-00", "salary": "R$ 0,00",
          "vacation_days": 7, "benefits": ["vale-refeição"]}
CHUNK = {"doc_id": "ferias", "title": "Férias", "content": "As férias são de 30 dias.", "doc_hash": "h1"}


def erro_http():
    return httpx.ConnectError("indisponível")


class FluxoAsk(unittest.TestCase):
    def setUp(self):
        self.cache = mock.Mock()
        self.cache.get_exact.return_value = None
        self.cache.get_semantic.return_value = None
        self.llm = mock.Mock()
        self.llm.embed.return_value = [[0.0] * 4]
        self.llm.chat.return_value = (json.dumps({"answer": "resposta", "sources": ["ferias"]}), {})
        self.hr = mock.Mock(wraps=main.hr)
        self.hr.get_employee = mock.Mock(return_value=CARLOS)
        self.retrieval = mock.Mock()
        self.retrieval.search.return_value = [CHUNK]
        self.knowledge = mock.Mock()
        self.knowledge.generation.return_value = 0
        for name in ("cache", "llm", "hr", "retrieval", "knowledge"):
            patcher = mock.patch.object(main, name, getattr(self, name))
            patcher.start()
            self.addCleanup(patcher.stop)

    def ask(self, question, employee="E002"):
        return main.ask(AskRequest(question=question), x_tenant_id="estrela", x_employee_id=employee)

    def assert_sem_cache(self):
        self.cache.get_exact.assert_not_called()
        self.cache.get_semantic.assert_not_called()
        self.cache.put_exact.assert_not_called()
        self.cache.put_semantic.assert_not_called()

    def test_pergunta_pessoal_nao_le_nem_grava_cache(self):
        self.cache.get_exact.return_value = {"answer": "Saldo de férias disponível: 18 dias.", "sources": []}
        resposta = self.ask("Quantos dias de férias eu tenho?")
        self.assertEqual(resposta["origin"], "model")
        self.hr.get_employee.assert_called_once_with("estrela", "E002")
        self.assert_sem_cache()

    def test_pergunta_de_politica_continua_usando_cache(self):
        self.ask("Com quantos dias de antecedência preciso pedir férias?")
        self.cache.get_exact.assert_called_once()
        self.cache.put_exact.assert_called_once()
        self.cache.put_semantic.assert_called_once()

    def test_falha_do_hr_falha_fechado(self):
        self.hr.get_employee.side_effect = erro_http()
        with self.assertRaises(HTTPException) as ctx:
            self.ask("Quantos dias de férias eu tenho?")
        self.assertEqual(ctx.exception.status_code, 503)
        self.llm.chat.assert_not_called()
        self.assert_sem_cache()

    def test_falha_do_provider_no_chat_falha_fechado(self):
        self.llm.chat.side_effect = erro_http()
        with self.assertRaises(HTTPException) as ctx:
            self.ask("Com quantos dias de antecedência preciso pedir férias?")
        self.assertEqual(ctx.exception.status_code, 503)
        self.cache.put_exact.assert_not_called()
        self.cache.put_semantic.assert_not_called()

    def test_falha_do_provider_no_embedding_falha_fechado(self):
        self.llm.embed.side_effect = erro_http()
        with self.assertRaises(HTTPException) as ctx:
            self.ask("Com quantos dias de antecedência preciso pedir férias?")
        self.assertEqual(ctx.exception.status_code, 503)
        self.cache.put_exact.assert_not_called()
        self.cache.put_semantic.assert_not_called()


if __name__ == "__main__":
    unittest.main()
