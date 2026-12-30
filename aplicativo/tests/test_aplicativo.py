"""The installable app: what the pages tell the browser, the manifest, the icons, the settings and the service worker."""

import io
import json
import re

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from aplicativo import icones, servicos
from aplicativo.models import Aplicativo
from modelos.kits import KITS
from organizacoes.models import Logo, Organizacao, RegistroDeAuditoria
from trabalho.tests.fabrica import membro, organizacao_com_admin


def figura(largura, altura=None, cor=(200, 30, 30), formato="PNG", modo="RGB"):
    saida = io.BytesIO()
    Image.new(modo, (largura, altura or largura), cor).save(saida, formato)
    return saida.getvalue()


def ler(conteudo):
    imagem = Image.open(io.BytesIO(conteudo))
    return imagem, imagem.convert("RGB")


class ComAplicativo(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.client.force_login(self.ana)

    def url(self, nome):
        return reverse(f"aplicativo:{nome}", args=[self.organizacao.slug])

    def painel(self):
        return self.client.get(reverse("trabalho:painel", args=[self.organizacao.slug]))

    def endereco_do_manifesto(self):
        return re.search(r'rel="manifest" href="([^"]+)"', self.painel().content.decode())[1]

    def manifesto(self, idioma="pt-br"):
        """As a phone asks for it: with no cookies."""
        endereco = self.endereco_do_manifesto().split("?")[0]
        return Client().get(f"{endereco}?idioma={idioma}")


class NasPaginasTests(ComAplicativo):
    def test_paginas_da_organizacao_falam_do_aplicativo(self):
        pagina = self.painel()
        self.assertContains(pagina, 'rel="manifest"')
        self.assertContains(pagina, 'rel="apple-touch-icon"')
        self.assertContains(pagina, 'name="theme-color" content="#0a6aa6"')
        self.assertContains(pagina, "/aplicativo/trabalhador.js?idioma=pt-br")
        self.assertContains(pagina, self.url("instalar"))

    def test_fora_da_organizacao_e_com_o_modulo_desligado_nao(self):
        self.assertNotContains(self.client.get(reverse("contas:conta")), 'rel="manifest"')
        endereco = self.endereco_do_manifesto()
        self.organizacao.estado_dos_modulos = {"aplicativo": False}
        self.organizacao.save(update_fields=["estado_dos_modulos"])
        self.assertNotContains(self.painel(), 'rel="manifest"')
        self.assertEqual(self.client.get(self.url("instalar")).status_code, 404)
        self.assertEqual(self.client.get(endereco).status_code, 404)

    def test_paginas_publicas_da_organizacao_nao(self):
        # the portal and the forms wear the organization's brand, but the app is for its members
        self.organizacao.estado_dos_modulos = {"portal": True}
        self.organizacao.save(update_fields=["estado_dos_modulos"])
        pagina = Client().get(reverse("portal-geral:entrar", args=[self.organizacao.slug]))
        self.assertEqual(pagina.status_code, 200)
        self.assertNotContains(pagina, 'rel="manifest"')

    def test_todos_os_kits_ligam(self):
        for kit in KITS:
            self.assertIn("aplicativo", kit.modulos, kit.chave)

    def test_paginas_nao_leem_o_icone(self):
        servicos.configurar(self.organizacao, nome_curto="", icone=icones.preparar(SimpleUploadedFile("i.png", figura(256))), por=self.ana)
        self.assertIn("icone", servicos.aplicativo_de(self.organizacao).get_deferred_fields())

    def test_como_instalar(self):
        self.client.force_login(self.bia)
        pagina = self.client.get(self.url("instalar"))
        self.assertContains(pagina, "No iPhone e no iPad")
        self.assertNotContains(pagina, self.url("configurar"))


class ManifestoTests(ComAplicativo):
    def test_o_que_diz(self):
        Organizacao.objects.filter(pk=self.organizacao.pk).update(cor="#164272")
        self.organizacao.refresh_from_db()
        resposta = self.manifesto()
        self.assertEqual(resposta["Content-Type"], "application/manifest+json")
        dados = json.loads(resposta.content)
        self.assertEqual(dados["name"], self.organizacao.nome)
        self.assertEqual(dados["short_name"], self.organizacao.nome)
        self.assertEqual(dados["start_url"], reverse("trabalho:painel", args=[self.organizacao.slug]))
        self.assertEqual((dados["scope"], dados["display"], dados["theme_color"]), ("/", "standalone", "#164272"))
        self.assertEqual(
            [(icone["sizes"], icone["purpose"]) for icone in dados["icons"]],
            [("192x192", "any"), ("512x512", "any"), ("192x192", "maskable"), ("512x512", "maskable")],
        )
        self.assertEqual([atalho["name"] for atalho in dados["shortcuts"]], ["Minhas tarefas", "Fluxos"])

    def test_no_idioma_e_com_as_palavras_da_organizacao(self):
        self.organizacao.vocabulario = {"en": {"fluxo": "pipeline", "fluxos": "pipelines"}}
        self.organizacao.save(update_fields=["vocabulario"])
        dados = json.loads(self.manifesto("en").content)
        self.assertEqual(dados["lang"], "en")
        self.assertEqual([atalho["name"] for atalho in dados["shortcuts"]], ["My tasks", "Pipelines"])
        # an unknown language leaves it in the browser's
        self.assertEqual(self.manifesto("xx").status_code, 200)

    def test_enderecos_adivinhados_nao_dizem_nada(self):
        chave = servicos.chave(self.organizacao)
        for outra in (str(self.organizacao.pk), f"{self.organizacao.pk}-abc", chave[:-1], f"9{chave}"):
            self.assertEqual(Client().get(reverse("aplicativo-geral:manifesto", args=[outra])).status_code, 404, outra)

    @override_settings(DOMINIOS_PROPRIOS=True, HOSTS_DA_INSTALACAO=["testserver"], ALLOWED_HOSTS=["*"])
    def test_no_dominio_de_uma_organizacao_so_o_aplicativo_dela(self):
        outra, _admin = organizacao_com_admin("Outra", "outra@example.com")
        Organizacao.objects.filter(pk=outra.pk).update(dominio="projetos.outra.example")
        endereco = reverse("aplicativo-geral:manifesto", args=[servicos.chave(self.organizacao)])
        self.assertEqual(Client().get(endereco, headers={"host": "projetos.outra.example"}).status_code, 404)
        dela = reverse("aplicativo-geral:manifesto", args=[servicos.chave(outra)])
        self.assertEqual(Client().get(dela, headers={"host": "projetos.outra.example"}).status_code, 200)


class IconesTests(ComAplicativo):
    def test_iniciais(self):
        for nome, letras in {
            "Agência Maré (exemplo)": "AM",
            "Pão de Queijo da Bia": "PQ",
            "PLUS Facilities": "PF",
            "Órbita": "O",
            "escola nova": "EN",
            "3 Irmãos": "3I",
            "東京": "",
        }.items():
            self.assertEqual(icones.iniciais(nome), letras, nome)

    def test_servido_sem_entrar_e_guardado_pelo_navegador(self):
        for icone in json.loads(self.manifesto().content)["icons"]:
            resposta = Client().get(icone["src"])
            self.assertEqual(resposta["Content-Type"], "image/png")
            self.assertIn("immutable", resposta["Cache-Control"])
            self.assertEqual("{}x{}".format(*ler(resposta.content)[0].size), icone["sizes"])
        self.assertEqual(Client().get(icone["src"].replace("512", "4000")).status_code, 404)

    def test_endereco_antigo_leva_ao_atual(self):
        antigo = servicos.endereco_do_icone(self.organizacao, 192, mascara=True)
        self.organizacao.nome = "Nome Novo"
        self.organizacao.save(update_fields=["nome"])
        atual = servicos.endereco_do_icone(self.organizacao, 192, mascara=True)
        self.assertNotEqual(antigo, atual)
        self.assertRedirects(Client().get(antigo), atual)

    def test_logo_quase_quadrado_vira_o_icone_e_o_comprido_nao(self):
        def com_logo(conteudo, tipo="image/png"):
            Logo.objects.update_or_create(organizacao=self.organizacao, defaults={"conteudo": conteudo, "tipo": tipo})
            self.organizacao.versao_do_logo += 1
            self.organizacao.save(update_fields=["versao_do_logo"])
            return ler(servicos.icone(self.organizacao, 192))[1]

        azul = (10, 106, 166)
        self.assertEqual(com_logo(figura(300, 260)).getpixel((96, 96)), (200, 30, 30))
        self.assertEqual(com_logo(figura(600, 100)).getpixel((3, 3)), azul)
        self.assertEqual(com_logo(b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml").getpixel((3, 3)), azul)

    def test_fundo_transparente_fica_branco(self):
        conteudo = figura(200, cor=(0, 0, 0, 0), modo="RGBA")
        self.assertEqual(ler(icones.desenhar(lado=192, icone=conteudo))[1].getpixel((3, 3)), (255, 255, 255))

    def test_nome_sem_letras_que_a_fonte_tenha(self):
        imagem = ler(icones.desenhar(lado=192, nome="東京", cor="#0a6aa6"))[1]
        self.assertIn((255, 255, 255), {cor for _total, cor in imagem.getcolors(100000)})


class ConfigurarTests(ComAplicativo):
    def enviar(self, conteudo=None, **dados):
        if conteudo is not None:
            dados["icone"] = SimpleUploadedFile("icone.png", conteudo)
        return self.client.post(self.url("configurar"), dados)

    def test_nome_e_icone(self):
        antes = servicos.endereco_do_icone(self.organizacao, 512)
        self.assertRedirects(self.enviar(figura(256, formato="WEBP"), nome_curto="  Agência   Maré "), self.url("configurar"))
        aplicativo = Aplicativo.objects.get(organizacao=self.organizacao)
        self.assertEqual(aplicativo.nome_curto, "Agência Maré")
        # what is kept is a new PNG, not the file sent
        self.assertEqual((ler(aplicativo.icone)[0].format, ler(aplicativo.icone)[0].size), ("PNG", (512, 512)))
        self.assertEqual(json.loads(self.manifesto().content)["short_name"], "Agência Maré")
        depois = servicos.endereco_do_icone(self.organizacao, 512)
        self.assertNotEqual(antes, depois)
        # WebP loses a little of the color
        vermelho, _verde, azul = ler(Client().get(depois).content)[1].getpixel((256, 256))
        self.assertTrue(vermelho > 190 and azul < 40)
        self.assertTrue(RegistroDeAuditoria.objects.filter(organizacao=self.organizacao, acao="aplicativo_configurado").exists())

    def test_tirar_o_icone(self):
        self.enviar(figura(256))
        com_ele = servicos.endereco_do_icone(self.organizacao, 192)
        self.assertContains(self.client.get(self.url("configurar")), "Remover o ícone enviado")
        self.enviar(remover_icone="on")
        self.assertIsNone(Aplicativo.objects.get(organizacao=self.organizacao).icone)
        self.enviar(figura(256))
        self.assertNotEqual(servicos.endereco_do_icone(self.organizacao, 192), com_ele)

    def test_salvar_sem_mudar_nada_nao_registra(self):
        self.enviar(nome_curto="")
        self.assertFalse(Aplicativo.objects.exists())
        self.assertFalse(RegistroDeAuditoria.objects.filter(acao="aplicativo_configurado").exists())

    def test_o_que_nao_serve(self):
        grande = SimpleUploadedFile("icone.png", b"\x89PNG" + b"0" * icones.TAMANHO_MAXIMO)
        self.assertContains(self.client.post(self.url("configurar"), {"icone": grande}), "O ícone pode ter até 2 MB.")
        self.assertContains(self.enviar(b"GIF89a nada"), "Envie o ícone em PNG, JPEG ou WebP.")
        self.assertContains(self.enviar(figura(300, 200)), "Este tem 300 por 200.")
        self.assertContains(self.enviar(figura(64)), "pelo menos 180 pixels")
        # a small file that opens into a huge picture is not opened
        self.assertContains(self.enviar(figura(4097, cor=1, modo="1")), "Envie o ícone em PNG, JPEG ou WebP.")
        self.assertFalse(Aplicativo.objects.exists())

    def test_so_administradores(self):
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(self.url("configurar")).status_code, 403)


class SemConexaoTests(ComAplicativo):
    def test_trabalhador(self):
        endereco = reverse("aplicativo-geral:trabalhador")
        resposta = Client().get(f"{endereco}?idioma=en")
        self.assertEqual(resposta["Service-Worker-Allowed"], "/")
        self.assertTrue(resposta["Content-Type"].startswith("text/javascript"))
        texto = resposta.content.decode()
        # escapejs writes the address with \\u escapes, as JavaScript reads it
        pagina = re.search(r'SEM_CONEXAO = "([^"]+)"', texto)[1].encode().decode("unicode_escape")
        self.assertEqual(pagina, "/aplicativo/sem-conexao/?idioma=en")
        self.assertContains(Client().get(pagina), "No connection")
        versoes = {re.search(r'GUARDADO = "([^"]+)"', t)[1] for t in (texto, Client().get(f"{endereco}?idioma=pt-br").content.decode())}
        self.assertEqual(len(versoes), 2)

    def test_pagina_sem_conexao_nao_depende_de_nada(self):
        pagina = Client().get(reverse("aplicativo-geral:sem_conexao") + "?idioma=pt-br").content.decode()
        self.assertIn("Sem conexão", pagina)
        self.assertNotRegex(pagina, r'(src|href)=')
