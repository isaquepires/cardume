from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from trabalho import servicos, sinais
from trabalho.models import Card, Coluna, Evento, Tag, Tarefa, Vinculo

from .fabrica import fluxo, membro, organizacao_com_admin


class FluxoTestes(TestCase):
    def test_colunas_recebem_tipo_pela_posicao(self):
        organizacao, ana = organizacao_com_admin()
        quadro = fluxo(organizacao, ana, colunas=["Entrada", "Fazendo", "Revisão", "Pronto"])
        tipos = list(quadro.colunas.values_list("nome", "tipo"))
        self.assertEqual(
            tipos,
            [
                ("Entrada", Coluna.Tipo.ENTRADA),
                ("Fazendo", Coluna.Tipo.ANDAMENTO),
                ("Revisão", Coluna.Tipo.ANDAMENTO),
                ("Pronto", Coluna.Tipo.FINALIZADO),
            ],
        )

    def test_fluxo_privado_inclui_quem_criou(self):
        organizacao, ana = organizacao_com_admin()
        quadro = fluxo(organizacao, ana, privado=True)
        self.assertEqual(list(quadro.membros.all()), [ana])

    def test_sem_colunas_e_recusado(self):
        organizacao, ana = organizacao_com_admin()
        with self.assertRaises(ValidationError):
            servicos.criar_fluxo(organizacao, "Vazio", ana, colunas=["  ", ""])

    def test_colunas_padrao(self):
        organizacao, ana = organizacao_com_admin()
        quadro = servicos.criar_fluxo(organizacao, "Padrão", ana)
        self.assertEqual(list(quadro.colunas.values_list("nome", flat=True)), servicos.colunas_padrao())


class CardTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.quadro = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.quadro.colunas.all()

    def test_numeros_sao_sequenciais_por_organizacao(self):
        primeiro = servicos.criar_card(self.organizacao, "Site novo", self.ana)
        segundo = servicos.criar_card(self.organizacao, "Campanha", self.ana)
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        de_outra = servicos.criar_card(outra, "Card de outra", beto)
        self.assertEqual((primeiro.numero, segundo.numero, de_outra.numero), (1, 2, 1))

    def test_titulo_vazio_e_recusado(self):
        with self.assertRaises(ValidationError):
            servicos.criar_card(self.organizacao, "   ", self.ana)

    def test_criar_na_coluna_vincula_e_registra(self):
        card = servicos.criar_card(self.organizacao, "Site novo", self.ana, coluna=self.entrada)
        vinculo = card.vinculos.get()
        self.assertEqual(vinculo.coluna, self.entrada)
        self.assertEqual(
            list(card.eventos.order_by("id").values_list("tipo", flat=True)),
            [Evento.Tipo.CRIADO, Evento.Tipo.VINCULADO],
        )

    def test_card_filho_registra_no_pai(self):
        pai = servicos.criar_card(self.organizacao, "Projeto", self.ana)
        filho = servicos.criar_card(self.organizacao, "Etapa 1", self.ana, card_pai=pai)
        self.assertEqual(filho.card_pai, pai)
        evento = pai.eventos.get(tipo=Evento.Tipo.CARD_FILHO)
        self.assertEqual(evento.dados["numero"], filho.numero)

    def test_um_card_em_varios_fluxos(self):
        financeiro = fluxo(self.organizacao, self.ana, nome="Financeiro", colunas=["A faturar", "Faturado"])
        card = servicos.criar_card(self.organizacao, "Cliente X", self.ana, coluna=self.entrada)
        servicos.vincular_card(card, financeiro.colunas.first(), self.ana)
        self.assertEqual(set(card.vinculos.values_list("fluxo__nome", flat=True)), {"Comercial", "Financeiro"})

    def test_nao_entra_duas_vezes_no_mesmo_fluxo(self):
        card = servicos.criar_card(self.organizacao, "Cliente X", self.ana, coluna=self.entrada)
        with self.assertRaises(ValidationError):
            servicos.vincular_card(card, self.proposta, self.ana)

    def test_nao_vincula_a_fluxo_de_outra_organizacao(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        alheio = fluxo(outra, beto)
        card = servicos.criar_card(self.organizacao, "Cliente X", self.ana)
        with self.assertRaises(ValidationError):
            servicos.vincular_card(card, alheio.colunas.first(), self.ana)

    def test_editar_registra_campos_alterados(self):
        bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        tag = servicos.criar_tag(self.organizacao, "Urgente", Tag.Cor.VERMELHO)
        card = servicos.criar_card(self.organizacao, "Site", self.ana)
        alterados = servicos.editar_card(
            card, self.ana, titulo="Site novo", lider=bia, equipe=[self.ana, bia], tags=[tag], secreto=False
        )
        self.assertEqual(alterados, ["titulo", "lider", "equipe", "tags"])
        evento = card.eventos.get(tipo=Evento.Tipo.EDITADO)
        self.assertEqual(evento.dados["campos"], ["titulo", "lider", "equipe", "tags"])
        self.assertEqual(evento.campos_editados, ["título", "líder", "equipe", "tags"])
        self.assertEqual(servicos.editar_card(card, self.ana, titulo="Site novo"), [])

    def test_editar_recusa_quem_nao_e_da_organizacao(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        card = servicos.criar_card(self.organizacao, "Site", self.ana)
        with self.assertRaises(ValidationError):
            servicos.editar_card(card, self.ana, lider=beto)
        tag_alheia = servicos.criar_tag(outra, "Dela")
        with self.assertRaises(ValidationError):
            servicos.editar_card(card, self.ana, tags=[tag_alheia])
        with self.assertRaises(TypeError):
            servicos.editar_card(card, self.ana, numero=99)
        with self.assertRaises(ValidationError):
            servicos.editar_card(card, self.ana, titulo=" ")

    def test_status_finalizado_e_reaberto(self):
        card = servicos.criar_card(self.organizacao, "Site", self.ana)
        self.assertTrue(servicos.alterar_status(card, Card.Status.FINALIZADO, self.ana))
        self.assertIsNotNone(card.finalizado_em)
        self.assertFalse(servicos.alterar_status(card, Card.Status.FINALIZADO, self.ana))
        servicos.alterar_status(card, Card.Status.ATIVO, self.ana)
        self.assertIsNone(card.finalizado_em)
        evento = card.eventos.filter(tipo=Evento.Tipo.STATUS).first()
        self.assertEqual((evento.status_de, evento.status_para), ("finalizado", "ativo"))
        with self.assertRaises(ValidationError):
            servicos.alterar_status(card, "sumido", self.ana)

    def test_comentario_vazio_e_recusado(self):
        card = servicos.criar_card(self.organizacao, "Site", self.ana)
        with self.assertRaises(ValidationError):
            servicos.comentar(card, self.ana, "  ")
        evento = servicos.comentar(card, self.ana, " Combinado com o cliente. ")
        self.assertEqual(evento.texto, "Combinado com o cliente.")

    def test_atrasado(self):
        card = servicos.criar_card(self.organizacao, "Site", self.ana)
        card.prazo = timezone.localdate() - timedelta(days=1)
        self.assertTrue(card.atrasado)
        card.status = Card.Status.FINALIZADO
        self.assertFalse(card.atrasado)


class MoverTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.quadro = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, self.fechado = self.quadro.colunas.all()
        self.a, self.b, self.c = (
            servicos.criar_card(self.organizacao, titulo, self.ana, coluna=self.entrada) for titulo in "ABC"
        )

    def ordem(self, coluna):
        return list(Vinculo.objects.filter(coluna=coluna).order_by("posicao", "id").values_list("card__titulo", flat=True))

    def vinculo(self, card):
        return card.vinculos.get()

    def test_reordena_na_mesma_coluna(self):
        mudou = servicos.mover_card(self.vinculo(self.c), self.entrada, self.ana, antes_de=self.vinculo(self.a).pk)
        self.assertFalse(mudou)
        self.assertEqual(self.ordem(self.entrada), ["C", "A", "B"])
        self.assertFalse(self.c.eventos.filter(tipo=Evento.Tipo.MOVIDO).exists())

    def test_sem_vizinho_vai_para_o_fim(self):
        servicos.mover_card(self.vinculo(self.a), self.entrada, self.ana)
        self.assertEqual(self.ordem(self.entrada), ["B", "C", "A"])

    def test_antes_de_qualquer_vizinho_a_ordem_e_a_pedida(self):
        # two cards added at the same time share a position: the id says which comes first
        Vinculo.objects.filter(coluna=self.entrada).update(posicao=3)
        ordem = ["A", "B", "C"]
        cards = {"A": self.a, "B": self.b, "C": self.c}
        for passo in range(60):  # enough to use up the room between two cards, more than once
            movido = "ABC"[passo % 3]
            vizinho = "ABC"[(passo * 2 + 1) % 3] if passo % 3 != 1 else "A"
            servicos.mover_card(self.vinculo(cards[movido]), self.entrada, self.ana, antes_de=self.vinculo(cards[vizinho]).pk)
            ordem.remove(movido)
            ordem.insert(ordem.index(vizinho) if vizinho in ordem else len(ordem), movido)
            self.assertEqual(self.ordem(self.entrada), ordem, passo)

    def test_mover_nao_mexe_nos_outros_cards_da_coluna(self):
        cards = servicos.criar_cards_em_lote(
            self.organizacao, [servicos.CardNovo(f"Card {n}", coluna=self.fechado) for n in range(30)], self.ana, "veio."
        )
        primeiro, segundo = self.vinculo(cards[0]), self.vinculo(cards[1])
        servicos.mover_card(self.vinculo(self.a), self.fechado, self.ana, antes_de=segundo.pk)  # opens the gap

        def posicoes():
            meus = [self.vinculo(card).pk for card in (self.a, self.b, self.c)]
            return dict(Vinculo.objects.filter(coluna=self.fechado).exclude(pk__in=meus).values_list("pk", "posicao"))

        antes = posicoes()
        servicos.mover_card(self.vinculo(self.b), self.fechado, self.ana, antes_de=segundo.pk)
        servicos.mover_card(self.vinculo(self.c), self.fechado, self.ana)
        self.assertEqual(posicoes(), antes)
        ordem = self.ordem(self.fechado)
        self.assertEqual((ordem[:4], ordem[-1]), (["Card 0", "A", "B", "Card 1"], "C"))
        self.assertLess(primeiro.posicao, self.vinculo(self.a).posicao)

    def test_muda_de_coluna_registra_e_avisa(self):
        recebidos = []

        def ouvir(sender, **dados):
            recebidos.append(dados)

        sinais.card_entrou_na_coluna.connect(ouvir)
        self.addCleanup(sinais.card_entrou_na_coluna.disconnect, ouvir)
        antes = self.vinculo(self.b).entrou_na_coluna_em
        with self.captureOnCommitCallbacks(execute=True):
            mudou = servicos.mover_card(self.vinculo(self.b), self.proposta, self.ana)
        self.assertTrue(mudou)
        self.assertEqual(self.ordem(self.entrada), ["A", "C"])
        self.assertEqual(self.ordem(self.proposta), ["B"])
        self.assertGreater(self.vinculo(self.b).entrou_na_coluna_em, antes)
        evento = self.b.eventos.get(tipo=Evento.Tipo.MOVIDO)
        self.assertEqual((evento.de_coluna, evento.para_coluna, evento.fluxo), (self.entrada, self.proposta, self.quadro))
        self.assertEqual(len(recebidos), 1)
        self.assertEqual(recebidos[0]["de_coluna"], self.entrada)

    def test_coluna_de_outro_fluxo_e_recusada(self):
        outro = fluxo(self.organizacao, self.ana, nome="Outro")
        with self.assertRaises(ValidationError):
            servicos.mover_card(self.vinculo(self.a), outro.colunas.first(), self.ana)

    def test_desvincular(self):
        recebidos = []
        sinais.card_saiu_do_fluxo.connect(lambda sender, **dados: recebidos.append(dados), weak=False, dispatch_uid="t")
        self.addCleanup(sinais.card_saiu_do_fluxo.disconnect, dispatch_uid="t")
        with self.captureOnCommitCallbacks(execute=True):
            servicos.desvincular_card(self.vinculo(self.a), self.ana)
        self.assertFalse(self.a.vinculos.exists())
        self.assertTrue(self.a.eventos.filter(tipo=Evento.Tipo.DESVINCULADO).exists())
        self.assertEqual(recebidos[0]["fluxo"], self.quadro)

    def test_tempo_estourado(self):
        vinculo = self.vinculo(self.a)
        self.assertFalse(vinculo.tempo_estourado)
        self.entrada.tempo_estimado_horas = 2
        self.entrada.save()
        vinculo.entrou_na_coluna_em = timezone.now() - timedelta(hours=3)
        vinculo.coluna = self.entrada
        self.assertTrue(vinculo.tempo_estourado)


class TarefaTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana)

    def test_ciclo_da_tarefa_no_card(self):
        tarefa = servicos.criar_tarefa(
            self.organizacao, "Briefing", self.ana, card=self.card, responsavel=self.ana, prioridade=Tarefa.Prioridade.ALTA
        )
        self.assertTrue(servicos.concluir_tarefa(tarefa, self.ana))
        self.assertFalse(servicos.concluir_tarefa(tarefa, self.ana))
        self.assertTrue(tarefa.concluida)
        self.assertTrue(servicos.reabrir_tarefa(tarefa, self.ana))
        self.assertFalse(servicos.reabrir_tarefa(tarefa, self.ana))
        tipos = list(self.card.eventos.order_by("id").values_list("tipo", flat=True))
        self.assertEqual(
            tipos[-3:], [Evento.Tipo.TAREFA_CRIADA, Evento.Tipo.TAREFA_CONCLUIDA, Evento.Tipo.TAREFA_REABERTA]
        )

    def test_tarefa_solta_nao_gera_evento(self):
        tarefa = servicos.criar_tarefa(self.organizacao, "Ligar para o fornecedor", self.ana)
        servicos.concluir_tarefa(tarefa, self.ana)
        servicos.reabrir_tarefa(tarefa, self.ana)
        self.assertEqual(tarefa.prioridade, Tarefa.Prioridade.NORMAL)
        self.assertFalse(self.card.eventos.filter(tipo__startswith="tarefa").exists())

    def test_validacoes(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        with self.assertRaises(ValidationError):
            servicos.criar_tarefa(self.organizacao, " ", self.ana)
        with self.assertRaises(ValidationError):
            servicos.criar_tarefa(self.organizacao, "X", self.ana, responsavel=beto)
        tarefa = servicos.criar_tarefa(self.organizacao, "X", self.ana, prazo=timezone.localdate() - timedelta(days=2))
        self.assertTrue(tarefa.atrasada)


class TagTestes(TestCase):
    def test_nome_repetido_reaproveita_a_tag(self):
        organizacao, _ = organizacao_com_admin()
        primeira = servicos.criar_tag(organizacao, "Urgente", Tag.Cor.VERMELHO)
        self.assertEqual(servicos.criar_tag(organizacao, "urgente"), primeira)
        with self.assertRaises(ValidationError):
            servicos.criar_tag(organizacao, " ")


class FluxoComColunasDescritasTestes(TestCase):
    def test_colunas_com_tipo_limite_e_horas(self):
        organizacao, ana = organizacao_com_admin()
        novo = servicos.criar_fluxo(
            organizacao,
            "Suporte",
            ana,
            colunas=[{"nome": " Novos ", "tempo_estimado_horas": 4}, {"nome": "Fila", "tipo": "entrada", "limite_wip": 3}, "Feito", {"nome": " "}],
        )
        colunas = list(novo.colunas.order_by("ordem").values_list("nome", "tipo", "limite_wip", "tempo_estimado_horas"))
        self.assertEqual(colunas, [("Novos", "entrada", None, 4), ("Fila", "entrada", 3, None), ("Feito", "finalizado", None, None)])
        with self.assertRaisesMessage(ValidationError, "Tipo de coluna inválido."):
            servicos.criar_fluxo(organizacao, "Errado", ana, colunas=[{"nome": "A", "tipo": "outro"}])


class ModulosDoFluxoTestes(TestCase):
    def test_desligar_modulos_num_fluxo(self):
        from django.urls import reverse

        from modulos import registro

        organizacao, ana = organizacao_com_admin()
        quadro = fluxo(organizacao, ana)
        servicos.escolher_modulos_do_fluxo(quadro, ["sinalizacao", "campos", "campos"], por=ana)
        quadro.refresh_from_db()
        self.assertEqual(quadro.modulos_desligados, ["campos", "sinalizacao"])
        self.assertEqual(registro.fluxos_com_o_modulo_desligado("campos", {quadro.pk}), {quadro.pk})
        self.assertFalse(registro.ligado_no_fluxo(quadro, "campos"))
        linhas = organizacao.auditoria.filter(acao="fluxo_configurado")
        self.assertEqual(linhas.count(), 1)
        servicos.escolher_modulos_do_fluxo(quadro, ["campos", "sinalizacao"], por=ana)
        self.assertEqual(linhas.count(), 1, "nothing changed, nothing logged")
        self.client.force_login(ana)
        auditoria = self.client.get(reverse("auditoria", args=[organizacao.slug]))
        self.assertContains(auditoria, "módulos do fluxo")

        configuracao = reverse("trabalho:configurar_fluxo", args=[organizacao.slug, quadro.pk])
        por_fluxo = [modulo for modulo in registro.ligados(organizacao) if modulo.por_fluxo]
        pagina = self.client.get(configuracao)
        if por_fluxo:
            self.assertContains(pagina, "Módulos neste fluxo")
            resposta = self.client.post(configuracao, {"secao": "modulos", "modulos": [m.codigo for m in por_fluxo]}, follow=True)
            self.assertContains(resposta, "Módulos do fluxo salvos.")
            quadro.refresh_from_db()
            self.assertEqual(quadro.modulos_desligados, [])
        else:
            self.assertNotContains(pagina, "Módulos neste fluxo")
