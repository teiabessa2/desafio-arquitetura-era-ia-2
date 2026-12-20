"""Política de captura por ambiente (INC-06, ADR-0005)."""

import unittest
from unittest import mock

from assistant import config, telemetry


class FakeSpan:
    def __init__(self):
        self.attributes = {}

    def set_attribute(self, key, value):
        self.attributes[key] = value


class CaptureTest(unittest.TestCase):
    def capture_in(self, env):
        span = FakeSpan()
        with mock.patch.object(config, "APP_ENV", env):
            telemetry.capture(span, "gen_ai.input.messages", "conteúdo")
        return span.attributes

    def test_production_nao_grava_conteudo(self):
        self.assertEqual(self.capture_in("production"), {})

    def test_development_grava_conteudo(self):
        self.assertEqual(self.capture_in("development"), {"gen_ai.input.messages": "conteúdo"})

    def test_ambiente_desconhecido_nao_grava(self):
        self.assertEqual(self.capture_in("staging"), {})


if __name__ == "__main__":
    unittest.main()
