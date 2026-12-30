"""The picture on a card's face: which files can be it, who chooses it, who sees it."""

import io
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from arquivos import imagens, servicos
from arquivos.models import Capa
from organizacoes import servicos as organizacoes
from trabalho import servicos as trabalho
from trabalho.tests.fabrica import fluxo, membro_de

from .test_arquivos import Base, envio


def figura(formato="PNG", tamanho=(1200, 900), cor="#0a6aa6", modo="RGB"):
    saida = io.BytesIO()
    Image.new(modo, tamanho, cor).save(saida, formato)
    return saida.getvalue()


def foto(nome="vitrine.png", tipo="image/png", **outros):
    return SimpleUploadedFile(nome, figura(**outros), content_type=tipo)


class ReduzirTestes(Base):
    def test_formatos_e_tamanho(self):
        for formato in imagens.FORMATOS:
            with self.subTest(formato=formato):
                menor = Image.open(io.BytesIO(imagens.reduzir(figura(formato))))
                self.assertEqual((menor.format, menor.size), ("WEBP", imagens.TAMANHO))

    def test_o_que_e_transparente_fica_branco(self):
        menor = Image.open(io.BytesIO(imagens.reduzir(figura(modo="RGBA", cor=(200, 0, 0, 0)))))
        self.assertGreater(min(menor.convert("RGB").getpixel((280, 140))), 250)

    def test_o_que_nao_e_imagem_ou_e_grande_demais(self):
        self.assertIsNone(imagens.reduzir(b"<svg/>"))
        self.assertIsNone(imagens.reduzir(figura()[:200]), "cut in the middle")
        self.assertIsNone(imagens.reduzir(figura("GIF")), "a format it does not try")
        with mock.patch.object(imagens, "PIXELS_MAXIMOS", 1000 * 1000):
            self.assertIsNone(imagens.reduzir(figura()))
            self.assertIsNotNone(imagens.reduzir(figura("JPEG", (2400, 1800))), "read already reduced")


class ServicosTestes(Base):
    def test_trocar_tirar_e_apagar(self):
        primeira = servicos.enviar(self.organizacao, foto(), self.bia, card=self.card)
        segunda = servicos.enviar(self.organizacao, foto("fachada.png"), self.bia, card=self.card)
        servicos.usar_na_capa(primeira, self.bia)
        servicos.usar_na_capa(segunda, self.bia)
        self.assertEqual(Capa.objects.get().arquivo, segunda)
        self.assertEqual(self.card.eventos.order_by("-pk").first().dados["campos"], [servicos.IMAGEM_DE_CAPA])
        eventos = self.card.eventos.count()
        servicos.tirar_da_capa(primeira, self.bia)
        self.assertTrue(Capa.objects.exists(), "it was not the one there")
        self.assertEqual(self.card.eventos.count(), eventos)
        servicos.tirar_da_capa(segunda, self.bia)
        self.assertFalse(Capa.objects.exists())
        servicos.usar_na_capa(segunda, self.bia)
        servicos.apagar(segunda, self.bia)
        self.assertFalse(Capa.objects.exists())

    def test_so_imagens_de_um_card(self):
        with self.assertRaisesMessage(ValidationError, "briefing.txt não pode ir na capa"):
            servicos.usar_na_capa(servicos.enviar(self.organizacao, envio(), self.bia, card=self.card), self.bia)
        with self.assertRaisesMessage(ValidationError, "Só uma imagem de um card"):
            servicos.usar_na_capa(servicos.enviar(self.organizacao, foto(), self.bia), self.bia)


class PaginasTestes(Base):
    def setUp(self):
        super().setUp()
        self.card_url = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.quadro_url = reverse("trabalho:quadro", args=[self.slug, self.card.vinculos.get().fluxo_id])
        self.client.force_login(self.bia)

    def url(self, nome, arquivo):
        return reverse(f"arquivos:{nome}", args=[self.slug, arquivo.pk])

    def test_escolher_na_pagina_do_card_e_ver_no_quadro(self):
        servicos.enviar(self.organizacao, envio(), self.bia, card=self.card)
        arquivo = servicos.enviar(self.organizacao, foto(), self.bia, card=self.card)
        self.assertContains(self.client.get(self.card_url), "Usar na capa", count=1)
        self.assertNotContains(self.client.get(self.quadro_url), "capa-imagem")
        self.assertEqual(self.client.get(self.url("capa", arquivo)).status_code, 404)

        resposta = self.client.post(self.url("usar_na_capa", arquivo), {"voltar": self.card_url}, follow=True)
        self.assertContains(resposta, "vitrine.png está na capa do card.")
        self.assertContains(resposta, "Tirar da capa", count=1)
        self.assertContains(self.client.get(self.quadro_url), f'<img class="capa-imagem" src="{self.url("capa", arquivo)}" alt=""')
        imagem = self.client.get(self.url("capa", arquivo))
        self.assertEqual((imagem["Content-Type"], imagem["X-Content-Type-Options"]), ("image/webp", "nosniff"))
        self.assertIn("private", imagem["Cache-Control"])
        self.assertEqual(Image.open(io.BytesIO(imagem.content)).size, imagens.TAMANHO)

        resposta = self.client.post(self.url("usar_na_capa", arquivo), {"voltar": self.card_url, "tirar": "1"}, follow=True)
        self.assertContains(resposta, "O card ficou sem imagem de capa.")
        self.assertNotContains(self.client.get(self.quadro_url), "capa-imagem")

    def test_diz_que_e_imagem_mas_nao_e(self):
        falso = SimpleUploadedFile("falso.png", b"nada", content_type="image/png")
        arquivo = servicos.enviar(self.organizacao, falso, self.bia, card=self.card)
        resposta = self.client.post(self.url("usar_na_capa", arquivo), {"voltar": self.card_url}, follow=True)
        self.assertContains(resposta, "falso.png não pode ir na capa.")
        self.assertFalse(Capa.objects.exists())

    def test_quem_escolhe_e_quem_ve(self):
        privado = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        secreto = trabalho.criar_card(self.organizacao, "Prédio novo", self.ana, coluna=privado.colunas.first())
        planta = servicos.enviar(self.organizacao, foto("planta.png"), self.ana, card=secreto)
        servicos.usar_na_capa(planta, self.ana)
        self.assertEqual(self.client.get(self.url("capa", planta)).status_code, 403)
        self.assertEqual(self.client.post(self.url("usar_na_capa", planta), {"tirar": "1"}).status_code, 403)

        arquivo = servicos.enviar(self.organizacao, foto(), self.ana, card=self.card)
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertNotContains(self.client.get(self.card_url), "Usar na capa")
        self.assertEqual(self.client.post(self.url("usar_na_capa", arquivo)).status_code, 403)
        servicos.usar_na_capa(arquivo, self.ana)
        self.assertEqual(self.client.get(self.url("capa", arquivo)).status_code, 200)

    def test_com_o_modulo_desligado_a_capa_some(self):
        arquivo = servicos.enviar(self.organizacao, foto(), self.ana, card=self.card)
        servicos.usar_na_capa(arquivo, self.ana)
        self.organizacao.estado_dos_modulos["arquivos"] = False
        self.organizacao.save()
        self.assertNotContains(self.client.get(self.quadro_url), "capa-imagem")
        self.assertEqual(self.client.get(self.url("capa", arquivo)).status_code, 404)
