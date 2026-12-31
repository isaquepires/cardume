"""Contacts: their pages, groups, links to cards and personal data."""

import json

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from contatos import servicos
from contatos.models import Contato, GrupoDeContatos
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho.models import Card, Evento
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

Tipo = Contato.Tipo


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana)
        self.card = trabalho.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.quadro.colunas.first())
        self.padaria = servicos.criar_contato(self.organizacao, {"tipo": Tipo.EMPRESA, "nome": "Padaria Pão Quente"})
        self.marta = servicos.criar_contato(
            self.organizacao, {"nome": "Marta Lopes", "empresa": self.padaria, "cargo": "Dona", "email": "marta@padaria.example"}
        )
        self.lista = reverse("contatos:lista", args=[self.slug])

    def url(self, contato):
        return reverse("contatos:contato", args=[self.slug, contato.pk])


class ServicosTestes(Base):
    def test_copia_do_card_leva_os_contatos(self):
        servicos.vincular(self.card, self.marta, self.ana)
        copia = trabalho.duplicar_card(self.card, membro_de(self.organizacao, self.ana), "Outro site")
        self.assertEqual(list(copia.contatos.all()), [self.marta])
        perfil = organizacoes.criar_perfil(self.organizacao, "Produção", ["fluxos.ver_publicos", "cards.criar", "cards.editar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        copia = trabalho.duplicar_card(self.card, membro_de(self.organizacao, self.bia), "Outro site")
        self.assertFalse(copia.contatos.exists(), "who does not see the contacts does not copy them")

    def test_nomes_na_capa_do_card_para_quem_ve_os_contatos(self):
        servicos.vincular(self.card, self.padaria, self.ana)
        servicos.vincular(self.card, self.marta, self.ana)
        quadro = reverse("trabalho:quadro", args=[self.slug, self.quadro.pk])
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(quadro), "Marta Lopes, Padaria Pão Quente")
        self.assertContains(self.client.get(reverse("trabalho:lista", args=[self.slug, self.quadro.pk])), "Marta Lopes, Padaria")
        perfil = organizacoes.criar_perfil(self.organizacao, "Produção", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.client.force_login(self.bia)
        resposta = self.client.get(quadro)
        self.assertContains(resposta, "Site da padaria")
        self.assertNotContains(resposta, "Marta")

    def test_validacao(self):
        outra, _admin = organizacao_com_admin("Outra", "zeca@example.com")
        alheia = servicos.criar_contato(outra, {"tipo": Tipo.EMPRESA, "nome": "Alheia"})
        with self.assertRaisesMessage(ValidationError, "A empresa precisa ser um contato do tipo empresa"):
            servicos.criar_contato(self.organizacao, {"nome": "X", "empresa": alheia})
        with self.assertRaisesMessage(ValidationError, "A empresa precisa ser um contato do tipo empresa"):
            servicos.criar_contato(self.organizacao, {"nome": "X", "empresa": self.marta})
        with self.assertRaisesMessage(ValidationError, "Grupo de outra organização."):
            servicos.criar_contato(self.organizacao, {"nome": "X"}, [servicos.criar_grupo(outra, "Clientes")])
        with self.assertRaisesMessage(ValidationError, "O contato é de outra organização."):
            servicos.vincular(self.card, alheia, self.ana)
        with self.assertRaisesMessage(ValidationError, "O grupo precisa de um nome."):
            servicos.criar_grupo(self.organizacao, " ")
        servicos.criar_grupo(self.organizacao, "Clientes")
        with self.assertRaisesMessage(ValidationError, "Já existe um grupo com esse nome."):
            servicos.criar_grupo(self.organizacao, "clientes")
        outra_empresa = servicos.criar_contato(self.organizacao, {"tipo": Tipo.EMPRESA, "nome": "Matriz"})
        with self.assertRaisesMessage(ValidationError, "Um contato não pode ser a própria empresa."):
            servicos.alterar_contato(outra_empresa, {"empresa": outra_empresa})
        # a company has no company or job title
        servicos.alterar_contato(self.marta, {"tipo": Tipo.EMPRESA, "cargo": "Dona"})
        self.marta.refresh_from_db()
        self.assertEqual((self.marta.empresa, self.marta.cargo, str(self.marta)), (None, "", "Marta Lopes"))

    def test_vincular_e_linha_do_tempo(self):
        servicos.vincular(self.card, self.marta, self.ana)
        servicos.vincular(self.card, self.marta, self.ana)
        self.assertEqual(list(self.card.contatos.all()), [self.marta])
        self.assertEqual(self.card.eventos.filter(tipo=Evento.Tipo.EDITADO).get().campos_editados, ["Contatos"])
        with translation.override("en"):
            self.assertEqual(self.card.eventos.filter(tipo=Evento.Tipo.EDITADO).get().campos_editados, ["Contacts"])
        servicos.desvincular(self.card, self.marta, self.ana)
        servicos.desvincular(self.card, self.marta, self.ana)
        self.assertFalse(self.card.contatos.exists())
        self.assertEqual(self.card.eventos.filter(tipo=Evento.Tipo.EDITADO).count(), 2)


class PaginasTestes(Base):
    def test_lista_busca_e_filtros(self):
        self.client.force_login(self.bia)
        clientes = servicos.criar_grupo(self.organizacao, "Clientes")
        servicos.alterar_contato(self.padaria, {}, [clientes])
        servicos.criar_contato(self.organizacao, {"nome": "ana beatriz"})
        pagina = self.client.get(self.lista)
        self.assertEqual([contato.nome for contato in pagina.context["pagina"].object_list], ["ana beatriz", "Marta Lopes", "Padaria Pão Quente"])
        self.assertEqual([c.nome for c in self.client.get(self.lista, {"q": "padaria"}).context["pagina"].object_list], ["Marta Lopes", "Padaria Pão Quente"])
        self.assertEqual([c.nome for c in self.client.get(self.lista, {"grupo": clientes.pk}).context["pagina"].object_list], ["Padaria Pão Quente"])
        self.assertEqual([c.nome for c in self.client.get(self.lista, {"tipo": "empresa"}).context["pagina"].object_list], ["Padaria Pão Quente"])
        self.assertContains(self.client.get(self.lista, {"q": "nada"}), "Nenhum contato com esses filtros.")
        Contato.objects.all().delete()
        self.assertContains(self.client.get(self.lista), "Nenhum contato ainda.")

    def test_criar_alterar_exportar_e_apagar(self):
        self.client.force_login(self.bia)
        novo = reverse("contatos:novo", args=[self.slug])
        self.assertContains(self.client.get(novo), "Novo contato")
        resposta = self.client.post(novo, {"tipo": "pessoa", "nome": "Davi Rocha", "empresa": self.padaria.pk, "email": "davi@example.com"})
        davi = Contato.objects.get(nome="Davi Rocha")
        self.assertRedirects(resposta, self.url(davi))
        self.assertContains(self.client.post(novo, {"tipo": "pessoa", "nome": "", "email": "errado"}), "Informe um endereço")
        self.client.post(self.url(davi), {"tipo": "pessoa", "nome": "Davi Rocha", "cargo": "Sócio", "telefone": "11 99999-0000"})
        davi.refresh_from_db()
        self.assertEqual((davi.cargo, davi.empresa), ("Sócio", None))
        resposta = self.client.post(self.url(davi), {"tipo": "pessoa", "nome": "Davi Rocha", "empresa": davi.pk})
        self.assertEqual(resposta.status_code, 200, "a contact is not offered as its own company")

        servicos.vincular(self.card, davi, self.ana)
        exportado = self.client.post(reverse("contatos:exportar", args=[self.slug, davi.pk]))
        self.assertEqual(exportado["Content-Disposition"], f'attachment; filename="contato-{davi.pk}-davi-rocha.json"')
        dados = json.loads(exportado.content)
        self.assertEqual((dados["nome"], dados["telefone"], dados["cards"]), ("Davi Rocha", "11 99999-0000", [{"numero": self.card.numero, "titulo": "Site da padaria"}]))

        resposta = self.client.post(reverse("contatos:apagar", args=[self.slug, davi.pk]), follow=True)
        self.assertContains(resposta, "Contato apagado. Os cards dele continuam.")
        self.assertTrue(Card.objects.filter(pk=self.card.pk).exists())
        acoes = [registro.acao for registro in self.organizacao.auditoria.all()[:2]]
        self.assertEqual(acoes, ["contato_apagado", "contato_exportado"])
        self.client.force_login(self.ana)
        auditoria = self.client.get(reverse("auditoria", args=[self.slug]))
        self.assertContains(auditoria, f"apagou o contato número {davi.pk}")
        self.assertNotContains(auditoria, "Davi Rocha", msg_prefix="the log keeps no copy of the person")

    def test_pagina_da_empresa_junta_os_cards_das_pessoas(self):
        servicos.vincular(self.card, self.marta, self.ana)
        trabalho.comentar(self.card, self.ana, "Marta pediu o orçamento.")
        secreto = trabalho.criar_card(self.organizacao, "Demissão", self.ana)
        trabalho.editar_card(secreto, self.ana, secreto=True)
        servicos.vincular(secreto, self.padaria, self.ana)
        self.client.force_login(self.bia)
        pagina = self.client.get(self.url(self.padaria))
        self.assertEqual(list(pagina.context["cards"]), [self.card])
        self.assertContains(pagina, "Marta pediu o orçamento.")
        self.assertContains(pagina, "Marta Lopes")
        self.assertContains(self.client.get(self.url(self.marta)), "Padaria Pão Quente")

    def test_grupos(self):
        self.client.force_login(self.bia)
        grupos = reverse("contatos:grupos", args=[self.slug])
        self.assertContains(self.client.post(grupos, {"nome": "Clientes"}, follow=True), "Grupo Clientes criado.")
        self.assertContains(self.client.post(grupos, {"nome": "clientes"}, follow=True), "Já existe um grupo com esse nome.")
        grupo = GrupoDeContatos.objects.get()
        self.assertEqual(str(grupo), "Clientes")
        self.assertContains(self.client.post(grupos, {"acao": "apagar", "grupo": grupo.pk}, follow=True), "Grupo Clientes apagado.")

    def test_quem_pode(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Só ver", ["fluxos.ver_publicos", "contatos.ver"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.lista), "Novo contato")
        self.assertNotContains(self.client.get(self.url(self.marta)), "Editar o contato")
        self.assertEqual(self.client.get(reverse("contatos:novo", args=[self.slug])).status_code, 403)
        self.assertEqual(self.client.post(self.url(self.marta), {"nome": "Outra"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("contatos:apagar", args=[self.slug, self.marta.pk])).status_code, 403)
        sem_contatos = organizacoes.criar_perfil(self.organizacao, "Sem contatos", ["fluxos.ver_publicos", "cards.editar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{sem_contatos.pk}")
        self.assertEqual(self.client.get(self.lista).status_code, 403)
        self.assertNotContains(self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero])), "Ligar um contato")
        self.assertEqual(self.client.post(reverse("contatos:do_card", args=[self.slug, self.card.numero])).status_code, 403)
        self.client.force_login(self.ana)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.lista).status_code, 404)


class CardTestes(Base):
    def test_ligar_criar_e_tirar_pelo_card(self):
        self.client.force_login(self.bia)
        pagina = reverse("trabalho:card", args=[self.slug, self.card.numero])
        do_card = reverse("contatos:do_card", args=[self.slug, self.card.numero])
        self.assertContains(self.client.get(pagina), "Nenhum contato ligado.")
        resposta = self.client.post(do_card, {"contato": self.marta.pk}, follow=True)
        self.assertContains(resposta, "Marta Lopes está ligado ao card.")
        self.assertContains(resposta, "marta@padaria.example")
        resposta = self.client.post(do_card, {"acao": "novo", "nome": "Renato", "email": "renato@example.com"}, follow=True)
        self.assertEqual(sorted(contato.nome for contato in self.card.contatos.all()), ["Marta Lopes", "Renato"])
        self.assertContains(self.client.post(do_card, {"acao": "novo", "nome": ""}, follow=True), "Escreva o nome do contato")
        self.client.post(do_card, {"acao": "tirar", "contato": self.marta.pk})
        self.assertEqual([contato.nome for contato in self.card.contatos.all()], ["Renato"])
        self.assertEqual(self.client.post(do_card, {"contato": 999999}).status_code, 404)

        perfil = organizacoes.criar_perfil(self.organizacao, "Liga", ["fluxos.ver_publicos", "cards.editar", "contatos.ver"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertNotContains(self.client.get(pagina), "Criar e ligar")
        self.assertEqual(self.client.post(do_card, {"acao": "novo", "nome": "X"}).status_code, 403)


class MuitosContatosTestes(TestCase):
    """With hundreds of contacts, the card's page looks one up instead of listing them all."""

    @classmethod
    def setUpTestData(cls):
        cls.org, cls.ana = organizacao_com_admin()
        cls.card = trabalho.criar_card(cls.org, "Site", cls.ana)
        Contato.objects.bulk_create(Contato(organizacao=cls.org, nome=f"Pessoa {n}") for n in range(100))
        cls.marta = servicos.criar_contato(cls.org, {"nome": "Marta Lópes", "telefone": "(11) 98888-0001"})
        cls.pagina = reverse("trabalho:card", args=[cls.org.slug, cls.card.numero])
        cls.procurar = reverse("contatos:procurar", args=[cls.org.slug, cls.card.numero])

    def setUp(self):
        self.client.force_login(self.ana)

    def test_procura_em_vez_de_listar(self):
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, self.procurar)
        self.assertNotContains(pagina, "Pessoa 7")
        achados = self.client.get(self.procurar, {"q": "lopes"}, headers={"HX-Request": "true"})
        self.assertContains(achados, "Marta Lópes")
        self.assertNotContains(achados, "<html")
        self.assertContains(self.client.get(self.procurar, {"q": "pessoa"}), "Há mais contatos assim")
        self.assertContains(self.client.get(self.procurar, {"q": "ninguém"}), "Nenhum contato encontrado.")
        # one the card has is not offered again, and with 100 left they fit in the list
        servicos.vincular(self.card, self.marta, self.ana)
        self.assertNotContains(self.client.get(self.procurar, {"q": "lopes"}), "Marta Lópes")
        self.assertContains(self.client.get(self.pagina), "Pessoa 7")

    def test_so_para_quem_edita_cards_e_ve_contatos(self):
        convidado = membro(self.org, "zeca@example.com", papel=Membro.Papel.CONVIDADO)
        self.client.force_login(convidado)
        self.assertEqual(self.client.get(self.procurar, {"q": "lopes"}).status_code, 403)
