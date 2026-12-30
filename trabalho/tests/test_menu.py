"""The side menu: the flows in it, their categories, colors and favorites, and what the card faces show of people."""

from django.test import TestCase
from django.urls import reverse

from organizacoes import auditoria
from organizacoes.models import Membro
from trabalho import capas, consultas, menu, servicos
from trabalho.models import Cor, Fluxo

from .fabrica import membro, membro_de, organizacao_com_admin


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organizacao, cls.ana = organizacao_com_admin()
        cls.bia = membro(cls.organizacao, "bia@example.com", nome="Bia Lima")
        cls.vendas = servicos.criar_fluxo(cls.organizacao, "Vendas", cls.ana, categoria="Clientes")
        cls.contas = servicos.criar_fluxo(cls.organizacao, "Contas", cls.ana, categoria="Financeiro", privado=True)
        cls.ideias = servicos.criar_fluxo(cls.organizacao, "Ideias", cls.ana)
        cls.agua = servicos.criar_fluxo(cls.organizacao, "Água", cls.ana, categoria="Água e luz")

    def setUp(self):
        self.client.force_login(self.ana)

    def url(self, nome, *args):
        return reverse(f"trabalho:{nome}", args=[self.organizacao.slug, *args])

    def grupos(self, usuario=None):
        achados = menu.grupos_de_fluxos(membro_de(self.organizacao, usuario or self.ana))
        return [(grupo.titulo, [fluxo.nome for fluxo in grupo.fluxos]) for grupo in achados]


class GruposDeFluxosTestes(Base):
    def test_por_categoria_em_ordem_e_sem_categoria_no_fim(self):
        self.assertEqual(
            self.grupos(),
            [("Água e luz", ["Água"]), ("Clientes", ["Vendas"]), ("Financeiro", ["Contas"]), ("Outros fluxos", ["Ideias"])],
        )

    def test_so_o_que_a_pessoa_ve(self):
        self.assertNotIn("Financeiro", dict(self.grupos(self.bia)))
        self.assertEqual(menu.categorias(membro_de(self.organizacao, self.bia)), ["Água e luz", "Clientes"])
        servicos.favoritar_fluxo(self.contas, self.bia)  # it was hers to see once
        self.assertNotIn("Favoritos", dict(self.grupos(self.bia)))

    def test_arquivado_sai_do_menu(self):
        Fluxo.objects.filter(pk=self.vendas.pk).update(arquivado=True)
        self.assertNotIn("Clientes", dict(self.grupos()))

    def test_sem_categorias_a_lista_nao_tem_titulos(self):
        Fluxo.objects.update(categoria="")
        self.assertEqual(self.grupos(self.bia), [("", ["Água", "Ideias", "Vendas"])])
        servicos.favoritar_fluxo(self.vendas, self.bia)
        self.assertEqual(self.grupos(self.bia), [("Favoritos", ["Vendas"]), ("Outros fluxos", ["Água", "Ideias"])])
        self.assertEqual(self.grupos()[0][0], "", "nobody else's menu changes")


class FavoritosTestes(Base):
    def test_marcar_e_tirar(self):
        endereco = self.url("favoritar_fluxo", self.vendas.pk)
        quadro = self.url("quadro", self.vendas.pk)
        self.assertContains(self.client.get(quadro), "Pôr nos favoritos")
        self.assertRedirects(self.client.post(endereco), quadro)
        self.assertEqual(self.grupos()[0], ("Favoritos", ["Vendas"]))
        self.assertNotIn("Clientes", dict(self.grupos()), "a favorite is in one place only")
        self.assertContains(self.client.get(quadro), "Tirar dos favoritos")
        resposta = self.client.post(endereco, {"voltar": self.url("fluxos")})
        self.assertRedirects(resposta, self.url("fluxos"))
        self.assertNotIn("Favoritos", dict(self.grupos()))

    def test_so_por_post_e_so_fluxos_que_a_pessoa_ve(self):
        self.assertEqual(self.client.get(self.url("favoritar_fluxo", self.vendas.pk)).status_code, 405)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.post(self.url("favoritar_fluxo", self.contas.pk)).status_code, 404)
        self.assertFalse(self.contas.favoritado_por.exists())

    def test_nao_volta_para_outro_site(self):
        resposta = self.client.post(self.url("favoritar_fluxo", self.vendas.pk), {"voltar": "https://exemplo.com/"})
        self.assertRedirects(resposta, self.url("quadro", self.vendas.pk))


class PaginaTestes(Base):
    def test_menu_mostra_os_fluxos_e_marca_o_da_pagina(self):
        pagina = self.client.get(self.url("quadro", self.vendas.pk))
        self.assertContains(pagina, f'<a href="{self.url("quadro", self.vendas.pk)}" aria-current="page"><span class="cor-do-fluxo')
        self.assertContains(pagina, "<summary>Financeiro</summary>")
        self.assertContains(pagina, "(privado)")
        self.assertContains(pagina, f'<a href="{self.url("fluxos")}" aria-current="true">')
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.url("painel")), "Contas")

    def test_lista_de_fluxos_fechada_continua_fechada(self):
        self.assertNotContains(self.client.get(self.url("painel")), "fluxos-recolhidos")
        self.client.cookies[menu.COOKIE] = "recolhido"
        pagina = self.client.get(self.url("painel"))
        self.assertContains(pagina, 'class="fluxos-recolhidos"')
        self.assertContains(pagina, 'aria-expanded="false"')

    def test_sem_organizacao_nao_ha_menu(self):
        self.assertNotContains(self.client.get(reverse("contas:conta")), "menu-lateral")

    def test_pagina_dos_fluxos_por_categoria(self):
        servicos.favoritar_fluxo(self.vendas, self.ana)
        pagina = self.client.get(self.url("fluxos"))
        titulos = [(grupo.titulo, [fluxo.nome for fluxo in grupo.fluxos]) for grupo in pagina.context["grupos"]]
        self.assertIn(("Clientes", ["Vendas"]), titulos, "here a favorite stays in its category")
        self.assertContains(pagina, 'aria-pressed="true"', count=1)


class CategoriaECorTestes(Base):
    def test_cores_se_revezam(self):
        self.assertEqual(
            [self.vendas.cor, self.contas.cor, self.ideias.cor, self.agua.cor], [Cor.AZUL, Cor.VERDE, Cor.LARANJA, Cor.ROXO]
        )
        self.assertEqual(servicos.proxima_cor(self.organizacao), Cor.ROSA)
        self.assertEqual(servicos.criar_fluxo(self.organizacao, "Outro", self.ana, cor=Cor.CINZA).cor, Cor.CINZA)

    def test_novo_fluxo_aproveita_a_categoria_que_ja_existe(self):
        pagina = self.client.get(self.url("novo_fluxo"))
        self.assertContains(pagina, '<option value="Financeiro"></option>', html=True)
        self.client.post(self.url("novo_fluxo"), {"nome": "Impostos", "categoria": "  financeiro ", "colunas": "A\nB"})
        self.assertEqual(Fluxo.objects.get(nome="Impostos").categoria, "Financeiro")

    def test_nao_conta_as_categorias_dos_fluxos_que_a_pessoa_nao_ve(self):
        self.client.force_login(self.bia)
        pagina = self.client.get(self.url("novo_fluxo"))
        self.assertContains(pagina, "Clientes")
        self.assertNotContains(pagina, "Financeiro")
        self.client.post(self.url("novo_fluxo"), {"nome": "Impostos", "categoria": "financeiro", "colunas": "A\nB"})
        self.assertEqual(Fluxo.objects.get(nome="Impostos").categoria, "financeiro")

    def test_configurar(self):
        endereco = self.url("configurar_fluxo", self.vendas.pk)
        colunas = self.client.get(endereco).context["colunas"]
        dados = {f"colunas-{nome}": valor for nome, valor in colunas.management_form.initial.items()}
        for n, coluna in enumerate(self.vendas.colunas.all()):
            campos = {"id": coluna.pk, "nome": coluna.nome, "tipo": coluna.tipo, "ordem": coluna.ordem}
            dados |= {f"colunas-{n}-{campo}": valor for campo, valor in campos.items()}
        dados["colunas-TOTAL_FORMS"] = 3  # without the blank line for a new column
        dados |= {"fluxo-nome": "Vendas", "fluxo-categoria": "Pós-venda", "fluxo-cor": "rosa"}
        self.assertRedirects(self.client.post(endereco, dados), self.url("quadro", self.vendas.pk))
        self.vendas.refresh_from_db()
        self.assertEqual((self.vendas.categoria, self.vendas.cor), ("Pós-venda", Cor.ROSA))
        registro = self.organizacao.auditoria.filter(acao="fluxo_configurado").latest("pk")
        self.assertIn("Mudou: categoria, cor", auditoria.detalhes(registro))


class PessoasNaCapaTestes(Base):
    def capa(self, card):
        links = consultas.vinculos_do_quadro(self.vendas, membro_de(self.organizacao, self.ana)).filter(card=card)
        [vinculo] = capas.preparar(self.organizacao, links, membro_de(self.organizacao, self.ana))
        return [pessoa.nome for pessoa in vinculo.pessoas], vinculo.outras_pessoas

    def test_lider_primeiro_e_as_que_sobram_contadas(self):
        card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=self.vendas.colunas.first())
        self.assertEqual(self.capa(card), ([], 0))
        gente = [membro(self.organizacao, f"p{n}@example.com", nome=f"Pessoa {n}") for n in range(5)]
        servicos.editar_card(card, self.ana, lider=self.bia, equipe=[self.bia, *gente[:4]])
        self.assertEqual(self.capa(card), (["Bia Lima", "Pessoa 0", "Pessoa 1", "Pessoa 2", "Pessoa 3"], 0))
        servicos.editar_card(card, self.ana, equipe=[self.bia, *gente], secreto=True)
        self.assertEqual(self.capa(card), (["Bia Lima", "Pessoa 0", "Pessoa 1", "Pessoa 2"], 2))
        quadro = self.client.get(self.url("quadro", self.vendas.pk))
        self.assertContains(quadro, 'aria-label="Líder: Bia Lima"')
        self.assertContains(quadro, 'title="Mais 2 pessoas na equipe"')
        self.assertContains(quadro, 'title="Card secreto"')

    def test_convidado_ve_os_seus_fluxos_no_menu(self):
        dora = membro(self.organizacao, "dora@example.com", Membro.Papel.CONVIDADO, nome="Dora")
        self.assertEqual(self.grupos(dora), [])
        self.vendas.membros.add(dora)
        self.assertEqual(self.grupos(dora), [("Clientes", ["Vendas"])])
        self.client.force_login(dora)
        self.assertNotContains(self.client.get(self.url("painel")), self.url("novo_fluxo"))
