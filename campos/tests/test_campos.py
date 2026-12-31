"""Custom fields: defining them, filling them on cards and where they show."""

from datetime import date
from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from campos import regras, servicos
from campos.models import Campo, Opcao, Valor
from contas import servicos as contas
from organizacoes import servicos as organizacoes
from trabalho import servicos as trabalho
from trabalho.models import Evento
from trabalho.tests.fabrica import fluxo, ler_xlsx, membro, membro_de, organizacao_com_admin

Tipo = Campo.Tipo


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.comercial = fluxo(self.organizacao, self.ana)
        self.entrada = self.comercial.colunas.order_by("ordem").first()
        self.card = trabalho.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)

    def campo(self, nome, tipo=Tipo.TEXTO, opcoes=(), fluxo=None, **outros):
        campo = Campo.objects.create(
            organizacao=self.organizacao, fluxo=fluxo or self.comercial, nome=nome, tipo=tipo, **outros
        )
        for opcao in opcoes:
            Opcao.objects.create(campo=campo, nome=opcao)
        return campo

    def opcao(self, campo, nome):
        return campo.opcoes.get(nome=nome)

    def mostrar(self, campo, **kwargs):
        return Valor.objects.get(card=self.card, campo=campo).mostrar(**kwargs)


class ValoresTestes(Base):
    def test_salvar_mostrar_e_linha_do_tempo(self):
        valor = self.campo("Proposta", Tipo.NUMERO)
        origem = self.campo("Origem", Tipo.LISTA, ["Indicação", "Site"])
        canais = self.campo("Canais", Tipo.VARIAS, ["Email", "WhatsApp", "Telefone"])
        entrega = self.campo("Entrega", Tipo.DATA)
        aprovado = self.campo("Aprovado", Tipo.SIM_NAO)
        arquivos = self.campo("Arquivos", Tipo.LINK)
        designer = self.campo("Designer", Tipo.PESSOA)
        notas = self.campo("Notas", Tipo.PARAGRAFO)
        alterados = servicos.salvar_valores(
            self.card,
            {
                valor: Decimal("12500.00"),
                origem: self.opcao(origem, "Site"),
                canais: [self.opcao(canais, "Email"), self.opcao(canais, "Telefone")],
                entrega: date(2026, 12, 24),
                aprovado: False,
                arquivos: "https://arquivos.example.com/padaria/fotos",
                designer: self.bia,
                notas: "x" * 80,
            },
            self.ana,
        )
        self.assertEqual(len(alterados), 8)
        evento = self.card.eventos.filter(tipo=Evento.Tipo.EDITADO).get()
        self.assertEqual(evento.campos_editados[:2], ["Proposta", "Origem"])
        with translation.override("pt-br"):
            self.assertEqual(self.mostrar(valor), "12.500")
            self.assertEqual(self.mostrar(entrega), "24/12/2026")
            self.assertEqual(self.mostrar(aprovado), "Não")
        with translation.override("en"):
            self.assertEqual(self.mostrar(valor), "12,500")
        self.assertEqual(self.mostrar(origem), "Site")
        self.assertEqual(self.mostrar(canais), "Email, Telefone")
        self.assertEqual(self.mostrar(arquivos, curto=True), "arquivos.example.com")
        self.assertEqual(self.mostrar(designer), "Bia Lima")
        self.assertEqual(len(self.mostrar(notas, curto=True)), 60)
        self.assertEqual(str(Valor.objects.get(campo=origem)), "Origem: Site")

        # the same values change nothing and write no line
        self.assertEqual(servicos.salvar_valores(self.card, {valor: Decimal("12500"), aprovado: False}, self.ana), [])
        with translation.override("pt-br"):
            servicos.salvar_valores(self.card, {valor: Decimal("99.5"), aprovado: True}, self.bia)
            self.assertEqual(self.mostrar(valor), "99,50")
            self.assertEqual(self.mostrar(aprovado), "Sim")
        # emptying a field removes its value
        servicos.salvar_valores(self.card, {canais: [], designer: None, notas: ""}, self.bia)
        self.assertFalse(Valor.objects.filter(campo__in=[canais, designer, notas]).exists())
        self.assertEqual(servicos.salvar_valores(self.card, {canais: [], notas: ""}, self.bia), [])

    def test_pessoa_que_sai_deixa_o_campo_vazio(self):
        designer = self.campo("Designer", Tipo.PESSOA)
        servicos.salvar_valores(self.card, {designer: self.bia}, self.ana)
        self.bia.delete()
        self.assertEqual(self.mostrar(designer), "")
        self.assertEqual(servicos.salvar_valores(self.card, {designer: None}, self.ana), [])

    def test_detalhes_da_capa(self):
        origem = self.campo("Origem", Tipo.LISTA, ["Site"], no_quadro=True, ordem=2)
        valor = self.campo("Proposta", Tipo.NUMERO, no_quadro=True, ordem=1)
        escondido = self.campo("Notas", no_quadro=False)
        producao = fluxo(self.organizacao, self.ana, nome="Produção", colunas=("Briefing", "Entregue"))
        de_outro_fluxo = self.campo("Arquivos", Tipo.LINK, fluxo=producao, no_quadro=True)
        trabalho.vincular_card(self.card, producao.colunas.first(), self.ana)
        servicos.salvar_valores(
            self.card,
            {
                origem: self.opcao(origem, "Site"), valor: Decimal(3), escondido: "nada",
                de_outro_fluxo: "https://arquivos.example.com/x",
            },
            self.ana,
        )
        vinculos = list(self.card.vinculos.order_by("fluxo_id"))
        detalhes = [(vinculo.fluxo_id, detalhe.rotulo, detalhe.texto) for vinculo, detalhe in regras.detalhes_da_capa(vinculos)]
        self.assertEqual(
            detalhes,
            [
                (self.comercial.pk, "Proposta", "3"),
                (self.comercial.pk, "Origem", "Site"),
                (producao.pk, "Arquivos", "arquivos.example.com"),
            ],
        )
        # in a downloaded spreadsheet a number stays a number, and a link goes in whole
        planilha = [detalhe.planilha for _vinculo, detalhe in regras.detalhes_da_capa(vinculos)]
        self.assertEqual(planilha, [Decimal(3), "Site", "https://arquivos.example.com/x"])
        self.assertEqual(str(planilha[0]), "3")
        prazo = self.campo("Entrega", Tipo.DATA, no_quadro=True, ordem=3)
        servicos.salvar_valores(self.card, {valor: Decimal("4800.5"), prazo: date(2026, 12, 20)}, self.ana)
        self.assertEqual(
            [detalhe.planilha for vinculo, detalhe in regras.detalhes_da_capa(vinculos) if vinculo.fluxo_id == self.comercial.pk],
            [Decimal("4800.50"), "Site", date(2026, 12, 20)],
        )
        lista = reverse("trabalho:planilha_da_lista_excel", args=[self.organizacao.slug, self.comercial.pk])
        self.client.force_login(self.ana)
        cabecalho, linha = ler_xlsx(self.client.get(lista).content)
        self.assertEqual(cabecalho[11:14], ["Proposta", "Origem", "Entrega"])
        self.assertEqual(linha[11:14], ["4800.50", "Site", str((date(2026, 12, 20) - date(1899, 12, 30)).days)])

        Campo.objects.update(no_quadro=False)
        self.assertEqual(list(regras.detalhes_da_capa(vinculos)), [])

    def test_dados_pessoais_na_exportacao(self):
        designer = self.campo("Designer", Tipo.PESSOA)
        servicos.salvar_valores(self.card, {designer: self.bia}, self.ana)
        dados = contas.exportar_dados(self.bia)
        self.assertEqual(
            dados["modulos"]["campos"],
            [{"organizacao": self.slug, "card": self.card.numero, "fluxo": "Comercial", "campo": "Designer"}],
        )
        self.assertNotIn("campos", contas.exportar_dados(self.ana)["modulos"])


class PaginasDosCamposTestes(Base):
    def setUp(self):
        super().setUp()
        self.url = reverse("campos:fluxo", args=[self.slug, self.comercial.pk])
        self.novo = reverse("campos:novo", args=[self.slug, self.comercial.pk])
        self.client.force_login(self.bia)

    def dados(self, **mais):
        dados = {
            "nome": "Origem", "tipo": Tipo.LISTA, "no_quadro": "on", "ordem": 1,
            "opcoes-TOTAL_FORMS": 3, "opcoes-INITIAL_FORMS": 0,
            "opcoes-0-nome": "Indicação", "opcoes-1-nome": "Site", "opcoes-2-nome": "",
        }
        dados.update(mais)
        return dados

    def test_copia_do_card(self):
        origem, tags, dia = self.campo("Origem"), self.campo("Peças", Tipo.VARIAS, ["Logo", "Site"]), self.campo("Dia", Tipo.DATA)
        salvos = {origem: "Indicação", tags: list(tags.opcoes.all()), dia: date(2027, 1, 5)}
        servicos.salvar_valores(self.card, salvos, self.ana)
        ana = membro_de(self.organizacao, self.ana)
        copia = trabalho.duplicar_card(self.card, ana, "Cópia", colunas=[self.entrada])
        valores = {valor.campo: valor.mostrar() for valor in Valor.objects.filter(card=copia)}
        self.assertEqual(valores, {origem: "Indicação", tags: "Logo, Site"})
        com_prazos = trabalho.duplicar_card(self.card, ana, "Cópia", colunas=[self.entrada], prazos=True)
        self.assertEqual(Valor.objects.filter(card=com_prazos).count(), 3)
        # the fields belong to the flow: out of it, there is nothing to copy
        self.assertFalse(Valor.objects.filter(card=trabalho.duplicar_card(self.card, ana, "Solta")).exists())
        self.assertEqual(Valor.objects.filter(card=self.card).count(), 3)

    def test_criar_alterar_e_apagar(self):
        self.assertContains(self.client.get(self.url), "Nenhum campo ainda.")
        self.assertEqual(self.client.get(self.novo).context["form"].initial["ordem"], 1)
        self.assertRedirects(self.client.post(self.novo, self.dados()), self.url)
        campo = Campo.objects.get()
        self.assertEqual((campo.nome, campo.tipo, campo.no_quadro), ("Origem", Tipo.LISTA, True))
        self.assertEqual([opcao.nome for opcao in campo.opcoes.all()], ["Indicação", "Site"])
        self.assertContains(self.client.get(self.url), "Uma opção de uma lista: Indicação, Site")
        self.assertEqual(self.client.get(self.novo).context["form"].initial["ordem"], 2)

        indicacao, site = campo.opcoes.all()
        servicos.salvar_valores(self.card, {campo: site}, self.ana)
        url = reverse("campos:campo", args=[self.slug, campo.pk])
        resposta = self.client.post(url, self.dados(**{
            "nome": "Origem do cliente", "no_quadro": "",
            "opcoes-TOTAL_FORMS": 4, "opcoes-INITIAL_FORMS": 2,
            "opcoes-0-id": indicacao.pk, "opcoes-0-nome": "Indicação", "opcoes-0-DELETE": "on",
            "opcoes-1-id": site.pk, "opcoes-1-nome": "Site próprio",
            "opcoes-2-nome": "Instagram", "opcoes-3-nome": "",
        }))
        self.assertRedirects(resposta, self.url)
        campo.refresh_from_db()
        self.assertEqual((campo.nome, campo.no_quadro), ("Origem do cliente", False))
        self.assertEqual([opcao.nome for opcao in campo.opcoes.all()], ["Site próprio", "Instagram"])
        self.assertEqual(self.mostrar(campo), "Site próprio", "renaming a choice keeps it on the cards")

        self.client.post(url, {"acao": "apagar"})
        self.assertFalse(Campo.objects.exists())
        self.assertFalse(Valor.objects.exists())
        acoes = [registro.acao for registro in self.organizacao.auditoria.all()[:3]]
        self.assertEqual(acoes, ["campo_apagado", "campo_alterado", "campo_criado"])
        self.client.force_login(self.ana)
        auditoria = self.client.get(reverse("auditoria", args=[self.slug]))
        self.assertContains(auditoria, "<strong>Bia Lima</strong> criou o campo Origem em Comercial", html=True)

    def test_campo_que_nao_e_lista_perde_as_opcoes(self):
        campo = self.campo("Origem", Tipo.LISTA, ["Site"])
        url = reverse("campos:campo", args=[self.slug, campo.pk])
        self.client.post(url, self.dados(tipo=Tipo.TEXTO, **{"opcoes-TOTAL_FORMS": 0}))
        campo.refresh_from_db()
        self.assertEqual(campo.tipo, Tipo.TEXTO)
        self.assertFalse(campo.opcoes.exists())

    def test_validacao(self):
        resposta = self.client.post(self.novo, self.dados(**{"opcoes-0-nome": "", "opcoes-1-nome": ""}))
        self.assertContains(resposta, "Uma lista precisa de pelo menos uma opção.")
        resposta = self.client.post(self.novo, self.dados(**{"opcoes-1-nome": "indicação"}))
        self.assertContains(resposta, "A opção indicação aparece duas vezes.")
        self.campo("origem")
        resposta = self.client.post(self.novo, self.dados())
        self.assertContains(resposta, "Este fluxo já tem um campo com esse nome.")
        self.assertEqual(Campo.objects.count(), 1)

        numero = self.campo("Proposta", Tipo.NUMERO)
        servicos.salvar_valores(self.card, {numero: Decimal(10)}, self.ana)
        resposta = self.client.post(
            reverse("campos:campo", args=[self.slug, numero.pk]), self.dados(nome="Proposta", tipo=Tipo.TEXTO)
        )
        self.assertContains(resposta, "Este campo já tem valores nos cards.")

    def test_quem_pode_e_modulo_desligado(self):
        secreto = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        self.assertEqual(self.client.get(reverse("campos:fluxo", args=[self.slug, secreto.pk])).status_code, 404)
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.ana)
        configuracao = reverse("trabalho:configurar_fluxo", args=[self.slug, self.comercial.pk])
        self.assertContains(self.client.get(configuracao), "Os cards deste fluxo ainda não têm campos próprios.")
        self.campo("Origem")
        self.assertContains(self.client.get(configuracao), "1 campo nos cards deste fluxo.")
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertNotContains(self.client.get(configuracao), self.url)


class CardTestes(Base):
    def setUp(self):
        super().setUp()
        self.origem = self.campo("Origem", Tipo.LISTA, ["Indicação", "Site"], no_quadro=True)
        self.valor = self.campo("Proposta", Tipo.NUMERO)
        self.pagina = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.salvar = reverse("campos:valores", args=[self.slug, self.card.numero, self.comercial.pk])
        self.prefixo = f"fluxo{self.comercial.pk}-campo_"

    def test_preencher_pela_pagina_do_card(self):
        self.client.force_login(self.bia)
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, "Editar os campos")
        self.assertNotContains(pagina, "Editar os campos de")
        site = self.opcao(self.origem, "Site")
        dados = {f"{self.prefixo}{self.origem.pk}": site.pk, f"{self.prefixo}{self.valor.pk}": "1.234,50"}
        with translation.override("pt-br"):
            resposta = self.client.post(self.salvar, dados, follow=True)
        self.assertContains(resposta, "Campos salvos.")
        self.assertContains(resposta, "1.234,50")
        self.assertContains(resposta, "alterou Origem, Proposta.")
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk]))
        self.assertContains(quadro, '<dt>Origem</dt><dd title="Site">Site</dd>', html=True)
        self.assertNotContains(quadro, "<dt>Proposta</dt>", html=True)

        self.client.cookies["django_language"] = "en"
        self.client.post(self.salvar, {f"{self.prefixo}{self.origem.pk}": site.pk, f"{self.prefixo}{self.valor.pk}": "2,000.75"})
        with translation.override("en"):
            self.assertEqual(self.mostrar(self.valor), "2,000.75")
        self.client.cookies["django_language"] = "pt-br"
        resposta = self.client.post(self.salvar, {f"{self.prefixo}{self.valor.pk}": "muito"}, follow=True)
        self.assertContains(resposta, "Não deu para salvar os campos. Proposta:")

    def test_quem_so_ve_nao_edita_e_card_fora_do_fluxo(self):
        servicos.salvar_valores(self.card, {self.origem: self.opcao(self.origem, "Site")}, self.ana)
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.client.force_login(self.bia)
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, "<dt>Origem</dt>", html=True)
        self.assertNotContains(pagina, "Editar os campos")
        self.assertEqual(self.client.post(self.salvar, {}).status_code, 403)

        self.client.force_login(self.ana)
        outro = fluxo(self.organizacao, self.ana, nome="Produção", colunas=("Briefing",))
        url = reverse("campos:valores", args=[self.slug, self.card.numero, outro.pk])
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_dois_fluxos_e_card_sem_campos(self):
        producao = fluxo(self.organizacao, self.ana, nome="Produção", colunas=("Briefing",))
        self.campo("Arquivos", Tipo.LINK, fluxo=producao)
        trabalho.vincular_card(self.card, producao.colunas.first(), self.ana)
        self.client.force_login(self.ana)
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, "Editar os campos de Comercial")
        self.assertContains(pagina, "Editar os campos de Produção")
        Campo.objects.all().delete()
        self.assertNotContains(self.client.get(self.pagina), "Editar os campos")

    def test_todos_os_tipos_pelo_formulario(self):
        canais = self.campo("Canais", Tipo.VARIAS, ["Email", "WhatsApp"])
        tipos = {
            self.campo("Contato"): "Marta",
            self.campo("Notas", Tipo.PARAGRAFO): "Prefere falar à tarde.",
            self.campo("Entrega", Tipo.DATA): "2026-12-24",
            self.campo("Aprovado", Tipo.SIM_NAO): "false",
            self.campo("Arquivos", Tipo.LINK): "arquivos.example.com/padaria",
            self.campo("Designer", Tipo.PESSOA): self.bia.pk,
            canais: [self.opcao(canais, "Email").pk, self.opcao(canais, "WhatsApp").pk],
        }
        self.client.force_login(self.ana)
        dados = {f"{self.prefixo}{campo.pk}": valor for campo, valor in tipos.items()}
        self.client.post(self.salvar, dados)
        self.assertEqual(Valor.objects.filter(card=self.card).count(), 7)
        self.assertEqual(Valor.objects.get(campo__nome="Arquivos").texto, "https://arquivos.example.com/padaria")
        self.assertIs(Valor.objects.get(campo__nome="Aprovado").sim, False)
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, '<option value="false" selected>Não</option>', html=True)
        self.assertContains(pagina, 'value="2026-12-24"')
        self.assertContains(pagina, "Prefere falar à tarde.")
        self.assertContains(pagina, "Email, WhatsApp")
        self.assertContains(pagina, '<a href="https://arquivos.example.com/padaria" rel="noopener noreferrer" target="_blank">')


class DesligadoNoFluxoTestes(Base):
    def test_campos_somem_do_fluxo_desligado(self):
        origem = self.campo("Origem", Tipo.LISTA, ["Site"], no_quadro=True)
        servicos.salvar_valores(self.card, {origem: self.opcao(origem, "Site")}, self.ana)
        trabalho.escolher_modulos_do_fluxo(self.comercial, ["campos"])
        self.client.force_login(self.ana)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.comercial.pk]))
        self.assertNotContains(quadro, "<dt>Origem</dt>", html=True)
        pagina = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertNotContains(pagina, "Editar os campos")
        salvar = reverse("campos:valores", args=[self.slug, self.card.numero, self.comercial.pk])
        self.assertEqual(self.client.post(salvar, {}).status_code, 404)
        lista = self.client.get(reverse("campos:fluxo", args=[self.slug, self.comercial.pk]))
        self.assertContains(lista, "estão desligados neste fluxo")
        self.assertTrue(Valor.objects.filter(campo=origem).exists(), "the values stay")


class BuscaPelosCamposTestes(Base):
    def achados(self, usuario, texto):
        grupos = regras.buscar(membro_de(self.organizacao, usuario), texto, 10)
        return [(achado.titulo, achado.onde) for grupo in grupos for achado in grupo.achados]

    def test_acha_o_card_pelo_valor_de_um_campo(self):
        origem = self.campo("Origem", Tipo.LISTA, ["Indicação", "Indicação do site"])
        contrato = self.campo("Contrato")
        servicos.salvar_valores(self.card, {origem: self.opcao(origem, "Indicação"), contrato: "CT-2027/15"}, self.ana)
        titulo = f"#{self.card.numero} {self.card.titulo}"
        self.assertEqual(self.achados(self.ana, "indicacao"), [(titulo, "Origem: Indicação")])
        self.assertEqual(self.achados(self.ana, "ct-2027"), [(titulo, "Contrato: CT-2027/15")])

    def test_nem_o_fluxo_privado_nem_o_desligado_nem_o_que_o_card_deixou(self):
        contrato = self.campo("Contrato")
        servicos.salvar_valores(self.card, {contrato: "CT-2027"}, self.ana)
        bia = membro(self.organizacao, "bia.busca@example.com")
        self.assertEqual(len(self.achados(bia, "ct-2027")), 1)
        type(self.comercial).objects.filter(pk=self.comercial.pk).update(privado=True)
        self.assertEqual(self.achados(bia, "ct-2027"), [])
        trabalho.escolher_modulos_do_fluxo(self.comercial, ["campos"])
        self.assertEqual(self.achados(self.ana, "ct-2027"), [])
        trabalho.escolher_modulos_do_fluxo(self.comercial, [])
        self.assertEqual(len(self.achados(self.ana, "ct-2027")), 1)
        self.card.vinculos.filter(fluxo=self.comercial).delete()
        self.assertEqual(self.achados(self.ana, "ct-2027"), [])


class SomaNasColunasTestes(Base):
    def setUp(self):
        super().setUp()
        self.valor = self.campo("Proposta", Tipo.NUMERO, somar=True)
        self.proposta = self.comercial.colunas.order_by("ordem")[1]
        self.client.force_login(self.ana)
        self.quadro = reverse("trabalho:quadro", args=[self.slug, self.comercial.pk])

    def novo(self, titulo, coluna, numero, **valores):
        card = trabalho.criar_card(self.organizacao, titulo, self.ana, coluna=coluna)
        trabalho.editar_card(card, self.ana, **valores)
        servicos.salvar_valores(card, {self.valor: Decimal(numero)}, self.ana)
        return card

    def somas(self, consulta=""):
        """{column: what its total says} on the board."""
        colunas = self.client.get(self.quadro + consulta).context["colunas"]
        return {coluna.nome: [(d.rotulo, d.texto) for d in coluna.resumo] for coluna in colunas if coluna.resumo}

    def test_soma_os_cards_da_coluna_que_a_pessoa_ve(self):
        self.assertEqual(self.somas(), {})
        self.novo("Um", self.entrada, "1000")
        dois = self.novo("Dois", self.entrada, "250.50", lider=self.ana)
        self.novo("Três", self.proposta, "90")
        self.novo("Segredo", self.proposta, "10000", secreto=True)
        # the same card in another flow does not count twice
        outro = fluxo(self.organizacao, self.ana, "Produção")
        trabalho.vincular_card(dois, outro.colunas.first(), self.ana)
        self.assertEqual(self.somas(), {"Entrada": [("Proposta", "1.250,50")], "Proposta": [("Proposta", "10.090")]})
        self.assertContains(self.client.get(self.quadro), "data-com-resumos")
        # what the filters leave out does not count, and a tag does not make a card count twice
        tags = [trabalho.criar_tag(self.organizacao, nome) for nome in ("Site", "Novo")]
        trabalho.editar_card(dois, self.ana, tags=tags)
        self.assertEqual(self.somas("?lider=eu"), {"Entrada": [("Proposta", "250,50")]})
        self.assertEqual(self.somas(f"?tag={tags[0].pk}"), {"Entrada": [("Proposta", "250,50")]})
        self.assertEqual(self.somas("?q=um"), {"Entrada": [("Proposta", "1.000")]})
        self.client.force_login(self.bia)
        self.assertEqual(self.somas()["Proposta"], [("Proposta", "90")])

    def test_soma_tambem_os_cards_que_nao_cabem_na_tela(self):
        self.novo("Um", self.entrada, "1")
        self.novo("Dois", self.entrada, "2")
        with mock.patch("trabalho.views.CARDS_POR_COLUNA", 1):
            self.assertEqual(self.somas(), {"Entrada": [("Proposta", "3")]})

    def test_desligado_no_fluxo_nao_soma(self):
        self.novo("Um", self.entrada, "1")
        trabalho.escolher_modulos_do_fluxo(self.comercial, ["campos"])
        self.assertEqual(self.somas(), {})

    def test_so_campo_de_numero_e_vai_no_modelo(self):
        novo = reverse("campos:novo", args=[self.slug, self.comercial.pk])
        dados = {"nome": "Origem", "tipo": "texto", "ordem": "2", "somar": "on", "opcoes-TOTAL_FORMS": "0", "opcoes-INITIAL_FORMS": "0"}
        self.assertContains(self.client.post(novo, dados), "Só dá para somar um campo de número.")
        self.assertRedirects(
            self.client.post(novo, dados | {"nome": "Custo", "tipo": "numero"}), reverse("campos:fluxo", args=[self.slug, self.comercial.pk])
        )
        self.assertContains(self.client.get(reverse("campos:fluxo", args=[self.slug, self.comercial.pk])), "Somado nas colunas", count=2)
        outro = fluxo(self.organizacao, self.ana, "Outro")
        servicos.importar_fluxo(outro, servicos.exportar_fluxo(self.comercial))
        self.assertEqual(list(outro.campos.filter(somar=True).values_list("nome", flat=True)), ["Proposta", "Custo"])
        servicos.importar_fluxo(outro, {"campos": [{"nome": "Texto", "tipo": "texto", "somar": True}]})
        self.assertFalse(outro.campos.get(nome="Texto").somar)
