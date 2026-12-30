"""The modules' contract, checked with a module that only exists in the tests (modulos/tests/exemplo)."""

from io import StringIO
from types import SimpleNamespace
from unittest import mock

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db.models import ProtectedError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from modulos import Modulo, Permissao, ligado
from modulos.checks import conferir_modulos
from modulos.instalacao import apps_dos_modulos
from modulos.registro import disponiveis, instalados, obter, requisitos
from organizacoes import servicos as organizacoes
from organizacoes.admin import PlanoForm
from organizacoes.models import Membro, Plano
from trabalho import servicos
from trabalho.tests.fabrica import membro, organizacao_com_admin, pessoa

from . import APPS_DO_NUCLEO, SO_O_NUCLEO

COM_O_EXEMPLO = override_settings(
    INSTALLED_APPS=[*APPS_DO_NUCLEO, "modulos.tests.exemplo"],
    ROOT_URLCONF="modulos.tests.urls",
)


class InstalacaoTestes(SimpleTestCase):
    def test_nomes_viram_apps(self):
        publicados = [SimpleNamespace(name="horas", value="cardume_horas")]
        with mock.patch("modulos.instalacao.entry_points", return_value=publicados):
            apps = apps_dos_modulos(["horas", " minha_empresa.relatorios ", "horas", "", "cardume_horas"])
        self.assertEqual(apps, ["cardume_horas", "minha_empresa.relatorios"])

    @SO_O_NUCLEO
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

    def test_permissoes_comecam_pelo_codigo_do_modulo(self):
        def horas(*codigos):
            return Modulo("horas", "Horas", permissoes=tuple(Permissao(codigo, codigo) for codigo in codigos))

        self.assertEqual(self.conferir(horas("horas.registrar", "horas.ver_todas")), [])
        self.assertEqual(self.conferir(horas("cards.editar")), ["modulos.E004"])
        self.assertEqual(self.conferir(horas("horas")), ["modulos.E004"])
        self.assertEqual(self.conferir(horas("horas.Registrar!")), ["modulos.E004"])
        self.assertEqual(self.conferir(horas("horas.registrar", "horas.registrar")), ["modulos.E005"])

    def test_modulo_que_precisa_de_outro(self):
        caixa = Modulo("caixa", "Caixa", requer=("contatos",))
        self.assertEqual(self.conferir(caixa, Modulo("contatos", "Contatos")), [])
        self.assertEqual(self.conferir(caixa), ["modulos.E006"])

    def test_requisitos_em_cadeia(self):
        modulos = [Modulo("a", "A", requer=("b",)), Modulo("b", "B", requer=("c", "a")), Modulo("c", "C")]
        with mock.patch("modulos.registro.instalados", return_value=modulos):
            self.assertEqual(requisitos("a"), {"a", "b", "c"})
            self.assertEqual(requisitos("c"), set())
            self.assertEqual(requisitos("nao-existe"), set())
            organizacao = mock.Mock(plano=None, estado_dos_modulos={})
            self.assertTrue(ligado(organizacao, "a"), "a cycle does not loop forever")
            organizacao.estado_dos_modulos = {"c": False}
            self.assertFalse(ligado(organizacao, "a"))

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
        self.assertNotContains(self.client.get(reverse("trabalho:painel", args=[self.slug])), "<span>Exemplo</span></a>")
        self.assertNotContains(
            self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero])), "painel-de-exemplo"
        )

    def test_ligado_entra_no_menu_nas_paginas_e_no_card(self):
        self.ligar("exemplo")
        self.assertTrue(ligado(self.organizacao, "exemplo"))
        url = reverse("exemplo:inicio", args=[self.slug])
        self.assertContains(self.client.get(url), "Página do exemplo em Agência Maré")
        painel = self.client.get(reverse("trabalho:painel", args=[self.slug]))
        self.assertContains(painel, f'<a href="{url}"><svg class="icone')
        self.assertContains(painel, "<span>Exemplo</span></a>")
        card = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(card, f"Painel do card #{self.card.numero}")
        self.assertContains(card, '<section class="bloco" id="painel-de-exemplo">', html=False)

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


@COM_O_EXEMPLO
class PlanosTestes(TestCase):
    """The installation sets which modules each organization may use; the organization turns on or off only those."""

    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana)
        self.client.force_login(self.ana)
        organizacoes.escolher_modulos(self.organizacao, ["exemplo"])
        self.basico = Plano.objects.create(nome="Básico")
        self.completo = Plano.objects.create(nome="Completo", modulos=["exemplo"])

    def no_plano(self, plano):
        self.organizacao.plano = plano
        self.organizacao.save()

    def test_sem_plano_tudo_que_esta_instalado(self):
        self.assertEqual([modulo.codigo for modulo in disponiveis(self.organizacao)], ["exemplo"])
        self.assertTrue(ligado(self.organizacao, "exemplo"))

    def test_fora_do_plano_o_modulo_some(self):
        self.no_plano(self.basico)
        self.assertEqual(disponiveis(self.organizacao), [])
        self.assertFalse(ligado(self.organizacao, "exemplo"))
        self.assertEqual(self.client.get(reverse("exemplo:inicio", args=[self.slug])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("trabalho:painel", args=[self.slug])), "<span>Exemplo</span></a>")
        self.assertNotContains(
            self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero])), "painel-de-exemplo"
        )

    def test_no_plano_o_modulo_funciona(self):
        self.no_plano(self.completo)
        self.assertTrue(ligado(self.organizacao, "exemplo"))
        self.assertEqual(self.client.get(reverse("exemplo:inicio", args=[self.slug])).status_code, 200)

    def test_organizacao_nao_liga_o_que_esta_fora_do_plano(self):
        self.no_plano(self.basico)
        with self.assertRaisesMessage(ValidationError, "Fora do plano da organização: exemplo."):
            organizacoes.escolher_modulos(self.organizacao, ["exemplo"])
        resposta = self.client.post(reverse("configuracoes", args=[self.slug]), {"secao": "modulos", "modulos": ["exemplo"]})
        self.assertRedirects(resposta, reverse("configuracoes", args=[self.slug]))
        self.assertFalse(ligado(self.organizacao, "exemplo"))

    def test_escolha_fora_do_plano_fica_guardada(self):
        self.no_plano(self.basico)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.organizacao.estado_dos_modulos, {"exemplo": True})
        self.no_plano(self.completo)
        self.assertTrue(ligado(self.organizacao, "exemplo"))

    def test_pagina_de_configuracoes_mostra_o_plano(self):
        self.no_plano(self.basico)
        resposta = self.client.get(reverse("configuracoes", args=[self.slug]))
        self.assertContains(resposta, "A organização está no plano Básico.")
        self.assertContains(resposta, "Fora do plano")
        self.assertContains(resposta, 'value="exemplo" disabled>', html=False)
        self.assertNotContains(resposta, "Salvar módulos")
        self.no_plano(self.completo)
        resposta = self.client.get(reverse("configuracoes", args=[self.slug]))
        self.assertContains(resposta, 'value="exemplo" checked>', html=False)
        self.assertNotContains(resposta, "Fora do plano")
        self.assertContains(resposta, "Salvar módulos")

    def test_organizacoes_novas_recebem_o_plano_padrao(self):
        self.assertIsNone(organizacoes.criar_organizacao("Sem padrão", self.ana).plano)
        self.basico.padrao = True
        self.basico.save()
        self.assertEqual(organizacoes.criar_organizacao("Nova", self.ana).plano, self.basico)

    def test_um_so_plano_padrao(self):
        self.basico.padrao = True
        self.basico.save()
        self.completo.padrao = True
        with self.assertRaisesMessage(ValidationError, "Já existe um plano padrão."):
            self.completo.full_clean()

    def test_plano_em_uso_nao_e_apagado(self):
        self.no_plano(self.basico)
        with self.assertRaises(ProtectedError):
            self.basico.delete()

    def test_admin_escolhe_entre_os_modulos_instalados(self):
        plano = Plano.objects.create(nome="Antigo", modulos=["exemplo", "relatorios"])
        form = PlanoForm({"nome": "Antigo", "modulos": []}, instance=plano)
        self.assertEqual(list(form.fields["modulos"].choices), [("exemplo", "Exemplo")])
        self.assertTrue(form.is_valid(), form.errors)
        # "relatorios" is not installed now, and stays in the plan for when it comes back
        self.assertEqual(form.save().modulos, ["relatorios"])
        self.assertFalse(PlanoForm({"nome": "Outro", "modulos": ["relatorios"]}).is_valid())

    def test_lista_de_planos_no_admin(self):
        self.no_plano(self.completo)
        dono = pessoa("dono@example.com")
        dono.is_staff = dono.is_superuser = True
        dono.save()
        self.client.force_login(dono)
        # the admin filled its list with every module's models before this test took the modules out
        instalados = {modelo: tela for modelo, tela in admin.site._registry.items() if modelo._meta.app_config}
        self.enterContext(mock.patch.object(admin.site, "_registry", instalados))
        resposta = self.client.get(reverse("admin:organizacoes_plano_changelist"))
        self.assertContains(resposta, "Completo")
        self.assertContains(resposta, '<td class="field-lista_de_modulos">Exemplo</td>', html=True)
        self.assertContains(resposta, '<td class="field-organizacoes">1</td>', html=True)
        self.assertEqual(self.client.get(reverse("admin:organizacoes_plano_add")).status_code, 200)


@COM_O_EXEMPLO
class PermissoesDeModuloTestes(TestCase):
    """A module declares its permissions; the built-in profiles and the custom ones get them like the core's."""

    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        organizacoes.escolher_modulos(self.organizacao, ["exemplo"])
        self.url = reverse("exemplo:inicio", args=[self.slug])

    def test_perfis_prontos(self):
        bia = membro(self.organizacao, "bia@example.com")
        caio = membro(self.organizacao, "caio@example.com", papel=Membro.Papel.CONVIDADO)
        for usuario, status in ((self.ana, 200), (bia, 200), (caio, 403)):
            with self.subTest(usuario=usuario.email):
                self.client.force_login(usuario)
                self.assertEqual(self.client.get(self.url).status_code, status)

    def test_perfil_personalizado_e_tabela(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Só o exemplo", ["exemplo.ver"])
        dora = membro(self.organizacao, "dora@example.com")
        organizacoes.alterar_papel(Membro.objects.get(usuario=dora), f"perfil:{perfil.pk}")
        self.client.force_login(dora)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.client.force_login(self.ana)
        tabela = self.client.get(reverse("perfis", args=[self.slug]))
        self.assertContains(tabela, "Ver a página do exemplo")
        self.assertContains(self.client.get(reverse("novo_perfil", args=[self.slug])), 'value="exemplo.ver"')

    def test_permissao_de_modulo_fora_do_plano_fica_guardada(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Só o exemplo", ["exemplo.ver"])
        self.organizacao.plano = Plano.objects.create(nome="Básico")
        self.organizacao.save()
        self.client.force_login(self.ana)
        formulario = self.client.get(reverse("perfil", args=[self.slug, perfil.pk]))
        self.assertNotContains(formulario, 'value="exemplo.ver"')
        organizacoes.alterar_perfil(perfil, "Leitura", ["fluxos.ver_publicos"])
        perfil.refresh_from_db()
        self.assertEqual(perfil.permissoes, ["exemplo.ver", "fluxos.ver_publicos"])


class TrabalhadorTestes(SimpleTestCase):
    """The platform's worker calls every installed module's periodic functions; one failing stops none of the
    others."""

    def test_uma_falha_nao_para_as_outras(self):
        from modulos.management.commands import trabalhador

        chamadas = []

        def quebra():
            raise RuntimeError("boom")

        tarefas = [("a", "a.quebra", quebra), ("b", "b.anota", lambda: chamadas.append("b"))]
        with self.assertLogs("cardume.trabalhador", "ERROR") as logs:
            trabalhador.uma_rodada(tarefas)
        self.assertEqual(chamadas, ["b"])
        self.assertIn("[ERROR] a.quebra (module a) failed", logs.output[0])

    def test_laco_para_com_o_sinal(self):
        from modulos.management.commands import trabalhador

        rodadas = []

        class Parar:
            def __init__(self):
                self.vezes = 0

            def is_set(self):
                return self.vezes >= 2

            def set(self):
                pass

            def wait(self, _segundos):
                self.vezes += 1

        with (
            mock.patch.object(trabalhador.threading, "Event", Parar),
            mock.patch.object(trabalhador.signal, "signal"),
            mock.patch.object(trabalhador, "periodicas", return_value=[("x", "x.y", lambda: rodadas.append(1))]),
            mock.patch.object(trabalhador, "close_old_connections"),
        ):
            saida = StringIO()
            call_command("trabalhador", "--intervalo", "1", stdout=saida)
        self.assertEqual(rodadas, [1, 1])
        self.assertIn("Worker running every 1s: x.y.", saida.getvalue())
