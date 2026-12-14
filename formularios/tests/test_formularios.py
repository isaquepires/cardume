"""Forms: building them, answering them (public or for members only) and the cards their answers become."""

import time
import unittest
from unittest import mock

from django.apps import apps
from django.core import signing
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from formularios import servicos
from formularios.forms import ASSINATURA
from formularios.models import Formulario, Pergunta, Resposta
from organizacoes import servicos as organizacoes
from trabalho.models import Card
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

Tipo = Pergunta.Tipo


def aberto_ha(segundos):
    """A signed opening time this many seconds ago."""
    with mock.patch("django.core.signing.time.time", return_value=time.time() - segundos):
        return signing.TimestampSigner(salt=ASSINATURA).sign("1")


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.comercial = fluxo(self.organizacao, self.ana)
        self.entrada = self.comercial.colunas.order_by("ordem").first()
        self.formulario = Formulario.objects.create(organizacao=self.organizacao, nome="Orçamento", coluna=self.entrada)
        self.nome = Pergunta.objects.create(formulario=self.formulario, rotulo="Seu nome", obrigatoria=True, titulo=True, ordem=0)
        self.email = Pergunta.objects.create(formulario=self.formulario, rotulo="Email", tipo=Tipo.EMAIL, ordem=1)
        self.servico = Pergunta.objects.create(formulario=self.formulario, rotulo="Serviço", tipo=Tipo.LISTA, opcoes="Site\nCampanha", ordem=2)
        self.url = reverse("formularios:responder", args=[self.slug, self.formulario.chave])

    def dados(self, **mais):
        return {
            f"pergunta_{self.nome.pk}": "Marta Lopes", f"pergunta_{self.email.pk}": "marta@example.com",
            f"pergunta_{self.servico.pk}": "Site", "site": "", "aberto_em": aberto_ha(10), **mais,
        }


class ResponderTestes(Base):
    def test_resposta_vira_card(self):
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "Orçamento")
        self.assertNotContains(pagina, reverse("trabalho:fluxos", args=[self.slug]), msg_prefix="no menu for visitors")
        resposta = self.client.post(self.url, self.dados())
        self.assertContains(resposta, "Recebemos a sua resposta. Obrigado!")
        card = Card.objects.get(titulo="Marta Lopes")
        self.assertEqual(card.vinculos.get().coluna, self.entrada)
        self.assertIn("Email: marta@example.com", card.descricao)
        self.assertIsNone(card.criado_por)
        self.assertEqual(Resposta.objects.get().dados[2], ["Serviço", "Site"])

    def test_sem_titulo_o_card_leva_o_nome_do_formulario(self):
        self.nome.titulo = False
        self.nome.save()
        self.client.post(self.url, self.dados())
        self.assertTrue(Card.objects.get().titulo.startswith("Orçamento ("))

    def test_protecoes(self):
        self.client.post(self.url, self.dados(site="http://spam.example"))
        self.assertFalse(Card.objects.exists(), "the hidden field catches robots")
        self.assertContains(self.client.post(self.url, self.dados(aberto_em=aberto_ha(0))), "Envio rápido demais")
        self.assertContains(self.client.post(self.url, self.dados(aberto_em=aberto_ha(2 * 24 * 3600))), "tempo demais")
        self.assertContains(self.client.post(self.url, self.dados(aberto_em="falsificado")), "tempo demais")
        self.assertContains(self.client.post(self.url, self.dados(**{f"pergunta_{self.nome.pk}": ""})), "Este campo é obrigatório")
        with mock.patch.object(servicos, "LIMITE_POR_MINUTO", 1):
            self.client.post(self.url, self.dados())
            self.assertContains(self.client.post(self.url, self.dados()), "Muitas respostas agora")
        self.assertEqual(Card.objects.count(), 1)

    def test_fechado_interno_e_modulo_desligado(self):
        self.formulario.ativo = False
        self.formulario.save()
        self.assertContains(self.client.get(self.url), "não está recebendo respostas")
        self.formulario.ativo, self.formulario.publico = True, False
        self.formulario.save()
        self.assertRedirects(self.client.get(self.url), f"{reverse('account_login')}?next={self.url}", fetch_redirect_response=False)
        estranho, _admin = organizacao_com_admin("Outra", "zeca@example.com")
        self.client.force_login(_admin)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.force_login(self.bia)
        self.client.post(self.url, self.dados())
        self.assertEqual(Card.objects.get().criado_por, self.bia)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_tipos(self):
        for rotulo, tipo in (("Texto", Tipo.PARAGRAFO), ("Tel", Tipo.TELEFONE), ("Qtd", Tipo.NUMERO), ("Quando", Tipo.DATA), ("Já é cliente", Tipo.SIM_NAO)):
            Pergunta.objects.create(formulario=self.formulario, rotulo=rotulo, tipo=tipo, ordem=9)
        perguntas = {pergunta.rotulo: pergunta.pk for pergunta in self.formulario.perguntas.all()}
        self.client.post(self.url, self.dados(**{
            f"pergunta_{perguntas['Texto']}": "Um site novo", f"pergunta_{perguntas['Tel']}": "11 99999-0000",
            f"pergunta_{perguntas['Qtd']}": "1.500", f"pergunta_{perguntas['Quando']}": "2027-01-15",
            f"pergunta_{perguntas['Já é cliente']}": "sim",
        }))
        descricao = Card.objects.get().descricao
        for trecho in ("Texto: Um site novo", "Qtd: 1500", "Quando: 2027-01-15", "Já é cliente: Sim"):
            self.assertIn(trecho, descricao)


class EditorTestes(Base):
    def test_criar_alterar_e_apagar(self):
        self.client.force_login(self.bia)
        lista = reverse("formularios:lista", args=[self.slug])
        self.assertContains(self.client.get(lista), "Orçamento")
        novo = reverse("formularios:novo", args=[self.slug])
        dados = {
            "nome": "Inscrição", "descricao": "", "coluna": self.entrada.pk, "publico": "on", "ativo": "on", "agradecimento": "Até logo!",
            "perguntas-TOTAL_FORMS": 2, "perguntas-INITIAL_FORMS": 0,
            "perguntas-0-rotulo": "Nome", "perguntas-0-tipo": "texto", "perguntas-0-titulo": "on", "perguntas-0-ordem": 0,
            "perguntas-1-rotulo": "Turma", "perguntas-1-tipo": "lista", "perguntas-1-opcoes": "", "perguntas-1-ordem": 1,
        }
        self.assertContains(self.client.post(novo, dados), "Escreva as opções da lista")
        self.assertContains(self.client.post(novo, {**dados, "perguntas-1-opcoes": "Manhã", "perguntas-1-titulo": "on"}), "Só uma pergunta pode dar o título")
        sem_perguntas = {**dados, "perguntas-TOTAL_FORMS": 0}
        self.assertContains(self.client.post(novo, sem_perguntas), "pelo menos uma pergunta")
        resposta = self.client.post(novo, {**dados, "perguntas-1-opcoes": "Manhã\nTarde"})
        inscricao = Formulario.objects.get(nome="Inscrição")
        self.assertRedirects(resposta, reverse("formularios:formulario", args=[self.slug, inscricao.pk]))
        self.assertEqual(inscricao.perguntas.get(rotulo="Turma").lista_de_opcoes(), ["Manhã", "Tarde"])
        pagina = self.client.get(reverse("formularios:formulario", args=[self.slug, inscricao.pk]))
        self.assertContains(pagina, inscricao.chave)
        self.assertContains(self.client.get(reverse("trabalho:configurar_fluxo", args=[self.slug, self.comercial.pk])), "Inscrição")

        self.client.post(self.url, self.dados())
        resposta_guardada = Resposta.objects.get()
        apagar = reverse("formularios:apagar_resposta", args=[self.slug, resposta_guardada.pk])
        self.assertContains(self.client.post(apagar, {"formulario": self.formulario.pk}, follow=True), "Resposta apagada.")
        self.assertTrue(Card.objects.exists())
        url = reverse("formularios:formulario", args=[self.slug, self.formulario.pk])
        self.assertContains(self.client.post(url, {"acao": "apagar"}, follow=True), "Formulário Orçamento apagado.")
        acoes = [registro.acao for registro in self.organizacao.auditoria.all()]
        self.assertIn("formulario_criado", acoes)
        self.assertIn("formulario_apagado", acoes)
        self.assertEqual(str(inscricao), "Inscrição")
        self.assertEqual(str(inscricao.perguntas.first()), "Nome")

    def test_quem_pode(self):
        secreto = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        escondido = Formulario.objects.create(organizacao=self.organizacao, nome="Interno", coluna=secreto.colunas.first())
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(reverse("formularios:lista", args=[self.slug])), "Interno")
        self.assertEqual(self.client.get(reverse("formularios:formulario", args=[self.slug, escondido.pk])).status_code, 404)
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertEqual(self.client.get(reverse("formularios:lista", args=[self.slug])).status_code, 403)


class ModelosTestes(Base):
    def test_exportar_e_importar(self):
        dados = servicos.exportar_fluxo(self.comercial)
        self.assertEqual(dados["formularios"][0]["coluna"], 0)
        dados["formularios"].append({"nome": "Sem coluna", "coluna": 9})
        perguntas = dados["formularios"][0]["perguntas"]
        perguntas += [{"rotulo": "Estranha", "tipo": "nada"}, {"rotulo": "Outro título", "tipo": "texto", "titulo": True}]
        copia_do_fluxo = fluxo(self.organizacao, self.ana, nome="Cópia")
        servicos.importar_fluxo(copia_do_fluxo, dados, self.ana)
        copia = Formulario.objects.get(coluna__fluxo=copia_do_fluxo)
        self.assertNotEqual(copia.chave, self.formulario.chave)
        self.assertEqual(
            list(copia.perguntas.values_list("rotulo", "titulo")),
            [("Seu nome", True), ("Email", False), ("Serviço", False), ("Outro título", False)],
        )
        self.assertEqual(copia.perguntas.get(rotulo="Serviço").lista_de_opcoes(), ["Site", "Campanha"])
        self.assertIsNone(servicos.exportar_fluxo(fluxo(self.organizacao, self.ana, nome="Vazio")))

    @unittest.skipUnless(apps.is_installed("modelos"), "needs the flow templates")
    def test_kit_traz_o_formulario(self):
        from modelos.kits import POR_CHAVE
        from modelos.servicos import aplicar_kit

        aplicar_kit(self.organizacao, POR_CHAVE["atendimento"], por=self.ana)
        chamado = Formulario.objects.get(nome="Abrir um chamado")
        self.assertEqual((chamado.coluna.nome, chamado.perguntas.get(titulo=True).rotulo), ("Novos pedidos", "Assunto"))

