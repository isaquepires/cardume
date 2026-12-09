"""Own domains: each organization can answer at its own address, with its brand from the sign-in page on."""

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from organizacoes import servicos
from organizacoes.marca import validar_dominio
from trabalho.tests.fabrica import organizacao_com_admin, pessoa

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
DOMINIO = "projetos.mare.com.br"
COM_DOMINIOS = override_settings(
    DOMINIOS_PROPRIOS=True, ALLOWED_HOSTS=["*"], HOSTS_DA_INSTALACAO=["testserver", ".cardume.example"]
)


class ValidacaoTestes(SimpleTestCase):
    def test_enderecos_aceitos(self):
        for dominio in (DOMINIO, "Projetos.Mare.com.br.", "xn--mar-epa.com.br", "a1.io"):
            with self.subTest(dominio=dominio):
                validar_dominio(dominio)

    def test_enderecos_recusados(self):
        for dominio in ("mare", "https://mare.com.br", "mare.com.br/projetos", "mare.com.br:8000", "-mare.com.br", "a..b.com"):
            with self.subTest(dominio=dominio), self.assertRaises(ValidationError):
                validar_dominio(dominio)


@COM_DOMINIOS
class DominioTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.organizacao.dominio = DOMINIO
        self.organizacao.save()
        self.slug = self.organizacao.slug

    def get(self, url, host=DOMINIO, **kwargs):
        return self.client.get(url, headers={"Host": host}, **kwargs)

    def test_dominio_e_guardado_em_minusculas_e_nao_repete(self):
        outra, _ = organizacao_com_admin("Outra", "beto@example.com")
        outra.dominio = "Projetos.MARE.com.br."
        with self.assertRaises(ValidationError):
            outra.full_clean()
        outra.dominio = "cardume.example"
        self.assertRaises(ValidationError, outra.full_clean)
        outra.dominio = "app.cardume.example"
        self.assertRaises(ValidationError, outra.full_clean)
        outra.dominio = "Outra.com.BR"
        outra.cor = "#0B6E4F"
        outra.full_clean()
        outra.save()
        outra.refresh_from_db()
        self.assertEqual((outra.dominio, outra.cor), ("outra.com.br", "#0b6e4f"))

    def test_host_desconhecido_e_recusado(self):
        self.assertEqual(self.get(reverse("account_login"), host="golpe.example.com").status_code, 400)
        self.assertEqual(self.get(reverse("account_login"), host="mare.com.br").status_code, 400)

    def test_hosts_da_instalacao_continuam_normais(self):
        resposta = self.get(reverse("account_login"), host="app.cardume.example")
        self.assertContains(resposta, "| Cardume</title>")

    def test_entrada_ja_com_a_marca_da_organizacao(self):
        servicos.alterar_marca(self.organizacao, cor="#0b6e4f", logo=SimpleUploadedFile("logo.png", PNG))
        resposta = self.get(reverse("account_login"))
        self.assertContains(resposta, "| Agência Maré</title>")
        self.assertContains(resposta, "--agua: #0b6e4f;")
        url_do_logo = reverse("logo", args=[self.slug, self.organizacao.versao_do_logo])
        self.assertContains(resposta, f'<img class="logo" src="{url_do_logo}" alt="Agência Maré">')
        # the sign-in page shows the logo to anyone, on the organization's domain only
        self.assertEqual(self.get(url_do_logo).content, PNG)
        self.assertEqual(self.client.get(url_do_logo).status_code, 302)

    def test_inicio_leva_ao_painel_da_organizacao(self):
        self.assertRedirects(self.get("/"), f"{reverse('account_login')}?next=/", fetch_redirect_response=False)
        self.client.force_login(self.ana)
        self.assertRedirects(
            self.get("/"), reverse("trabalho:painel", args=[self.slug]), fetch_redirect_response=False
        )

    def test_quem_nao_e_da_organizacao_sabe_o_que_fazer(self):
        self.client.force_login(pessoa("ze@example.com"))
        resposta = self.get("/")
        self.assertContains(resposta, "ze@example.com", status_code=403)
        self.assertContains(resposta, "Agência Maré", status_code=403)

    def test_so_a_organizacao_do_dominio_existe_nele(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        self.client.force_login(beto)
        self.assertEqual(self.get(reverse("trabalho:painel", args=[outra.slug])).status_code, 404)
        self.assertEqual(self.client.get(reverse("trabalho:painel", args=[outra.slug])).status_code, 200)
        self.assertEqual(self.get(reverse("nova_organizacao")).status_code, 404)

    def test_admin_da_instalacao_nao_abre_no_dominio(self):
        self.assertEqual(self.get(reverse("admin:login")).status_code, 404)
        self.assertEqual(self.get(reverse("admin:login"), host="app.cardume.example").status_code, 200)

    def test_paginas_da_organizacao_no_dominio(self):
        self.client.force_login(self.ana)
        resposta = self.get(reverse("trabalho:painel", args=[self.slug]))
        self.assertContains(resposta, "Agência Maré")
        resposta = self.get(reverse("configuracoes", args=[self.slug]))
        self.assertContains(resposta, f'<a href="https://{DOMINIO}/">{DOMINIO}</a>', html=False)

    def test_consulta_do_caddy(self):
        url = reverse("dominio_permitido")
        self.assertEqual(self.get(f"{url}?domain={DOMINIO}", host="app:8000").status_code, 200)
        self.assertEqual(self.get(f"{url}?domain=PROJETOS.mare.com.br", host="app:8000").status_code, 200)
        self.assertEqual(self.get(f"{url}?domain=golpe.example.com", host="app:8000").status_code, 404)
        self.assertEqual(self.get(url, host="app:8000").status_code, 404)

    @override_settings(SECURE_SSL_REDIRECT=True, SECURE_REDIRECT_EXEMPT=[r"^dominios/permitido/$"])
    def test_consulta_do_caddy_dispensa_https(self):
        url = reverse("dominio_permitido")
        self.assertEqual(self.get(f"{url}?domain={DOMINIO}", host="app:8000").status_code, 200)
        self.assertEqual(self.get(reverse("account_login"), host="app.cardume.example").status_code, 301)


class SemDominiosPropriosTestes(TestCase):
    """With DOMINIOS_PROPRIOS off (the default), domains saved in the database change nothing."""

    def test_dominio_salvo_nao_abre_o_host(self):
        organizacao, _ = organizacao_com_admin()
        organizacao.dominio = DOMINIO
        organizacao.save()
        self.assertEqual(self.client.get("/", headers={"Host": DOMINIO}).status_code, 400)
        url = reverse("dominio_permitido")
        self.assertEqual(self.client.get(f"{url}?domain={DOMINIO}").status_code, 404)

    def test_configuracoes_sem_secao_de_endereco(self):
        organizacao, ana = organizacao_com_admin()
        self.client.force_login(ana)
        self.assertNotContains(self.client.get(reverse("configuracoes", args=[organizacao.slug])), "Endereço próprio")
