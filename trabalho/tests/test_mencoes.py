"""Naming people in comments with an @."""

from django.test import TestCase
from django.urls import reverse

from trabalho import mencoes, servicos

from .fabrica import fluxo, membro, organizacao_com_admin


class MencoesTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.jose = membro(self.organizacao, "jose@example.com", nome="José")
        self.ze = membro(self.organizacao, "ze@example.com", nome="José Luz")
        self.card = servicos.criar_card(
            self.organizacao, "Site", self.ana, coluna=fluxo(self.organizacao, self.ana).colunas.first()
        )
        self.url = reverse("trabalho:card", args=[self.organizacao.slug, self.card.numero])
        self.comentar = reverse("trabalho:comentar", args=[self.organizacao.slug, self.card.numero])

    def test_achar(self):
        casos = {
            "@Bia, veja": {"@Bia": [self.bia]},
            "(@bia lima)": {"@bia lima": [self.bia]},
            # the whole name wins over the first one, and two people have this first name
            "@José Luz e @Jose": {"@José Luz": [self.ze], "@Jose": [self.jose]},
            "@Biazinha, bia@example.com, a@Bia, @Bia_2 e @": {},
            "Bia": {},
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(mencoes.achar(self.organizacao, texto), esperado)

    def test_quem_saiu_nao_e_mencionado(self):
        self.organizacao.membros.get(usuario=self.bia).delete()
        self.assertEqual(mencoes.achar(self.organizacao, "@Bia"), {})

    def test_no_comentario(self):
        self.client.force_login(self.ana)
        pagina = self.client.get(self.url)
        self.assertEqual(pagina.context["nomes_para_mencionar"], ["Bia Lima", "José", "José Luz"])
        self.assertContains(pagina, 'id="nomes-para-mencionar"')
        resposta = self.client.post(self.comentar, {"texto": "@Bia, *veja* https://a.example"}, headers={"hx-request": "true"})
        self.assertContains(resposta, '<strong class="mencao">@Bia</strong>, <strong>veja</strong> <a href="https://a.example"')
        self.assertNotContains(resposta, "não vê este card")
        self.assertEqual(self.card.eventos.first().ids_mencionados, [self.bia.pk])

    def test_avisa_quando_a_pessoa_nao_ve_o_card(self):
        servicos.editar_card(self.card, self.ana, secreto=True)
        self.client.force_login(self.ana)
        frase = "Bia Lima não vê este card e não fica sabendo da menção."
        resposta = self.client.post(self.comentar, {"texto": "@Bia, veja"}, headers={"hx-request": "true"})
        self.assertContains(resposta, frase)
        self.assertContains(self.client.post(self.comentar, {"texto": "@Bia, veja"}, follow=True), frase)
        comentario = self.card.eventos.first()
        editar = reverse("trabalho:comentario", args=[self.organizacao.slug, comentario.pk])
        self.assertContains(self.client.post(editar, {"texto": "Veja, @José"}, follow=True), "José não vê este card")
