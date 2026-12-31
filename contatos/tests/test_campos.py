"""The contacts' own custom fields."""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from contatos import campos, servicos
from contatos.models import CampoDeContato, Contato, OpcaoDeContato, ValorDeContato
from organizacoes.models import RegistroDeAuditoria
from trabalho.tests import fabrica

Tipo = CampoDeContato.Tipo


class CamposDosContatos(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org, cls.admin = fabrica.organizacao_com_admin()
        cls.bia = fabrica.membro(cls.org, "bia@example.com", nome="Bia Lima")
        cls.cnpj = CampoDeContato.objects.create(organizacao=cls.org, nome="CNPJ", na_lista=True, ordem=1)
        cls.segmento = CampoDeContato.objects.create(organizacao=cls.org, nome="Segmento", tipo=Tipo.LISTA, na_lista=True, ordem=2)
        cls.varejo = OpcaoDeContato.objects.create(campo=cls.segmento, nome="Alimentação")
        cls.contrato = CampoDeContato.objects.create(organizacao=cls.org, nome="Fim do contrato", tipo=Tipo.DATA, ordem=3)
        cls.gerente = CampoDeContato.objects.create(organizacao=cls.org, nome="Gerente", tipo=Tipo.PESSOA, ordem=4)
        cls.padaria = servicos.criar_contato(
            cls.org, {"tipo": Contato.Tipo.EMPRESA, "nome": "Padaria"}, valores={cls.cnpj: "12.345.678/0001-90", cls.segmento: cls.varejo}
        )

    def url(self, nome, *args):
        return reverse(f"contatos:{nome}", args=[self.org.slug, *args])

    def test_quem_gerencia_preenche_na_pagina_do_contato(self):
        self.client.force_login(self.bia)
        pagina = self.client.get(self.url("contato", self.padaria.pk))
        self.assertContains(pagina, "12.345.678/0001-90")
        self.assertContains(pagina, "Alimentação")
        self.client.post(
            self.url("contato", self.padaria.pk),
            {"tipo": "empresa", "nome": "Padaria", f"campo_{self.cnpj.pk}": "", f"campo_{self.segmento.pk}": self.varejo.pk,
             f"campo_{self.contrato.pk}": "2027-03-31", f"campo_{self.gerente.pk}": self.bia.pk},
        )
        valores = campos.valores([self.padaria], campos.campos(self.org))[self.padaria.pk]
        self.assertEqual(set(valores), {self.segmento.pk, self.contrato.pk, self.gerente.pk})
        self.assertEqual(valores[self.contrato.pk].data, date(2027, 3, 31))
        self.assertContains(self.client.get(self.url("contato", self.padaria.pk)), "Bia Lima")

    def test_contato_novo_ja_vem_com_os_campos_e_o_erro_fica_no_campo(self):
        self.client.force_login(self.bia)
        dados = {"tipo": "pessoa", "nome": "Marta", f"campo_{self.contrato.pk}": "ontem"}
        resposta = self.client.post(self.url("novo"), dados)
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Contato.objects.filter(nome="Marta").exists())
        self.client.post(self.url("novo"), {**dados, f"campo_{self.contrato.pk}": "2027-01-10"})
        self.assertEqual(ValorDeContato.objects.get(contato__nome="Marta").data, date(2027, 1, 10))

    def test_colunas_na_lista(self):
        servicos.criar_contato(self.org, {"nome": "Sem nada"})
        self.client.force_login(self.bia)
        with self.assertNumQueries(self._consultas()):
            pagina = self.client.get(self.url("lista"))
        self.assertContains(pagina, '<th scope="col">CNPJ</th>')
        self.assertContains(pagina, "<td>12.345.678/0001-90</td>")
        self.assertNotContains(pagina, '<th scope="col">Fim do contrato</th>')

    def _consultas(self):
        """How many queries the list takes with one contact: it takes as many with two."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.client.get(self.url("lista"))
        with CaptureQueriesContext(connection, ) as consultas:
            self.client.get(self.url("lista"), {"q": "padaria"})
        return len(consultas)

    def test_so_quem_configura_cria_muda_e_apaga(self):
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(self.url("campos")).status_code, 403)
        self.assertNotContains(self.client.get(self.url("lista")), self.url("campos"))
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url("lista")), self.url("campos"))
        opcoes = {"opcoes-TOTAL_FORMS": 2, "opcoes-INITIAL_FORMS": 0, "opcoes-0-nome": "Ouro", "opcoes-1-nome": "Prata"}
        self.client.post(self.url("novo_campo"), {"nome": "Plano", "tipo": "lista", "ordem": 5, "na_lista": "on", **opcoes})
        plano = CampoDeContato.objects.get(nome="Plano")
        self.assertEqual([opcao.nome for opcao in plano.opcoes.all()], ["Ouro", "Prata"])
        self.assertContains(self.client.get(self.url("campos")), "Ouro, Prata")
        repetido = self.client.post(self.url("novo_campo"), {"nome": "plano", "tipo": "texto", "ordem": 6, **opcoes})
        self.assertContains(repetido, "Os contatos já têm um campo com esse nome.")
        em_uso = self.client.post(self.url("campo", self.cnpj.pk), {"nome": "CNPJ", "tipo": "data", "ordem": 1, **opcoes})
        self.assertContains(em_uso, "Este campo já tem valores nos contatos.")
        self.client.post(self.url("campo", plano.pk), {"acao": "apagar"})
        self.assertFalse(CampoDeContato.objects.filter(nome="Plano").exists())
        acoes = RegistroDeAuditoria.objects.filter(acao__startswith="campo_de_contato").values_list("acao", flat=True)
        self.assertEqual(sorted(acoes), ["campo_de_contato_apagado", "campo_de_contato_criado"])

    def test_os_de_outra_organizacao_nao_se_misturam(self):
        outra, dono = fabrica.organizacao_com_admin("Outra", "dono@example.com")
        self.client.force_login(dono)
        self.assertEqual(self.client.get(reverse("contatos:campo", args=[outra.slug, self.cnpj.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("contatos:novo", args=[outra.slug])), "CNPJ")

    def test_busca_pelo_valor(self):
        def achados(texto):
            return [contato.nome for contato in Contato.objects.filter(organizacao=self.org).buscar(texto)]

        self.assertEqual(achados("12.345"), ["Padaria"])
        self.assertEqual(achados("padaria alimentacao"), ["Padaria"])
        self.assertEqual(achados("alimentacao dentista"), [])

    def test_entram_nos_dados_do_contato_e_nos_de_quem_e_citado(self):
        campos.salvar_valores(self.padaria, {self.gerente: self.bia, self.contrato: date(2027, 3, 31)})
        self.assertEqual(
            servicos.exportar_contato(self.padaria)["campos"],
            {"CNPJ": "12.345.678/0001-90", "Segmento": "Alimentação", "Fim do contrato": "31/03/2027", "Gerente": "Bia Lima"},
        )
        self.assertEqual(
            campos.dados_pessoais(self.bia, [self.org.pk]),
            [{"organizacao": self.org.slug, "contato": self.padaria.pk, "campo": "Gerente"}],
        )

    def test_criar_campo_trazido_de_fora(self):
        novo = campos.criar_campo(self.org, "cnpj", Tipo.NUMERO, por=self.admin)
        self.assertEqual((novo.nome, novo.ordem), ("cnpj (2)", 5))
        campos.salvar_valores(self.padaria, {novo: Decimal("10")})
        self.assertEqual(self.padaria.valores.get(campo=novo).mostrar(), "10")
