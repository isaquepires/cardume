"""Files: sending them to a card or to the organization, the size limit and the quota, who may open and delete them."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from arquivos import servicos
from arquivos.models import Arquivo
from contas import servicos as contas
from organizacoes import servicos as organizacoes
from organizacoes.models import Plano
from trabalho import servicos as trabalho
from trabalho.models import Evento
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin


def envio(nome="briefing.txt", conteudo=b"ola"):
    return SimpleUploadedFile(nome, conteudo, content_type="text/plain")


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        comercial = fluxo(self.organizacao, self.ana)
        self.card = trabalho.criar_card(self.organizacao, "Padaria", self.ana, coluna=comercial.colunas.first())
        self.enviar_url = reverse("arquivos:enviar", args=[self.slug])


class ServicosTestes(Base):
    def test_apagar_o_card_leva_os_arquivos(self):
        servicos.enviar(self.organizacao, envio(), self.ana, card=self.card)
        self.client.force_login(self.ana)
        url = reverse("trabalho:apagar_card", args=[self.slug, self.card.numero])
        self.assertContains(self.client.get(url), "1 arquivo")
        self.client.post(url)
        self.assertFalse(Arquivo.objects.filter(organizacao=self.organizacao).exists())

    def test_cota_e_tamanho(self):
        self.assertEqual(servicos.cota(self.organizacao), 1024 * servicos.MB)
        plano = Plano.objects.create(nome="Pequeno", modulos=["arquivos"], cota_de_arquivos_mb=1)
        self.organizacao.plano = plano
        self.organizacao.save()
        self.assertEqual(servicos.cota(self.organizacao), servicos.MB)
        servicos.enviar(self.organizacao, envio(conteudo=b"x" * (servicos.MB - 10)), self.ana)
        with self.assertRaisesMessage(Exception, "Não há espaço para grande.txt"):
            servicos.enviar(self.organizacao, envio("grande.txt", b"x" * 20), self.ana)
        with override_settings(ARQUIVOS_TAMANHO_MAXIMO_MB=0):
            with self.assertRaisesMessage(Exception, "passa do tamanho máximo"):
                servicos.enviar(self.organizacao, envio(), self.ana)
        outra, zeca = organizacao_com_admin("Outra", "zeca@example.com")
        with self.assertRaisesMessage(Exception, "outra organização"):
            servicos.enviar(outra, envio(), zeca, card=self.card)
        self.assertEqual(servicos.usado(self.organizacao), servicos.MB - 10)

    def test_linha_do_tempo_e_dados_pessoais(self):
        arquivo = servicos.enviar(self.organizacao, envio(), self.bia, card=self.card)
        self.assertEqual(str(arquivo), "briefing.txt")
        self.assertEqual(self.card.eventos.filter(tipo=Evento.Tipo.EDITADO).count(), 1)
        exportados = contas.exportar_dados(self.bia)["modulos"]["arquivos"]
        self.assertEqual([(item["card"], item["nome"], item["tamanho"]) for item in exportados], [(self.card.numero, "briefing.txt", 3)])
        servicos.apagar(arquivo, self.bia)
        self.assertEqual(self.card.eventos.filter(tipo=Evento.Tipo.EDITADO).count(), 2)
        self.assertFalse(Arquivo.objects.exists())


class PaginasTestes(Base):
    def test_diz_quem_enviou(self):
        servicos.enviar(self.organizacao, envio(), self.bia, card=self.card)
        self.client.force_login(self.ana)
        url = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.assertContains(self.client.get(url), "enviado por Bia Lima em")
        # what a visitor, an email or WhatsApp brings has no sender
        Arquivo.objects.update(enviado_por=None)
        resposta = self.client.get(url)
        self.assertContains(resposta, "bytes, recebido em")
        self.assertNotContains(resposta, "alguém que saiu")

    def test_enviar_baixar_e_apagar(self):
        self.client.force_login(self.bia)
        card_url = reverse("trabalho:card", args=[self.slug, self.card.numero])
        resposta = self.client.post(
            self.enviar_url, {"card": self.card.numero, "voltar": card_url, "arquivos": [envio(), envio("<i>foto.svg", b"<svg/>")]}
        )
        self.assertRedirects(resposta, card_url, fetch_redirect_response=False)
        pagina = self.client.get(card_url)
        self.assertContains(pagina, "briefing.txt")
        self.assertContains(pagina, "&lt;i&gt;foto.svg")
        svg = Arquivo.objects.get(nome="<i>foto.svg")
        baixado = self.client.get(reverse("arquivos:baixar", args=[self.slug, svg.pk]))
        self.assertEqual(baixado.content, b"<svg/>")
        self.assertEqual(baixado["Content-Type"], "application/octet-stream")
        self.assertTrue(baixado["Content-Disposition"].startswith("attachment;"))
        self.assertIn("sandbox", baixado["Content-Security-Policy"])

        self.assertContains(self.client.post(self.enviar_url, {"voltar": "https://fora.example/"}, follow=True), "Escolha um arquivo")
        self.client.post(self.enviar_url, {"arquivos": [envio("guia.txt")]})
        lista = self.client.get(reverse("arquivos:lista", args=[self.slug]))
        self.assertContains(lista, "guia.txt")
        self.assertNotContains(lista, "briefing.txt", msg_prefix="card files stay on their card")
        self.assertContains(self.client.get(reverse("arquivos:lista", args=[self.slug]), {"q": "nada"}), "Nenhum arquivo com esse nome")

        do_admin = servicos.enviar(self.organizacao, envio("contrato.txt"), self.ana)
        apagar = reverse("arquivos:apagar", args=[self.slug, do_admin.pk])
        self.assertEqual(self.client.post(apagar).status_code, 403, "a member deletes only what they sent")
        self.assertContains(self.client.post(reverse("arquivos:apagar", args=[self.slug, svg.pk]), follow=True), "apagado")
        self.client.force_login(self.ana)
        self.client.post(apagar)
        self.assertEqual(sorted(Arquivo.objects.values_list("nome", flat=True)), ["briefing.txt", "guia.txt"])

    def test_quem_ve(self):
        secreto = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        card_secreto = trabalho.criar_card(self.organizacao, "Salários", self.ana, coluna=secreto.colunas.first())
        arquivo = servicos.enviar(self.organizacao, envio("folha.txt"), self.ana, card=card_secreto)
        self.client.force_login(self.bia)
        baixar = reverse("arquivos:baixar", args=[self.slug, arquivo.pk])
        self.assertEqual(self.client.get(baixar).status_code, 403)
        self.assertEqual(self.client.post(self.enviar_url, {"card": card_secreto.numero, "arquivos": [envio()]}).status_code, 404)
        self.assertEqual(self.client.post(reverse("arquivos:apagar", args=[self.slug, arquivo.pk])).status_code, 403)
        estranho = organizacao_com_admin("Outra", "zeca@example.com")[1]
        self.client.force_login(estranho)
        self.assertEqual(self.client.get(baixar).status_code, 404)

        da_organizacao = servicos.enviar(self.organizacao, envio("guia.txt"), self.ana)
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(reverse("arquivos:lista", args=[self.slug])).status_code, 403)
        self.assertEqual(self.client.get(reverse("arquivos:baixar", args=[self.slug, da_organizacao.pk])).status_code, 403)
        self.assertEqual(self.client.post(self.enviar_url, {"arquivos": [envio()]}).status_code, 403)
        perfil = organizacoes.criar_perfil(self.organizacao, "Envia", ["fluxos.ver_publicos", "arquivos.enviar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertEqual(self.client.post(self.enviar_url, {"card": self.card.numero, "arquivos": [envio()]}).status_code, 403)

    def test_erro_mostrado_e_modulo_desligado(self):
        self.client.force_login(self.ana)
        with override_settings(ARQUIVOS_TAMANHO_MAXIMO_MB=0):
            self.assertContains(self.client.post(self.enviar_url, {"arquivos": [envio()]}, follow=True), "passa do tamanho máximo")
        arquivo = servicos.enviar(self.organizacao, envio(), self.ana, card=self.card)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(reverse("arquivos:baixar", args=[self.slug, arquivo.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero])), "Enviar arquivos")
