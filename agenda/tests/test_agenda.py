"""The calendar: events and their times, who sees them, the month page, the panels and the subscription address."""

from datetime import UTC, date, datetime, time, timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda import calendario, ics, servicos
from agenda.forms import CompromissoForm
from agenda.models import Assinatura, Compromisso
from agenda.templatetags.agenda import quando
from contas import servicos as contas
from contas.sinais import conta_retomada
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho.models import Evento
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin


def momento(dia, hora=0, minuto=0):
    return timezone.make_aware(datetime.combine(dia, time(hora, minuto)))


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.caio = membro(self.organizacao, "caio@example.com", nome="Caio Prado")
        self.comercial = fluxo(self.organizacao, self.ana)
        self.card = trabalho.criar_card(self.organizacao, "Padaria", self.ana, coluna=self.comercial.colunas.first())
        self.hoje = timezone.localdate()

    def compromisso(self, titulo="Reunião", dias=1, hora=10, por=None, **mais):
        inicio = momento(self.hoje + timedelta(days=dias), hora)
        dados = {"fim": inicio + timedelta(hours=1), **mais}
        return Compromisso.objects.create(
            organizacao=self.organizacao, titulo=titulo, inicio=inicio, criado_por=por or self.ana, **dados
        )

    def form(self, membro_da_org=None, **dados):
        base = {"titulo": "Reunião", "data": "2027-03-10", **dados}
        return CompromissoForm(base, membro=membro_da_org or membro_de(self.organizacao, self.ana))


class MarcosTestes(Base):
    def test_marco_de_entrega_no_calendario(self):
        trabalho.criar_tarefa(self.organizacao, "Avisar a gráfica", self.ana, card=self.card, prazo=self.hoje)
        trabalho.criar_tarefa(self.organizacao, "Layout aprovado", self.ana, card=self.card, prazo=self.hoje, marco=True)
        membro_da_ana = membro_de(self.organizacao, self.ana)
        itens = calendario.itens(membro_da_ana, self.hoje, self.hoje)[self.hoje]
        self.assertEqual([(item.titulo, item.marco) for item in itens], [("Layout aprovado", True), ("Avisar a gráfica", False)])
        self.client.force_login(self.ana)
        url = reverse("agenda:mes", args=[self.slug])
        self.assertContains(self.client.get(url), 'class="item-marco')
        self.organizacao.recursos_desligados = ["marcos"]
        self.organizacao.save()
        self.assertNotContains(self.client.get(url), "item-marco")


class HoraDasTarefasTestes(Base):
    def test_no_calendario_e_no_link(self):
        trabalho.criar_tarefa(
            self.organizacao, "Ligar", self.ana, card=self.card, responsavel=self.ana, prazo=self.hoje, hora=time(23, 50)
        )
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse("agenda:mes", args=[self.slug])), "<time>23:50</time>")
        self.client.get(reverse("agenda:assinar", args=[self.slug]))
        chave = Assinatura.objects.get(membro__usuario=self.ana).chave
        texto = self.client.get(reverse("agenda:ics", args=[self.slug, chave])).content.decode()
        comeco = momento(self.hoje, 23, 50).astimezone(UTC)
        self.assertIn(f"DTSTART:{comeco:%Y%m%dT%H%M%SZ}", texto)
        self.assertIn(f"DTEND:{comeco + timedelta(minutes=15):%Y%m%dT%H%M%SZ}", texto)


class FormularioTestes(Base):
    def test_card_apagado_nao_mostra_o_que_escondia(self):
        aberto, secreto = self.compromisso("Entrega", card=self.card), trabalho.criar_card(self.organizacao, "Demissão", self.ana)
        trabalho.editar_card(secreto, self.ana, secreto=True)
        escondido = self.compromisso("Conversa", card=secreto)
        for card in (self.card, secreto):
            trabalho.apagar_card(card, self.ana)
        aberto.refresh_from_db()
        escondido.refresh_from_db()
        self.assertEqual((aberto.card, aberto.privado, escondido.card, escondido.privado), (None, False, None, True))

    def test_horarios(self):
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.cleaned_data["dia_inteiro"])
        self.assertEqual(form.cleaned_data["fim"] - form.cleaned_data["inicio"], timedelta(days=1))
        form = self.form(data_fim="2027-03-12")
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["fim"], momento(date(2027, 3, 13)))
        form = self.form(hora_inicio="09:00")
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["fim"], momento(date(2027, 3, 10), 10))
        form = self.form(hora_inicio="22:00", hora_fim="02:00", data_fim="2027-03-11")
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["fim"], momento(date(2027, 3, 11), 2))
        self.assertIn("hora_fim", self.form(hora_inicio="10:00", hora_fim="09:00").errors)
        self.assertIn("hora_inicio", self.form(hora_fim="09:00").errors)
        self.assertIn("data_fim", self.form(data_fim="2027-03-01").errors)

    def test_card_e_valores_iniciais(self):
        secreto = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        escondido = trabalho.criar_card(self.organizacao, "Salários", self.ana, coluna=secreto.colunas.first())
        bia = membro_de(self.organizacao, self.bia)
        self.assertIn("card", self.form(bia, card=escondido.numero).errors)
        form = self.form(bia, card=self.card.numero, participantes=[self.bia.pk, self.caio.pk])
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["card"], self.card)
        varios_dias = self.compromisso(dias=2, hora=22, fim=momento(self.hoje + timedelta(days=3), 2), card=self.card)
        inicial = CompromissoForm.inicial(varios_dias)
        self.assertEqual((inicial["hora_inicio"], inicial["hora_fim"], inicial["card"]), (time(22), time(2), self.card.numero))
        self.assertEqual(inicial["data_fim"], self.hoje + timedelta(days=3))
        dia_todo = self.compromisso(dias=4, hora=0, fim=momento(self.hoje + timedelta(days=5)), dia_inteiro=True)
        inicial = CompromissoForm.inicial(dia_todo)
        self.assertEqual((inicial["hora_inicio"], inicial["data_fim"]), (None, None))

    def test_quando(self):
        dia = date(2027, 3, 10)
        reuniao = Compromisso(inicio=momento(dia, 10), fim=momento(dia, 11, 30))
        self.assertEqual(quando(reuniao), "Quarta-feira, 10/03/2027, das 10:00 às 11:30")
        viagem = Compromisso(inicio=momento(dia, 22), fim=momento(date(2027, 3, 11), 2))
        self.assertEqual(quando(viagem), "De Quarta-feira, 10/03/2027, às 22:00, a Quinta-feira, 11/03/2027, às 02:00")
        feriado = Compromisso(inicio=momento(dia), fim=momento(date(2027, 3, 11)), dia_inteiro=True)
        self.assertEqual(quando(feriado), "Quarta-feira, 10/03/2027, o dia todo")
        congresso = Compromisso(inicio=momento(dia), fim=momento(date(2027, 3, 13)), dia_inteiro=True)
        self.assertEqual(quando(congresso), "De Quarta-feira, 10/03/2027 a Sexta-feira, 12/03/2027, o dia todo")


class VisibilidadeTestes(Base):
    def test_quem_ve(self):
        aberto = self.compromisso("Equipe")
        privado = self.compromisso("Dentista", por=self.bia, privado=True)
        secreto = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        escondido = trabalho.criar_card(self.organizacao, "Salários", self.ana, coluna=secreto.colunas.first())
        do_card_secreto = self.compromisso("Folha", card=escondido)
        convidado = self.compromisso("Revisão", card=escondido)
        convidado.participantes.add(self.caio)

        def visiveis(usuario):
            return set(Compromisso.objects.visiveis_para(membro_de(self.organizacao, usuario)).values_list("titulo", flat=True))

        self.assertEqual(visiveis(self.bia), {"Equipe", "Dentista"})
        self.assertEqual(visiveis(self.caio), {"Equipe", "Revisão"})
        self.assertEqual(visiveis(self.ana), {"Equipe", "Dentista", "Folha", "Revisão"})
        self.assertEqual(str(aberto), "Equipe")
        self.assertTrue(privado.privado and do_card_secreto.card_id)


class PaginasTestes(Base):
    def test_mes(self):
        self.compromisso("Briefing", dias=0, hora=15)
        self.compromisso("Feira", dias=0, fim=momento(self.hoje + timedelta(days=2)), hora=0, dia_inteiro=True, por=self.bia)
        self.card.prazo = self.hoje
        self.card.save()
        trabalho.criar_tarefa(self.organizacao, "Mandar a proposta", self.ana, card=self.card, responsavel=self.bia, prazo=self.hoje)
        self.client.force_login(self.ana)
        url = reverse("agenda:mes", args=[self.slug])
        pagina = self.client.get(url)
        for trecho in ("Briefing", "Feira", f"#{self.card.numero}", "Mandar a proposta", "15:00"):
            self.assertContains(pagina, trecho)
        so_meus = self.client.get(url, {"meus": "1"})
        self.assertContains(so_meus, "Briefing")
        self.assertNotContains(so_meus, "Feira", msg_prefix="Bia's event, without Ana")
        self.assertNotContains(so_meus, "Mandar a proposta", msg_prefix="Bia's task")
        self.assertContains(self.client.get(url, {"mes": "2031-02"}), "2031")
        self.assertEqual(self.client.get(url, {"mes": "nada"}).status_code, 200)
        # the dashboard lists what has not ended yet: a morning clock keeps today's 15:00 event ahead
        with mock.patch("django.utils.timezone.now", return_value=momento(self.hoje, 9)):
            painel = self.client.get(reverse("trabalho:painel", args=[self.slug]))
        self.assertContains(painel, "Sua agenda")
        self.assertContains(painel, "Briefing")

    def test_criar_alterar_e_apagar(self):
        self.client.force_login(self.bia)
        novo = reverse("agenda:novo", args=[self.slug])
        pagina = self.client.get(novo, {"card": self.card.numero, "dia": "2027-03-10"})
        self.assertContains(pagina, 'value="2027-03-10"')
        dados = {"titulo": "Briefing", "data": "2027-03-10", "hora_inicio": "10:00", "card": self.card.numero, "participantes": [self.bia.pk, self.caio.pk]}
        resposta = self.client.post(novo, dados)
        briefing = Compromisso.objects.get()
        self.assertRedirects(resposta, reverse("agenda:compromisso", args=[self.slug, briefing.pk]))
        self.assertEqual((briefing.criado_por, briefing.card), (self.bia, self.card))
        self.assertEqual(set(briefing.participantes.all()), {self.bia, self.caio})
        self.assertTrue(self.card.eventos.filter(tipo=Evento.Tipo.EDITADO, dados__campos=["Agenda"]).exists())
        card_pagina = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(card_pagina, "Briefing")
        self.assertContains(card_pagina, "das 10:00 às 11:00")

        url = reverse("agenda:compromisso", args=[self.slug, briefing.pk])
        self.client.post(url, {**dados, "titulo": "Briefing com a padaria", "card": ""})
        briefing.refresh_from_db()
        self.assertEqual((briefing.titulo, briefing.card), ("Briefing com a padaria", None))
        self.assertEqual(self.card.eventos.filter(tipo=Evento.Tipo.EDITADO).count(), 2, "the card it left says so too")

        self.client.force_login(self.caio)
        self.assertContains(self.client.get(url), "Briefing com a padaria")
        self.assertNotContains(self.client.get(url), "Alterar o compromisso")
        self.assertEqual(self.client.post(url, {"acao": "apagar"}).status_code, 403)
        self.client.force_login(self.ana)
        resposta = self.client.post(url, {"acao": "apagar"}, follow=True)
        self.assertContains(resposta, "Compromisso Briefing com a padaria apagado.")
        self.assertFalse(Compromisso.objects.exists())

    def test_quem_pode(self):
        dora = membro(self.organizacao, "dora@example.com", papel=Membro.Papel.CONVIDADO)
        self.client.force_login(dora)
        self.assertEqual(self.client.get(reverse("agenda:mes", args=[self.slug])).status_code, 403)
        privado = self.compromisso("Dentista", por=self.ana, privado=True)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(reverse("agenda:compromisso", args=[self.slug, privado.pk])).status_code, 404)
        perfil = organizacoes.criar_perfil(self.organizacao, "Só vê", ["fluxos.ver_publicos", "agenda.ver"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.assertEqual(self.client.get(reverse("agenda:novo", args=[self.slug])).status_code, 403)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(reverse("agenda:mes", args=[self.slug])).status_code, 404)


class AssinaturaTestes(Base):
    def test_conta_retomada(self):
        """The account went to its email's owner: the address someone else may follow stops working."""
        for pessoa in (self.ana, self.bia):
            servicos.assinatura(membro_de(self.organizacao, pessoa))
        conta_retomada.send(sender=None, usuario=self.bia)
        self.assertEqual(Assinatura.objects.get().membro.usuario, self.ana)

    def test_link_e_calendario(self):
        reuniao = self.compromisso("Reunião, pauta; e \\ mais", dias=1, descricao="Linha 1\nLinha 2", local="Sala 2")
        reuniao.participantes.add(self.bia)
        self.compromisso("Feira", dias=3, hora=0, fim=momento(self.hoje + timedelta(days=5)), dia_inteiro=True)
        self.compromisso("Dentista", por=self.caio, privado=True)
        trabalho.criar_tarefa(self.organizacao, "Mandar a proposta", self.ana, card=self.card, responsavel=self.bia, prazo=self.hoje)
        self.client.force_login(self.bia)
        pagina = self.client.get(reverse("agenda:assinar", args=[self.slug]))
        chave = Assinatura.objects.get(membro__usuario=self.bia).chave
        self.assertContains(pagina, chave)
        self.assertContains(pagina, "webcal://")
        self.client.logout()

        endereco = reverse("agenda:ics", args=[self.slug, chave])
        resposta = self.client.get(endereco)
        self.assertEqual(resposta["Content-Type"], "text/calendar; charset=utf-8")
        texto = resposta.content.decode()
        self.assertIn("SUMMARY:Reunião\\, pauta\\; e \\\\ mais", texto)
        self.assertIn("DESCRIPTION:Linha 1\\nLinha 2", texto)
        self.assertIn("LOCATION:Sala 2", texto)
        dia_da_feira = (self.hoje + timedelta(days=3)).strftime("%Y%m%d")
        self.assertIn(f"DTSTART;VALUE=DATE:{dia_da_feira}", texto)
        self.assertIn("SUMMARY:Prazo: Mandar a proposta", texto)
        self.assertNotIn("Dentista", texto)
        self.assertTrue(texto.startswith("BEGIN:VCALENDAR\r\n") and texto.endswith("END:VCALENDAR\r\n"))

        self.client.force_login(self.bia)
        self.client.post(reverse("agenda:assinar", args=[self.slug]))
        self.assertEqual(self.client.get(endereco).status_code, 404, "the old address stops working")
        nova = Assinatura.objects.get(membro__usuario=self.bia).chave
        self.assertEqual(self.client.get(reverse("agenda:ics", args=["outra", nova])).status_code, 404)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(reverse("agenda:ics", args=[self.slug, nova])).status_code, 404)

    def test_linhas_dobradas(self):
        linha = "SUMMARY:" + "ação " * 30
        dobrada = ics._dobrar(linha)
        partes = dobrada.split("\r\n")
        self.assertTrue(all(len(parte.encode()) <= 75 for parte in partes))
        self.assertTrue(all(parte.startswith(" ") for parte in partes[1:]))
        self.assertEqual("".join(parte[1:] if indice else parte for indice, parte in enumerate(partes)), linha)


class DadosPessoaisTestes(Base):
    def test_exportacao(self):
        reuniao = self.compromisso("Reunião", card=self.card)
        reuniao.participantes.add(self.bia)
        self.compromisso("Outra")
        dados = contas.exportar_dados(self.bia)["modulos"]["agenda"]
        self.assertEqual([(item["titulo"], item["card"], item["criou"]) for item in dados], [("Reunião", self.card.numero, False)])
        servicos.trocar_chave(membro_de(self.organizacao, self.bia))
        self.assertEqual(Assinatura.objects.count(), 1)
