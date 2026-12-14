"""White-label: the installation's brand, each organization's name, color and logo, and the source code link."""

from django.core import mail
from django.core.checks import Error
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from organizacoes.checks import conferir_marca
from organizacoes.marca import contraste, validar_cor, validar_logo
from organizacoes.models import Logo, Membro
from trabalho.tests.fabrica import membro, organizacao_com_admin

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
SVG = b'<?xml version="1.0"?>\n<!-- logo -->\n<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>'


def arquivo(conteudo, nome="logo.png"):
    return SimpleUploadedFile(nome, conteudo)


class CorTestes(SimpleTestCase):
    def test_contraste(self):
        self.assertAlmostEqual(contraste("#000000", "#ffffff"), 21, places=1)
        self.assertAlmostEqual(contraste("#ffffff", "#ffffff"), 1)

    def test_aceita_cores_legiveis(self):
        self.assertEqual(validar_cor(" #0B6E4F "), "#0b6e4f")
        self.assertEqual(validar_cor("#1961da"), "#1961da")

    def test_recusa_cores_ilegiveis_ou_mal_escritas(self):
        for cor in ("azul", "#fff", "#1961dz", "#fabb05", "#777777"):
            with self.subTest(cor=cor), self.assertRaises(ValidationError):
                validar_cor(cor)


class LogoTestes(SimpleTestCase):
    def test_formatos_aceitos(self):
        casos = {
            PNG: "image/png",
            b"\xff\xd8\xff\xe0" + b"\x00" * 20: "image/jpeg",
            b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 20: "image/webp",
            SVG: "image/svg+xml",
            b"<svg viewBox='0 0 1 1'/>": "image/svg+xml",
        }
        for conteudo, tipo in casos.items():
            with self.subTest(tipo=tipo):
                self.assertEqual(validar_logo(arquivo(conteudo)), (conteudo, tipo))

    def test_recusa_outros_arquivos(self):
        for conteudo in (b"GIF89a" + b"\x00" * 20, b"<html><svg></svg></html>", b"%PDF-1.7"):
            with self.subTest(conteudo=conteudo[:6]), self.assertRaises(ValidationError):
                validar_logo(arquivo(conteudo))
        with self.assertRaises(ValidationError):
            validar_logo(arquivo(PNG + b"\x00" * 256 * 1024))


class ConferenciasTestes(SimpleTestCase):
    def test_configuracao_padrao_passa(self):
        self.assertEqual(conferir_marca(None), [])

    @override_settings(MARCA_COR="#fabb05", CODIGO_FONTE=" ")
    def test_cor_clara_e_codigo_fonte_vazio(self):
        erros = conferir_marca(None)
        self.assertEqual([erro.id for erro in erros], ["organizacoes.E001", "organizacoes.E002"])
        self.assertTrue(all(isinstance(erro, Error) for erro in erros))


class MarcaDaOrganizacaoTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.url = reverse("configuracoes", args=[self.slug])
        self.client.force_login(self.ana)

    def salvar(self, **dados):
        dados = {"secao": "marca", "nome": self.organizacao.nome, "cor": "#1961da", **dados}
        resposta = self.client.post(self.url, dados)
        self.organizacao.refresh_from_db()
        return resposta

    def test_nome_e_cor(self):
        self.assertRedirects(self.salvar(nome="Maré Comunicação", cor="#0B6E4F"), self.url)
        self.assertEqual((self.organizacao.nome, self.organizacao.cor), ("Maré Comunicação", "#0b6e4f"))
        resposta = self.client.get(reverse("trabalho:painel", args=[self.slug]))
        self.assertContains(resposta, "--agua: #0b6e4f;")
        self.assertContains(resposta, "Maré Comunicação")

    def test_cor_ilegivel_explica_o_que_mudar(self):
        resposta = self.salvar(cor="#fabb05")
        self.assertContains(resposta, "Escolha um tom mais escuro")
        self.assertEqual(self.organizacao.cor, "")

    def test_voltar_para_a_cor_padrao(self):
        self.salvar(cor="#0b6e4f")
        self.salvar(cor="#0b6e4f", cor_padrao="on")
        self.assertEqual(self.organizacao.cor, "")
        self.assertNotContains(self.client.get(reverse("trabalho:painel", args=[self.slug])), "--agua:")

    def test_logo_enviado_aparece_no_topo_e_e_servido_isolado(self):
        self.assertRedirects(self.salvar(logo=arquivo(PNG)), self.url)
        versao = self.organizacao.versao_do_logo
        self.assertGreater(versao, 0)
        url_do_logo = reverse("logo", args=[self.slug, versao])
        self.assertContains(
            self.client.get(reverse("trabalho:painel", args=[self.slug])),
            f'<img class="logo" src="{url_do_logo}" alt="{self.organizacao.nome}">',
        )
        resposta = self.client.get(url_do_logo)
        self.assertEqual(resposta.content, PNG)
        self.assertEqual(resposta["Content-Type"], "image/png")
        self.assertIn("sandbox", resposta["Content-Security-Policy"])
        self.assertIn("immutable", resposta["Cache-Control"])
        self.assertRedirects(
            self.client.get(reverse("logo", args=[self.slug, versao - 1])), url_do_logo, fetch_redirect_response=False
        )

    def test_logo_novo_tem_outro_endereco_e_pode_sair(self):
        self.salvar(logo=arquivo(PNG))
        primeira = self.organizacao.versao_do_logo
        self.salvar(logo=arquivo(SVG, "logo.svg"))
        self.assertGreater(self.organizacao.versao_do_logo, primeira)
        self.assertEqual(Logo.objects.get(organizacao=self.organizacao).tipo, "image/svg+xml")
        self.salvar(remover_logo="on")
        self.assertEqual(self.organizacao.versao_do_logo, 0)
        self.assertFalse(Logo.objects.filter(organizacao=self.organizacao).exists())
        self.assertEqual(self.client.get(reverse("logo", args=[self.slug, primeira])).status_code, 404)

    def test_arquivo_que_nao_e_imagem(self):
        resposta = self.salvar(logo=arquivo(b"GIF89a" + b"\x00" * 20, "logo.gif"))
        self.assertContains(resposta, "Envie o logo em PNG, JPEG, WebP ou SVG.")
        self.assertEqual(self.organizacao.versao_do_logo, 0)

    def test_logo_so_para_quem_e_da_organizacao(self):
        self.salvar(logo=arquivo(PNG))
        url_do_logo = reverse("logo", args=[self.slug, self.organizacao.versao_do_logo])
        convidado = membro(self.organizacao, "caio@example.com", papel=Membro.Papel.CONVIDADO)
        self.client.force_login(convidado)
        self.assertEqual(self.client.get(url_do_logo).status_code, 200)
        _, beto = organizacao_com_admin("Outra", "beto@example.com")
        self.client.force_login(beto)
        self.assertEqual(self.client.get(url_do_logo).status_code, 404)


@override_settings(
    MARCA_NOME="Fluxo Certo",
    MARCA_COR="#5b21b6",
    MARCA_LOGO="https://fluxocerto.example/icone.svg",
    CODIGO_FONTE="https://git.fluxocerto.example/cardume",
)
class MarcaDaInstalacaoTestes(TestCase):
    def test_entrada_com_a_marca_da_instalacao(self):
        resposta = self.client.get(reverse("account_login"))
        self.assertContains(resposta, "| Fluxo Certo</title>")
        self.assertContains(resposta, '<link rel="icon" href="https://fluxocerto.example/icone.svg">')
        self.assertContains(resposta, "<span>Fluxo Certo</span>")
        self.assertContains(resposta, "--agua: #5b21b6;")
        self.assertContains(resposta, 'href="https://git.fluxocerto.example/cardume"')
        self.assertNotContains(resposta, "Cardume")

    def test_organizacao_sem_marca_herda_a_da_instalacao(self):
        organizacao, ana = organizacao_com_admin()
        self.client.force_login(ana)
        resposta = self.client.post(
            reverse("membros", args=[organizacao.slug]), {"email": "ze@example.com", "papel": "membro"}, follow=True
        )
        self.assertContains(resposta, "--agua: #5b21b6;")
        self.assertEqual(mail.outbox[-1].subject, "Convite para Agência Maré no Fluxo Certo")
        self.assertIn("em Agência Maré no Fluxo Certo", mail.outbox[-1].body)
