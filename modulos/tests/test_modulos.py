"""The modules' contract, checked with a module that only exists in the tests (modulos/tests/exemplo)."""

from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from modulos import Modulo, ligado
from modulos.checks import conferir_modulos
from modulos.instalacao import apps_dos_modulos
from modulos.registro import instalados, obter
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import servicos
from trabalho.tests.fabrica import membro, organizacao_com_admin

COM_O_EXEMPLO = override_settings(
    INSTALLED_APPS=[*settings.INSTALLED_APPS, "modulos.tests.exemplo"],
    ROOT_URLCONF="modulos.tests.urls",
)


class InstalacaoTestes(SimpleTestCase):
    def test_nomes_viram_apps(self):
        publicados = [SimpleNamespace(name="horas", value="cardume_horas")]
        with mock.patch("modulos.instalacao.entry_points", return_value=publicados):
            apps = apps_dos_modulos(["horas", " minha_empresa.relatorios ", "horas", "", "cardume_horas"])
        self.assertEqual(apps, ["cardume_horas", "minha_empresa.relatorios"])

    def test_sem_modulos_o_nucleo_basta(self):
        self.assertEqual(instalados(), [])


class ConferenciasTestes(SimpleTestCase):
    def conferir(self, *modulos):
        with mock.patch("modulos.checks.instalados", return_value=list(modulos)):
            return [erro.id for erro in conferir_modulos(None)]

    def test_codigo_valido_e_unico(self):
        self.assertEqual(self.conferir(Modulo("horas", "Horas"), Modulo("contatos", "Contatos")), [])
        self.assertEqual(self.conferir(Modulo("Horas!", "Horas")), ["modulos.E001"])
        self.assertEqual(self.conferir(Modulo("h", "Horas")), ["modulos.E001"])
        self.assertEqual(self.conferir(Modulo("horas", "Horas"), Modulo("horas", "Outro")), ["modulos.E002"])

    def test_codigo_nao_pode_esconder_rotas_do_nucleo(self):
        self.assertEqual(self.conferir(Modulo("fluxos", "Fluxos")), ["modulos.E003"])
        self.assertEqual(self.conferir(Modulo("configuracoes", "Configurações")), ["modulos.E003"])


@COM_O_EXEMPLO
class ModuloNaOrganizacaoTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana)
        self.client.force_login(self.ana)

    def ligar(self, *codigos):
        resposta = self.client.post(
            reverse("configuracoes", args=[self.slug]), {"secao": "modulos", "modulos": list(codigos)}
        )
        self.assertRedirects(resposta, reverse("configuracoes", args=[self.slug]))
        self.organizacao.refresh_from_db()

    def test_registro(self):
        self.assertEqual([modulo.codigo for modulo in instalados()], ["exemplo"])
        self.assertEqual(obter("exemplo").titulo, "Exemplo")
        self.assertIsNone(obter("contatos"))
        self.assertFalse(ligado(self.organizacao, "contatos"))

    def test_desligado_nao_aparece(self):
        self.assertFalse(ligado(self.organizacao, "exemplo"))
        self.assertEqual(self.client.get(reverse("exemplo:inicio", args=[self.slug])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("trabalho:painel", args=[self.slug])), ">Exemplo</a>")
        self.assertNotContains(
            self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero])), "painel-de-exemplo"
        )

    def test_ligado_entra_no_menu_nas_paginas_e_no_card(self):
        self.ligar("exemplo")
        self.assertTrue(ligado(self.organizacao, "exemplo"))
        url = reverse("exemplo:inicio", args=[self.slug])
        self.assertContains(self.client.get(url), "Página do exemplo em Agência Maré")
        painel = self.client.get(reverse("trabalho:painel", args=[self.slug]))
        self.assertContains(painel, f'<a href="{url}" >Exemplo</a>', html=False)
        card = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(card, f"Painel do card #{self.card.numero}")

    def test_desligar_de_novo(self):
        self.ligar("exemplo")
        self.ligar()
        self.assertEqual(self.organizacao.estado_dos_modulos, {"exemplo": False})
        self.assertEqual(self.client.get(reverse("exemplo:inicio", args=[self.slug])).status_code, 404)

    def test_cada_organizacao_escolhe_os_seus(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        self.ligar("exemplo")
        self.assertFalse(ligado(outra, "exemplo"))

    def test_modulo_desconhecido(self):
        with self.assertRaises(ValidationError):
            organizacoes.escolher_modulos(self.organizacao, ["contatos"])

    def test_so_administradores_escolhem(self):
        bia = membro(self.organizacao, "bia@example.com", papel=Membro.Papel.MEMBRO)
        self.client.force_login(bia)
        url = reverse("configuracoes", args=[self.slug])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"secao": "modulos", "modulos": ["exemplo"]}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("trabalho:painel", args=[self.slug])), url)

    def test_pagina_de_configuracoes_lista_os_modulos(self):
        resposta = self.client.get(reverse("configuracoes", args=[self.slug]))
        self.assertContains(resposta, "Um módulo que só existe nos testes.")
        self.assertContains(resposta, 'value="exemplo"')
