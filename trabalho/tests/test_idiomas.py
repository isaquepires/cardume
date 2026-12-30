"""The interface in English: the language switch, the translated screens and the catalog in locale/."""

import ast
import gettext
import re
from datetime import date
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone, translation

from trabalho import servicos
from trabalho.forms import NovoFluxoForm
from trabalho.models import Evento

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin

CATALOGO = Path(settings.BASE_DIR) / "locale" / "en" / "LC_MESSAGES"
MARCADOR = re.compile(r"%\(\w+\)s")


def ler_po(caminho):
    """The entries of a .po file, header left out: a list of dicts with msgctxt, msgid, msgid_plural, msgstr (a list)
    and fuzzy."""
    entradas = []
    for bloco in caminho.read_text().strip().split("\n\n"):
        entrada = {"msgctxt": None, "msgid_plural": None, "msgstr": [], "fuzzy": False}
        ultimo = None
        for linha in bloco.splitlines():
            if linha.startswith("#,"):
                entrada["fuzzy"] = entrada["fuzzy"] or "fuzzy" in linha
            elif linha.startswith('"'):
                texto = ast.literal_eval(linha)
                if ultimo == "msgstr":
                    entrada["msgstr"][-1] += texto
                else:
                    entrada[ultimo] += texto
            elif not linha.startswith("#"):
                chave, _, valor = linha.partition(" ")
                texto = ast.literal_eval(valor)
                if chave.startswith("msgstr"):
                    entrada["msgstr"].append(texto)
                    ultimo = "msgstr"
                else:
                    entrada[chave] = texto
                    ultimo = chave
        if entrada["msgid"]:
            entradas.append(entrada)
    return entradas


class CatalogoTestes(SimpleTestCase):
    """Run `makemessages` and `compilemessages` (see CONTRIBUTING.md) when these fail."""

    def setUp(self):
        self.entradas = ler_po(CATALOGO / "django.po")

    def test_tudo_traduzido(self):
        self.assertGreater(len(self.entradas), 250)
        for entrada in self.entradas:
            with self.subTest(msgid=entrada["msgid"]):
                self.assertFalse(entrada["fuzzy"], "fuzzy entry: check the translation and remove the flag")
                self.assertTrue(all(entrada["msgstr"]), "missing translation")

    def test_traducoes_usam_os_mesmos_marcadores(self):
        for entrada in self.entradas:
            marcadores = set(MARCADOR.findall(entrada["msgid"])) | set(MARCADOR.findall(entrada["msgid_plural"] or ""))
            for traducao in entrada["msgstr"]:
                with self.subTest(msgid=entrada["msgid"]):
                    self.assertEqual(set(MARCADOR.findall(traducao)), marcadores)
                    self.assertEqual(traducao.count("<a "), entrada["msgid"].count("<a "))

    def test_mo_compilado_do_po_atual(self):
        with open(CATALOGO / "django.mo", "rb") as arquivo:
            mo = gettext.GNUTranslations(arquivo)
        for entrada in self.entradas:
            with self.subTest(msgid=entrada["msgid"]):
                if entrada["msgid_plural"]:
                    traducoes = [mo.ngettext(entrada["msgid"], entrada["msgid_plural"], n) for n in (1, 2)]
                    self.assertEqual(traducoes, entrada["msgstr"])
                elif entrada["msgctxt"]:
                    self.assertEqual(mo.pgettext(entrada["msgctxt"], entrada["msgid"]), entrada["msgstr"][0])
                else:
                    self.assertEqual(mo.gettext(entrada["msgid"]), entrada["msgstr"][0])


class InterfaceEmInglesTestes(TestCase):
    def setUp(self):
        # requests activate a language for the whole thread; put the default back for the tests that follow
        self.addCleanup(translation.activate, settings.LANGUAGE_CODE)
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.quadro = fluxo(self.organizacao, self.ana)
        self.card = servicos.criar_card(
            self.organizacao, "Site da padaria", self.ana, coluna=self.quadro.colunas.first()
        )
        # a date of this year: the board shows other years' dates with the year
        self.prazo = date(timezone.localdate().year, 1, 15)
        servicos.editar_card(self.card, self.ana, prazo=self.prazo)
        self.client.force_login(self.ana)

    def url(self, nome, *args):
        return reverse(f"trabalho:{nome}", args=[self.slug, *args])

    def em_ingles(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"

    def test_portugues_e_o_padrao(self):
        resposta = self.client.get(self.url("painel"))
        self.assertContains(resposta, '<html lang="pt-br">')
        self.assertContains(resposta, "Minhas tarefas")
        self.assertContains(resposta, 'value="en" lang="en"')

    def test_botao_troca_o_idioma_e_volta_para_a_mesma_pagina(self):
        painel = self.url("painel")
        resposta = self.client.post(reverse("set_language"), {"language": "en", "next": painel})
        self.assertRedirects(resposta, painel)
        resposta = self.client.get(painel)
        self.assertContains(resposta, '<html lang="en">')
        self.assertContains(resposta, "My tasks")
        self.assertContains(resposta, "Sign out")
        self.assertContains(resposta, 'value="pt-br" lang="pt-BR"')
        self.client.post(reverse("set_language"), {"language": "pt-br", "next": painel})
        self.assertContains(self.client.get(painel), "Minhas tarefas")

    def test_segue_o_idioma_do_navegador(self):
        resposta = self.client.get(self.url("painel"), headers={"Accept-Language": "en-US,en;q=0.9"})
        self.assertContains(resposta, "My tasks")

    def test_telas_em_ingles(self):
        servicos.criar_tarefa(self.organizacao, "Briefing", self.ana, card=self.card, responsavel=self.ana)
        servicos.editar_card(self.card, self.ana, tags=[servicos.criar_tag(self.organizacao, "Urgente")])
        servicos.comentar(self.card, self.ana, "Primeiro contato feito.")
        self.em_ingles()
        paginas = {
            self.url("painel"): "Your open tasks",
            self.url("fluxos"): "Create flow",
            self.url("novo_fluxo"): "Intake\nTo do\nDoing\nDone",
            self.url("quadro", self.quadro.pk): "New card",
            self.url("configurar_fluxo", self.quadro.pk): "WIP limit",
            self.url("card", self.card.numero): "created the card.",
            self.url("cards"): "Where it is",
            self.url("tarefas"): "No due date",
            self.url("tags"): "1 card<",
            reverse("membros", args=[self.slug]): "Access profiles",
        }
        for pagina, texto in paginas.items():
            with self.subTest(pagina=pagina):
                resposta = self.client.get(pagina)
                self.assertContains(resposta, texto)
                self.assertContains(resposta, "Skip to content")

    def test_datas_no_formato_do_idioma(self):
        quadro = self.url("quadro", self.quadro.pk)
        self.assertContains(self.client.get(quadro), "15/01")
        self.em_ingles()
        self.assertContains(self.client.get(quadro), "Jan 15")
        self.assertContains(self.client.get(self.url("card", self.card.numero)), f"01/15/{self.prazo.year}")

    def test_quadro_entrega_os_textos_do_script_traduzidos(self):
        self.em_ingles()
        resposta = self.client.get(self.url("quadro", self.quadro.pk))
        self.assertContains(resposta, 'data-texto-contagem="{total} of {limite}"')
        self.assertContains(resposta, 'data-texto-movido="{card} is in {coluna}."')

    def test_mensagens_e_erros_em_ingles(self):
        self.em_ingles()
        resposta = self.client.post(self.url("editar_card", self.card.numero), {"titulo": ""}, follow=True)
        self.assertContains(resposta, "Could not save.")
        resposta = self.client.post(self.url("comentar", self.card.numero), {"texto": ""}, headers={"HX-Request": "true"})
        self.assertContains(resposta, "The comment is empty.", status_code=422)


class TextosGuardadosTestes(TestCase):
    """What is saved in the database stays the same; it is shown in the reader's language."""

    def setUp(self):
        self.addCleanup(translation.activate, settings.LANGUAGE_CODE)
        self.organizacao, self.ana = organizacao_com_admin()

    def test_campos_editados_no_idioma_de_quem_le(self):
        bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        card = servicos.criar_card(self.organizacao, "Site", self.ana)
        servicos.editar_card(card, self.ana, titulo="Site novo", lider=bia, equipe=[bia])
        evento = card.eventos.get(tipo=Evento.Tipo.EDITADO)
        self.assertEqual(evento.dados["campos"], ["titulo", "lider", "equipe"])
        with translation.override("en"):
            self.assertEqual(evento.campos_editados, ["title", "lead", "team"])

    def test_eventos_antigos_com_nomes_em_portugues(self):
        card = servicos.criar_card(self.organizacao, "Site", self.ana)
        evento = Evento.objects.create(
            card=card, tipo=Evento.Tipo.EDITADO, autor=self.ana, dados={"campos": ["título", "líder", "xyz"]}
        )
        with translation.override("en"):
            self.assertEqual(evento.campos_editados, ["title", "lead", "xyz"])
        self.assertEqual(evento.campos_editados, ["título", "líder", "xyz"])

    def test_colunas_padrao_no_idioma_de_quem_cria(self):
        with translation.override("en"):
            form = NovoFluxoForm(membro=membro_de(self.organizacao, self.ana))
            self.assertEqual(form.fields["colunas"].initial, "Intake\nTo do\nDoing\nDone")
            novo = servicos.criar_fluxo(self.organizacao, "Sales", self.ana)
        self.assertEqual(list(novo.colunas.values_list("nome", flat=True)), ["Intake", "To do", "Doing", "Done"])
        self.assertEqual(servicos.colunas_padrao(), ["Entrada", "A fazer", "Fazendo", "Concluído"])
