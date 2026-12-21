"""Minimização de CPF e salário no prompt (INC-06, ADR-0005) e ordem do prompt (INC-04, ADR-0003)."""

import unittest

from assistant.prompt import MANUAL, build_messages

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


def system(question="Com quantos dias de antecedência preciso pedir férias?"):
    return build_messages("estrela", question, [], None)[0]["content"]


class OrdemDoPromptTest(unittest.TestCase):
    """INC-04, ADR-0003: do mais estável para o mais variável, para o cache de prefixo do provider."""

    def test_system_comeca_com_o_manual(self):
        self.assertTrue(system().startswith(MANUAL))

    def test_data_e_hora_e_a_ultima_linha_do_system(self):
        last = system().rstrip("\n").splitlines()[-1]
        self.assertRegex(last, r"^Data e hora atual: \d{4}-\d{2}-\d{2}T\d{2}:\d{2}")

    def test_prefixo_comum_entre_chamadas_cobre_o_manual(self):
        a = build_messages("estrela", "Pergunta um?", [], None)
        b = build_messages("boreal", "Outra pergunta?", [], ANA)
        prefix = 0
        for x, y in zip(str(a), str(b)):
            if x != y:
                break
            prefix += 1
        self.assertGreaterEqual(prefix, len(MANUAL))


if __name__ == "__main__":
    unittest.main()
