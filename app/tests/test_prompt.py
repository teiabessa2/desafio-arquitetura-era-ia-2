"""Minimização de CPF e salário no prompt (INC-06, ADR-0005)."""

import unittest

from assistant.prompt import build_messages

ANA = {"name": "Ana Souza", "cpf": "418.273.905-61", "salary": "R$ 4.850,00",
       "vacation_days": 18, "benefits": ["vale-refeição", "plano de saúde"]}


def user_message(question):
    return build_messages("estrela", question, [], ANA)[1]["content"]


class MinimizacaoTest(unittest.TestCase):
    def test_pergunta_de_ferias_sem_cpf_nem_salario(self):
        user = user_message("Quantos dias de férias eu tenho?")
        self.assertIn("18 dias", user)
        self.assertNotIn(ANA["cpf"], user)
        self.assertNotIn(ANA["salary"], user)

    def test_pergunta_de_cpf_traz_so_o_cpf(self):
        user = user_message("Qual é o meu CPF cadastrado?")
        self.assertIn(ANA["cpf"], user)
        self.assertNotIn(ANA["salary"], user)

    def test_pergunta_de_salario_traz_so_o_salario(self):
        user = user_message("Qual é o meu salário?")
        self.assertIn(ANA["salary"], user)
        self.assertNotIn(ANA["cpf"], user)

    def test_system_continua_com_data_e_hora(self):
        system = build_messages("estrela", "Quantos dias de férias eu tenho?", [], ANA)[0]["content"]
        self.assertIn("Data e hora atual:", system)


if __name__ == "__main__":
    unittest.main()
