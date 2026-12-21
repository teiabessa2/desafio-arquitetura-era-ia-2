"""Chave do cache por empresa e geração da base (INC-01, ADR-0001)."""

import unittest

from assistant import cache

PERGUNTA = "Qual o valor do vale-refeição?"


class ChaveExataTest(unittest.TestCase):
    def test_mesma_empresa_mesma_geracao_mesma_chave(self):
        # reaproveitamento desejado: Carlos repete a pergunta da Ana
        self.assertEqual(cache.exact_key("estrela", 0, PERGUNTA),
                         cache.exact_key("estrela", 0, "  qual o valor do VALE-REFEIÇÃO? "))

    def test_empresas_diferentes_chaves_diferentes(self):
        self.assertNotEqual(cache.exact_key("estrela", 0, PERGUNTA), cache.exact_key("boreal", 0, PERGUNTA))

    def test_geracoes_diferentes_chaves_diferentes(self):
        self.assertNotEqual(cache.exact_key("estrela", 0, PERGUNTA), cache.exact_key("estrela", 1, PERGUNTA))


if __name__ == "__main__":
    unittest.main()
