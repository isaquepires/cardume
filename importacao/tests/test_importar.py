"""The whole way of an import: the file, the check, the cards and undoing it."""

from datetime import date, timedelta
from unittest import skipUnless

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation

from contas import servicos as contas
from importacao import servicos
from importacao.models import Importacao
from importacao.plano import MAXIMO_DE_COLUNAS_NOVAS, mostrar, planejar
from organizacoes.models import Membro, RegistroDeAuditoria
from trabalho import servicos as trabalho
from trabalho.models import Card, Fluxo
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

from .arquivos import quadro_do_trello

PLANILHA = """Projeto,Etapa,Responsável,Entrega,Etiquetas,Orçamento
Site da padaria,Proposta,Bia Lima,04/03/2026,"Urgente, Web",R$ 1.500
Folheto,Aprovação,caio@example.net,quando der,,200
Logo,Fechado,bia@example.com,25/03/2026,web,
,Entrada,,,,
"""


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana)
        self.inicio = reverse("importacao:inicio", args=[self.slug])
        self.client.force_login(self.ana)

    def enviar(self, conteudo=PLANILHA, nome="projetos.csv", **dados):
        conteudo = conteudo.encode() if isinstance(conteudo, str) else conteudo
        return self.client.post(self.inicio, {"arquivo": SimpleUploadedFile(nome, conteudo), **dados})

    def rascunho(self, *args, **kwargs):
        resposta = self.enviar(*args, **kwargs)
        self.assertEqual(resposta.status_code, 302, getattr(resposta, "context", None) and resposta.context["form"].errors)
        self.url = resposta.url
        return Importacao.objects.latest("pk")

    def plano(self, importacao, usuario=None):
        importacao.refresh_from_db()
        return planejar(importacao, membro_de(self.organizacao, usuario or self.ana))

    def importar(self, **dados):
        return self.client.post(self.url, {"acao": "importar", **dados}, follow=True)


class PlanilhaTestes(Base):
    def test_para_um_fluxo_que_ja_existe(self):
        importacao = self.rascunho(fluxo=self.quadro.pk)
        self.assertEqual(importacao.escolhas["destinos"], ["titulo", "coluna", "lider", "prazo", "tags", ""])
        plano = self.plano(importacao)
        self.assertEqual((len(plano.linhas), plano.sem_titulo, plano.de_fora), (3, [5], ["Orçamento"]))
        self.assertEqual([(etapa.nome, etapa.quantos) for etapa in plano.etapas], [("Aprovação", 1)])
        self.assertEqual(plano.tags_novas, ["Urgente", "Web"])
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "Importar 3 cards")
        self.assertContains(pagina, "quando der")
        self.assertFalse(Card.objects.exists())

        # the stage the flow does not have goes to the column the person says; the check comes again before importing
        proposta = self.quadro.colunas.get(nome="Proposta")
        etapa = {"etapa": "aprovacao", "coluna-da-etapa": proposta.pk}
        self.assertContains(self.importar(**etapa), "As escolhas mudaram")
        self.assertFalse(Card.objects.exists())
        self.assertContains(self.importar(**etapa), "3 cards importados.")

        site, folheto, logo = Card.objects.order_by("numero")
        self.assertEqual((site.lider, site.prazo), (self.bia, date(2026, 3, 4)))
        self.assertEqual(sorted(site.tags.values_list("nome", flat=True)), ["Urgente", "Web"])
        self.assertEqual(list(logo.tags.values_list("nome", flat=True)), ["Web"])
        colunas = [card.vinculos.get().coluna.nome for card in (site, folheto, logo)]
        self.assertEqual(colunas, ["Proposta", "Proposta", "Fechado"])
        self.assertEqual((folheto.lider, folheto.prazo), (None, None))
        self.assertEqual(folheto.descricao, "Responsável: caio@example.net\nEntrega: quando der")
        importacao.refresh_from_db()
        self.assertEqual((importacao.situacao, importacao.total, importacao.tabela), ("feita", 3, None))
        registro = RegistroDeAuditoria.objects.get(acao="importacao_feita")
        self.assertEqual(registro.dados["cards"], 3)
        self.assertContains(self.client.get(reverse("trabalho:card", args=[self.slug, 1])), "importou o card de projetos.csv.")

        # the draft is gone: importing again does nothing
        self.importar()
        self.assertEqual(Card.objects.count(), 3)

    def test_para_um_fluxo_novo_com_as_etapas_do_arquivo(self):
        conteudo = "Task,Status\nA,Done\nB,In progress\nC,To do\nD,Review\nE,done\nF,\n"
        self.rascunho(conteudo, "meu_quadro.csv", privado="on")
        self.assertContains(self.importar(), "6 cards importados.")
        novo = Fluxo.objects.latest("pk")
        self.assertEqual((novo.nome, novo.privado), ("meu quadro", True))
        self.assertEqual(
            list(novo.colunas.order_by("ordem").values_list("nome", "tipo")),
            [("To do", "entrada"), ("In progress", "andamento"), ("Review", "andamento"), ("Done", "finalizado")],
        )
        self.assertEqual(Card.objects.get(titulo="F").vinculos.get().coluna.nome, "To do")

    def test_sem_etapas_o_fluxo_novo_tem_as_colunas_de_sempre(self):
        self.rascunho("Nome,Concluído\nA,sim\nB,não\nC,\n", nome="a.csv", **{})
        self.importar()
        novo = Fluxo.objects.latest("pk")
        self.assertEqual([c.nome for c in novo.colunas.order_by("ordem")], trabalho.colunas_padrao())
        self.assertEqual(list(Card.objects.order_by("numero").values_list("status", flat=True)), ["finalizado", "ativo", "ativo"])

    def test_o_que_espera_por_alguem_vem_aguardando(self):
        importacao = self.rascunho("Título,Status\nSite,Em espera\nLogo,Aberto\nCartaz,On hold\n", fluxo=self.quadro.pk)
        status = lambda: [linha.status for linha in self.plano(importacao).linhas]  # noqa: E731
        self.assertEqual(status(), ["aguardando", "ativo", "aguardando"])
        self.organizacao.recursos_desligados = ["aguardando"]
        self.organizacao.save()
        self.assertEqual(status(), ["ativo", "ativo", "ativo"])
        self.organizacao.recursos_desligados = []
        self.organizacao.save()
        self.importar()
        self.assertEqual(Card.objects.filter(status="aguardando", finalizado_em=None).count(), 2)

    def test_status_que_diz_a_etapa_vira_coluna(self):
        importacao = self.rascunho("Título,Status\nA,Ativo\nB,Cancelado\n")
        self.assertEqual(importacao.escolhas["destinos"][1], "status")
        importacao = self.rascunho("Título,Status\nA,Ativo\nB,Em revisão\n")
        self.assertEqual(importacao.escolhas["destinos"][1], "coluna")

    def test_o_titulo_e_adivinhado_ou_pedido(self):
        importacao = self.rascunho("Código,O que fazer\n1,Pintar\n2,Lixar\n")
        self.assertEqual(importacao.escolhas["destinos"], ["", "titulo"])
        importacao = self.rascunho("Código,Peso\n1,2\n3,4\n")
        self.assertContains(self.client.get(self.url), "Escolha a coluna do arquivo que tem o título")
        self.importar()
        self.assertFalse(Card.objects.exists())
        self.client.post(self.url, {"destino-0": "titulo", "destino-1": "titulo"})
        self.assertContains(self.client.get(self.url), "Mais de uma coluna do arquivo vai para “Título”")
        self.client.post(self.url, {"destino-0": "titulo", "destino-1": "anotar"})
        self.importar()
        self.assertEqual(list(Card.objects.values_list("titulo", "descricao").order_by("titulo")), [("1", "Peso: 2"), ("3", "Peso: 4")])

    def test_etapas_demais_nao_viram_colunas(self):
        linhas = "".join(f"Card {i},Etapa {i}\n" for i in range(MAXIMO_DE_COLUNAS_NOVAS + 1))
        for destino in ({}, {"fluxo": self.quadro.pk}):
            self.rascunho("Título,Etapa\n" + linhas, **destino)
            self.assertContains(self.client.get(self.url), "são muitos")
            self.importar()
        self.assertFalse(Card.objects.exists())

    def test_o_que_o_fluxo_ja_tem_fica_de_fora_se_a_pessoa_quiser(self):
        trabalho.criar_card(self.organizacao, "folheto", self.ana, coluna=self.quadro.colunas.first())
        importacao = self.rascunho(fluxo=self.quadro.pk)
        self.assertEqual(self.plano(importacao).repetidos, [3])
        self.client.post(self.url, {"com_repetidos": "1"})
        self.assertEqual(len(self.plano(importacao).linhas), 3)

    def test_a_ordem_das_datas_pode_ser_trocada(self):
        importacao = self.rascunho("Título,Prazo\nA,03/04/2026\n")
        self.assertEqual(self.plano(importacao).linhas[0].prazo, date(2026, 4, 3))
        self.assertContains(self.client.get(self.url), "Uma data como 03/04")
        self.client.post(self.url, {"ordem": "mdy"})
        self.assertEqual(self.plano(importacao).linhas[0].prazo, date(2026, 3, 4))

    def test_varias_pessoas_tarefas_e_titulo_comprido(self):
        titulo = "Um título " * 30
        conteudo = f'Título,Líder,Equipe,Checklist\n{titulo},"Ana Souza; Bia Lima","Bia Lima, Caio","[x] Feita\n[ ] Por fazer"\nB,,,"um; dois"\n'
        self.rascunho(conteudo)
        self.importar()
        card = Card.objects.get(numero=1)
        self.assertEqual((card.lider, list(card.equipe.all())), (self.ana, [self.bia]))
        self.assertEqual(len(card.titulo), 200)
        self.assertTrue(card.descricao.startswith(titulo.strip()))
        self.assertTrue(card.descricao.endswith("Equipe: Caio"))
        self.assertEqual([(t.titulo, t.concluida) for t in card.tarefas.order_by("pk")], [("Feita", True), ("Por fazer", False)])
        self.assertEqual(Card.objects.get(numero=2).tarefas.count(), 2)

    def test_a_lista_que_o_cardume_baixa_volta_igual(self):
        tag = trabalho.criar_tag(self.organizacao, "Urgente")
        card = trabalho.criar_card(self.organizacao, "Site", self.ana, coluna=self.quadro.colunas.get(nome="Proposta"))
        trabalho.editar_card(card, self.ana, lider=self.bia, prazo=date(2026, 3, 4), tags=[tag])
        for idioma in ("pt-br", "en"):
            for rota, nome in (("planilha_da_lista", "a.csv"), ("planilha_da_lista_excel", "a.xlsx")):
                with self.subTest(idioma=idioma, rota=rota), translation.override(idioma):
                    self.client.cookies["django_language"] = idioma
                    baixado = self.client.get(reverse(f"trabalho:{rota}", args=[self.slug, self.quadro.pk])).content
                    importacao = self.rascunho(baixado, nome)
                    (linha,) = self.plano(importacao).linhas
                    self.assertEqual((linha.titulo, linha.lider, linha.prazo, linha.tags), ("Site", self.bia, card.prazo, ["Urgente"]))
                    self.assertEqual((linha.coluna, linha.status, linha.tarefas), ("proposta", "ativo", []))

    def test_a_conferencia_atualiza_sem_recarregar(self):
        self.rascunho(fluxo=self.quadro.pk)
        resposta = self.client.post(self.url, {"destino-0": ""}, headers={"HX-Request": "true"})
        self.assertContains(resposta, "Escolha a coluna do arquivo que tem o título")
        self.assertEqual(self.client.post(self.url, {"destino-0": "titulo"}).status_code, 302)

    def test_as_celulas_aparecem_como_se_leem(self):
        for valor, esperado in {
            "2026-03-04": "04/03/2026",
            "2026-03-04T10:30:00": "04/03/2026 10:30",
            "2026-03-05T01:30:00.000Z": "04/03/2026 22:30",
            "2026-13-45": "2026-13-45",
            True: "Sim",
            1500.5: "1500,5",
            12: "12",
            None: "",
        }.items():
            with self.subTest(valor=valor):
                self.assertEqual(mostrar(valor), esperado)

    def test_arquivo_recusado(self):
        self.assertContains(self.enviar("", "a.csv"), "vazio")
        self.assertContains(self.enviar(b"%PDF-1.7", "a.pdf"), "Não deu para ler este arquivo")
        grande = SimpleUploadedFile("a.csv", b"x")
        grande.size = servicos.TAMANHO_MAXIMO + 1
        from importacao.forms import ArquivoForm

        form = ArquivoForm({}, {"arquivo": grande}, membro=membro_de(self.organizacao, self.ana))
        self.assertIn("tamanho máximo", str(form.errors["arquivo"]))


class TrelloTestes(Base):
    def test_o_quadro_vira_um_fluxo(self):
        self.rascunho(quadro_do_trello(), "quadro.json")
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "2 cards arquivados no Trello ficam de fora.")
        self.assertContains(self.importar(), "2 cards importados.")
        novo = Fluxo.objects.latest("pk")
        self.assertEqual(novo.nome, "Estúdio Norte")
        self.assertEqual(
            list(novo.colunas.order_by("ordem").values_list("nome", "tipo")),
            [("Ideias", "entrada"), ("Fazendo", "andamento"), ("Aprovação", "andamento"), ("Pronto", "finalizado")],
        )
        site = Card.objects.get(titulo="Site da padaria")
        self.assertEqual((site.prazo, list(site.equipe.all())), (date(2026, 3, 4), [self.bia]))
        self.assertIn("Membros: Caio Reis", site.descricao)
        self.assertEqual(sorted(site.tags.values_list("nome", flat=True)), ["Urgente", "Verde"])
        self.assertEqual(site.grupos_de_tarefas.get().nome, "Entrega")
        comentarios = list(site.eventos.filter(tipo="comentario").order_by("pk").values_list("texto", flat=True))
        self.assertEqual(comentarios, ["Bia Lima · 01/01/2025\nSegue o layout", "Caio Reis · 02/02/2025\nAprovado"])
        self.assertEqual(Card.objects.get(titulo="Logo").status, "finalizado")

    def test_os_arquivados_vem_finalizados_se_a_pessoa_quiser(self):
        self.rascunho(quadro_do_trello(), "quadro.json")
        self.client.post(self.url, {"com_arquivados": "1", "arquivados": "on"})
        self.assertContains(self.importar(com_arquivados="1", arquivados="on"), "4 cards importados.")
        antiga = Card.objects.get(titulo="Campanha antiga")
        self.assertEqual((antiga.status, antiga.vinculos.get().coluna.nome), ("finalizado", "Antigos"))


class AcessoTestes(Base):
    def dar(self, *permissoes, usuario=None):
        from organizacoes.servicos import criar_perfil

        perfil = criar_perfil(self.organizacao, f"Perfil {len(permissoes)}", permissoes, por=self.ana)
        Membro.objects.filter(organizacao=self.organizacao, usuario=usuario or self.bia).update(
            papel=Membro.Papel.PERSONALIZADO, perfil=perfil
        )

    def test_so_quem_pode_importar(self):
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(self.inicio).status_code, 403)
        self.dar("importacao.importar", "fluxos.ver_publicos")
        self.assertEqual(self.client.get(self.inicio).status_code, 403)
        self.dar("importacao.importar", "fluxos.ver_publicos", "cards.criar")
        self.assertEqual(self.client.get(self.inicio).status_code, 200)

    def test_o_perfil_limita_o_que_a_importacao_cria(self):
        secreto = fluxo(self.organizacao, self.ana, "Diretoria", privado=True)
        self.dar("importacao.importar", "fluxos.ver_publicos", "cards.criar")
        self.client.force_login(self.bia)
        # no new flows, nor flows they do not see
        self.assertEqual(self.enviar().status_code, 200)
        self.assertEqual(self.enviar(fluxo=secreto.pk).status_code, 200)
        self.assertFalse(Importacao.objects.exists())
        # nor new tags: they go into the description
        self.rascunho(fluxo=self.quadro.pk)
        self.importar()
        site = Card.objects.get(titulo="Site da padaria")
        self.assertFalse(site.tags.exists())
        self.assertEqual(site.descricao, "Etiquetas: Urgente\nEtiquetas: Web")

    def test_o_rascunho_e_so_de_quem_mandou(self):
        self.dar("importacao.importar", "fluxos.ver_publicos", "cards.criar")
        self.client.force_login(self.bia)
        importacao = self.rascunho(fluxo=self.quadro.pk)
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertNotContains(self.client.get(self.inicio), "projetos.csv")
        servicos.importar(importacao, membro_de(self.organizacao, self.bia))
        self.assertContains(self.client.get(self.inicio), "projetos.csv")
        self.assertContains(self.client.get(self.url), "Bia Lima importou 3 cards")

    def test_quem_perdeu_o_acesso_ao_fluxo_nao_importa(self):
        self.dar("importacao.importar", "fluxos.ver_publicos", "cards.criar")
        self.client.force_login(self.bia)
        self.rascunho(fluxo=self.quadro.pk)
        Fluxo.objects.update(privado=True)
        self.assertEqual(self.client.post(self.url, {"acao": "importar"}).status_code, 404)
        self.assertFalse(Card.objects.exists())

    def test_o_modulo_desligado_some(self):
        self.assertContains(self.client.get(reverse("trabalho:novo_fluxo", args=[self.slug])), self.inicio)
        self.assertContains(self.client.get(reverse("trabalho:configurar_fluxo", args=[self.slug, self.quadro.pk])), self.inicio)
        self.organizacao.estado_dos_modulos = {"importacao": False}
        self.organizacao.save()
        self.assertEqual(self.client.get(self.inicio).status_code, 404)
        self.assertNotContains(self.client.get(reverse("trabalho:novo_fluxo", args=[self.slug])), self.inicio)


class DepoisTestes(Base):
    def test_desfazer(self):
        self.rascunho(fluxo=self.quadro.pk)
        self.importar()
        usado = Card.objects.get(titulo="Folheto")
        trabalho.comentar(usado, self.ana, "Oi")
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "Desfazer e apagar 2 cards")
        self.assertContains(pagina, "1 card fica, porque alguém já o usou.")
        resposta = self.client.post(f"{self.url}desfazer/", follow=True)
        self.assertContains(resposta, "Importação desfeita: 2 cards apagados.")
        self.assertContains(resposta, f"#{usado.numero}")
        self.assertEqual(list(Card.objects.all()), [usado])
        self.assertEqual(RegistroDeAuditoria.objects.get(acao="importacao_desfeita").dados["cards"], 2)
        self.assertContains(self.client.post(f"{self.url}desfazer/", follow=True), "já foi desfeita")
        self.assertEqual(self.client.get(self.inicio).status_code, 200)

    def test_descartar(self):
        importacao = self.rascunho()
        self.client.post(f"{self.url}descartar/")
        self.assertFalse(Importacao.objects.filter(pk=importacao.pk).exists())

    def test_o_fluxo_apagado_no_meio_do_caminho(self):
        self.rascunho(fluxo=self.quadro.pk)
        self.quadro.delete()
        self.assertContains(self.client.get(self.url, follow=True), "Mande o arquivo de novo")

    def test_rascunhos_esquecidos_somem(self):
        velho, novo = self.rascunho(), self.rascunho()
        feita = self.rascunho()
        self.importar()
        antes = timezone.now() - servicos.VALIDADE_DO_RASCUNHO - timedelta(minutes=1)
        Importacao.objects.exclude(pk=novo.pk).update(criada_em=antes)
        servicos.limpar_rascunhos()
        self.assertEqual(set(Importacao.objects.all()), {novo, feita})
        self.assertNotIn(velho, Importacao.objects.all())

    def test_cada_pessoa_guarda_poucos_rascunhos(self):
        primeiro = self.rascunho()
        for _i in range(servicos.RASCUNHOS_POR_PESSOA):
            ultimo = self.rascunho()
        self.assertEqual(Importacao.objects.count(), servicos.RASCUNHOS_POR_PESSOA)
        self.assertFalse(Importacao.objects.filter(pk=primeiro.pk).exists())
        self.assertTrue(Importacao.objects.filter(pk=ultimo.pk).exists())

    def test_os_dados_da_pessoa(self):
        self.rascunho()
        dados = contas.exportar_dados(self.ana)
        self.assertIn("projetos.csv", str(dados))


@skipUnless(apps.is_installed("campos"), "custom fields are not installed")
class CamposTestes(Base):
    """The columns that go to another module's places."""

    def valores(self, titulo):
        Valor = apps.get_model("campos", "Valor")
        return {valor.campo.nome: valor.mostrar() for valor in Valor.objects.filter(card__titulo=titulo)}

    def test_uma_coluna_vira_um_campo_novo(self):
        importacao = self.rascunho(fluxo=self.quadro.pk)
        self.client.post(self.url, {"destino-5": "campos.novo"})
        self.importar()
        campo = apps.get_model("campos", "Campo").objects.get(fluxo=self.quadro)
        self.assertEqual((campo.nome, campo.tipo), ("Orçamento", "numero"))
        self.assertEqual(self.valores("Site da padaria"), {"Orçamento": "1.500"})
        self.assertEqual(self.valores("Logo"), {})
        importacao.refresh_from_db()
        self.assertIn("campos.Valor.card", importacao.tabelas)
        # what the import wrote does not count as use
        self.assertEqual(servicos.o_que_desfaz(importacao), (3, 0))

        # the next file finds the field by its name
        importacao = self.rascunho(fluxo=self.quadro.pk)
        self.assertEqual(importacao.escolhas["destinos"][5], f"campos.{campo.pk}")
        self.client.post(self.url, {"com_repetidos": "1"})
        campo.delete()
        self.assertEqual(self.plano(importacao).de_fora, ["Orçamento"])
