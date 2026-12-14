import unittest

from django.apps import apps


def load_tests(loader, testes, padrao):
    # with the module left out of the installation (MODULOS=nenhum), its tests do not apply
    if not apps.is_installed("notificacoes"):
        return unittest.TestSuite()
    return loader.discover(start_dir=__path__[0], pattern=padrao or "test*.py", top_level_dir=None)
