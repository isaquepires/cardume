from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from organizacoes.models import Organizacao


class ExemploTestes(TestCase):
    @override_settings(DEBUG=True)
    def test_cria_e_recria_a_organizacao_de_exemplo(self):
        call_command("criar_exemplo", stdout=StringIO())
        call_command("criar_exemplo", stdout=StringIO())
        organizacao = Organizacao.objects.get(slug="exemplo")
        self.assertEqual(organizacao.fluxos.count(), 4)
        self.assertEqual(set(organizacao.fluxos.values_list("categoria", flat=True)), {"Clientes", "Interno"})
        self.assertGreater(organizacao.cards.count(), 10)
        self.assertEqual(organizacao.membros.count(), 4)

    @override_settings(DEBUG=True)
    def test_em_ingles(self):
        call_command("criar_exemplo", idioma="en", stdout=StringIO())
        organizacao = Organizacao.objects.get(slug="exemplo")
        self.assertEqual(organizacao.nome, "Tide Agency (example)")
        self.assertEqual(sorted(organizacao.fluxos.values_list("nome", flat=True)), ["Finance", "Hiring", "Production", "Sales"])
        site = organizacao.cards.get(titulo="Warm Loaf Bakery: new website")
        self.assertEqual(site.descricao, "Example client. New website, with the menu and online orders.")
        self.assertTrue(site.filhos.filter(titulo="Contact page").exists())

    @override_settings(DEBUG=False)
    def test_recusa_fora_do_desenvolvimento(self):
        with self.assertRaises(CommandError):
            call_command("criar_exemplo")
