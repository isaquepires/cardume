"""Changing and deleting comments: who may, and what the timeline keeps."""

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from organizacoes import servicos as organizacoes
from trabalho import servicos
from trabalho.models import Evento

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin


class EditarComentariosTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.caio = membro(self.organizacao, "caio@example.com", nome="Caio")
        coluna = fluxo(self.organizacao, self.ana).colunas.first()
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=coluna)
        self.comentario = servicos.comentar(self.card, self.bia, "Fica pronto na quinta.")
        self.url = reverse("trabalho:comentario", args=[self.slug, self.comentario.pk])
        self.url_do_card = reverse("trabalho:card", args=[self.slug, self.card.numero])

    def test_quem_escreveu_edita(self):
        self.client.force_login(self.bia)
        self.assertContains(self.client.get(self.url_do_card), "Salvar o comentário")
        resposta = self.client.post(self.url, {"texto": "Fica pronto na sexta."}, headers={"HX-Request": "true"})
        self.assertContains(resposta, "Fica pronto na sexta.")
        self.assertContains(resposta, "(editado)")
        self.comentario.refresh_from_db()
        self.assertEqual((self.comentario.texto, self.comentario.autor), ("Fica pronto na sexta.", self.bia))
        self.assertRedirects(self.client.post(self.url, {"texto": "Sexta."}), self.url_do_card)

    def test_texto_vazio_ou_igual(self):
        self.client.force_login(self.bia)
        self.assertEqual(self.client.post(self.url, {"texto": " "}, headers={"HX-Request": "true"}).status_code, 422)
        self.assertContains(self.client.post(self.url, {"texto": " "}, follow=True), "O comentário está vazio.")
        with self.assertRaises(ValidationError):
            servicos.editar_comentario(self.comentario, "")
        self.client.post(self.url, {"texto": "Fica pronto na quinta."})
        self.comentario.refresh_from_db()
        self.assertIsNone(self.comentario.editado_em)

    def test_apagar_deixa_so_uma_linha_sem_o_texto(self):
        self.client.force_login(self.bia)
        resposta = self.client.post(self.url, {"acao": "apagar"}, headers={"HX-Request": "true"})
        self.assertContains(resposta, "apagou um comentário.")
        self.assertFalse(Evento.objects.filter(tipo=Evento.Tipo.COMENTARIO).exists())
        linha = Evento.objects.get(tipo=Evento.Tipo.COMENTARIO_APAGADO)
        self.assertEqual((linha.autor, linha.texto, linha.dados), (self.bia, "", {}))
        self.assertNotContains(self.client.get(self.url_do_card), "quinta")

    def test_quem_pode(self):
        # another member can do neither, and an admin can only delete
        self.client.force_login(self.caio)
        self.assertNotContains(self.client.get(self.url_do_card), self.url)
        for dados in ({"texto": "Outra coisa"}, {"acao": "apagar"}):
            self.assertEqual(self.client.post(self.url, dados).status_code, 403)
        self.client.force_login(self.ana)
        pagina = self.client.get(self.url_do_card)
        self.assertContains(pagina, self.url)
        self.assertNotContains(pagina, "Salvar o comentário")
        self.assertEqual(self.client.post(self.url, {"texto": "Outra coisa"}).status_code, 403)
        self.assertRedirects(self.client.post(self.url, {"acao": "apagar"}), self.url_do_card)
        self.assertEqual(Evento.objects.get(tipo=Evento.Tipo.COMENTARIO_APAGADO).autor, self.ana)

    def test_quem_nao_comenta_mais_tambem_nao_edita(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.url_do_card), self.url)
        self.assertEqual(self.client.post(self.url, {"texto": "Outra coisa"}).status_code, 403)

    def test_so_comentarios_e_so_dos_cards_visiveis(self):
        self.client.force_login(self.ana)
        criado = Evento.objects.get(tipo=Evento.Tipo.CRIADO)
        url = reverse("trabalho:comentario", args=[self.slug, criado.pk])
        self.assertEqual(self.client.post(url, {"acao": "apagar"}).status_code, 404)
        servicos.editar_card(self.card, self.ana, secreto=True)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.post(self.url, {"texto": "Outra coisa"}).status_code, 404)
