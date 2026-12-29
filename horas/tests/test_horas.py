"""Time on cards: reading what people type, the entries and their corrections, the timer, the card panel, the
timesheet, the team page with its CSV, and who may do what."""

import csv
import io
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation

from horas import folha, servicos
from horas.models import Cronometro, Previsao, Registro
from horas.templatetags.horas import horas, relogio
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho.tests.fabrica import fluxo, ler_xlsx, membro, membro_de, organizacao_com_admin

DIA = timedelta(days=1)


class LerTempoTestes(TestCase):
    def test_formatos(self):
        for texto, minutos in (
            ("1h30", 90), ("1h 30min", 90), ("1h30m", 90), ("1:30", 90), ("2h", 120), ("2", 120), ("1,5", 90),
            ("1.5", 90), ("1,5h", 90), ("45min", 45), ("45 min", 45), ("45m", 45), ("2 horas", 120),
            ("30 minutos", 30), ("1 hour", 60), ("0:05", 5), ("24h", 1440),
        ):
            with self.subTest(texto=texto):
                self.assertEqual(servicos.ler_tempo(texto), minutos)

    def test_o_que_nao_vale(self):
        for texto, codigo in (
            ("três horas", "formato"), ("1h70", "formato"), ("", "formato"), ("0", "pouco"), ("0min", "pouco"),
            ("25h", "muito"), ("1500min", "muito"),
        ):
            with self.subTest(texto=texto), self.assertRaises(ValidationError) as erro:
                servicos.ler_tempo(texto)
            self.assertEqual(erro.exception.code, codigo)
        # the planned hours go further, up to their own limit
        self.assertEqual(servicos.ler_tempo("120h", maximo=servicos.MAXIMO_PREVISTO), 7200)
        with self.assertRaises(ValidationError) as erro:
            servicos.ler_tempo("9999:30", maximo=servicos.MAXIMO_PREVISTO)
        self.assertEqual(erro.exception.messages, ["Escreva até 9999 horas."])

    def test_mostrar(self):
        self.assertEqual(horas(45), "45min")
        self.assertEqual(horas(120), "2h")
        self.assertEqual(horas(150), "2h 30min")
        self.assertEqual(horas(None), "—")
        self.assertEqual(relogio(150), "2:30")
        self.assertEqual(relogio(5), "0:05")
        self.assertEqual(relogio(0), "")
        with translation.override("en"):
            self.assertEqual(horas(150), "2h 30m")


class HorasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.organizacao.estado_dos_modulos = {"horas": True}
        self.organizacao.save()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.caio = membro(self.organizacao, "caio@example.com", nome="Caio Prado")
        self.quadro = fluxo(self.organizacao, self.ana, nome="Produção", colunas=("Entrada", "Fazendo", "Feito"))
        self.entrada = self.quadro.colunas.order_by("ordem").first()
        self.site = trabalho.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)
        self.folheto = trabalho.criar_card(self.organizacao, "Folheto", self.ana, coluna=self.entrada)
        self.hoje = timezone.localdate()
        self.segunda = folha.segunda_de(self.hoje)
        self.pagina_do_card = reverse("trabalho:card", args=[self.slug, self.site.numero])
        self.horas_do_card = reverse("horas:card", args=[self.slug, self.site.numero])

    # Entries

    def test_registrar_corrigir_e_apagar(self):
        registro = servicos.registrar(self.site, self.bia, self.hoje, 90, "  Layout  ")
        self.assertEqual((registro.minutos, registro.descricao, registro.organizacao_id), (90, "Layout", self.organizacao.pk))
        with self.assertRaises(ValidationError):
            servicos.registrar(self.site, self.bia, self.hoje + DIA, 60)
        with self.assertRaises(ValidationError):
            servicos.registrar(self.site, self.bia, self.hoje, 0)

        # her own correction leaves no mark; someone else's does
        servicos.corrigir(registro, self.bia, self.hoje, 120, "Layout")
        self.assertIsNone(registro.corrigido_por)
        servicos.corrigir(registro, self.ana, self.hoje - DIA, 60, "Layout")
        registro.refresh_from_db()
        self.assertEqual((registro.minutos, registro.dia, registro.corrigido_por), (60, self.hoje - DIA, self.ana))
        servicos.apagar(registro)
        self.assertFalse(Registro.objects.exists())

    def test_corrigir_o_proprio(self):
        registro = servicos.registrar(self.site, self.bia, self.hoje, 45, "Fotos")
        self.client.force_login(self.bia)
        pagina = reverse("horas:registro", args=[self.slug, registro.pk])
        self.assertContains(self.client.get(pagina), 'value="45min"')
        resposta = self.client.post(pagina, {"dia": self.hoje.isoformat(), "tempo": "muito", "descricao": "Fotos"})
        self.assertContains(resposta, "Escreva o tempo como 1h30")
        resposta = self.client.post(pagina, {"dia": self.hoje.isoformat(), "tempo": "2h", "descricao": "Fotos"})
        self.assertRedirects(resposta, f"{reverse('horas:folha', args=[self.slug])}?semana={self.hoje.isoformat()}")
        registro.refresh_from_db()
        self.assertEqual((registro.minutos, registro.corrigido_por), (120, None))

    def test_quem_pode_corrigir(self):
        da_bia = servicos.registrar(self.site, self.bia, self.hoje, 60)
        self.assertTrue(servicos.pode_corrigir(membro_de(self.organizacao, self.bia), da_bia))
        self.assertFalse(servicos.pode_corrigir(membro_de(self.organizacao, self.caio), da_bia))
        self.assertTrue(servicos.pode_corrigir(membro_de(self.organizacao, self.ana), da_bia))

        self.client.force_login(self.caio)
        pagina = reverse("horas:registro", args=[self.slug, da_bia.pk])
        self.assertEqual(self.client.get(pagina).status_code, 403)
        self.assertEqual(self.client.post(pagina, {"acao": "apagar"}).status_code, 403)

        self.client.force_login(self.ana)
        resposta = self.client.post(pagina, {"dia": self.hoje.isoformat(), "tempo": "1h15", "descricao": "Revisão"})
        self.assertRedirects(resposta, f"{reverse('horas:folha', args=[self.slug])}?semana={self.hoje.isoformat()}&pessoa={self.bia.pk}")
        da_bia.refresh_from_db()
        self.assertEqual((da_bia.minutos, da_bia.corrigido_por), (75, self.ana))
        self.assertContains(self.client.get(pagina), "Corrigido por")
        self.client.post(pagina, {"acao": "apagar", "voltar": self.pagina_do_card})
        self.assertFalse(Registro.objects.exists())

    def test_previstas(self):
        self.client.force_login(self.ana)
        pagina = reverse("horas:previstas", args=[self.slug, self.site.numero])
        self.client.post(pagina, {"previstas": "10h"})
        self.assertEqual(Previsao.objects.get(card=self.site).minutos, 600)
        servicos.registrar(self.site, self.bia, self.hoje, 11 * 60)
        dados = folha.do_card(self.site, membro_de(self.organizacao, self.ana))
        self.assertTrue(dados.acima_do_previsto)
        self.assertEqual(dados.percentual, 100)
        self.assertContains(self.client.get(self.pagina_do_card), "acima do previsto")

        resposta = self.client.post(pagina, {"previstas": "muitas"}, follow=True)
        self.assertContains(resposta, "Escreva o tempo como 1h30")
        self.client.post(pagina, {"previstas": ""})
        self.assertFalse(Previsao.objects.exists())
        with self.assertRaises(ValidationError):
            servicos.prever(self.site, servicos.MAXIMO_PREVISTO + 1, self.ana)

        convidada = membro(self.organizacao, "dora@example.com", papel=Membro.Papel.CONVIDADO)
        self.client.force_login(convidada)
        self.assertEqual(self.client.post(pagina, {"previstas": "5h"}).status_code, 403)

    # The timer

    def test_cronometro(self):
        bia = membro_de(self.organizacao, self.bia)
        self.assertIsNone(servicos.iniciar(bia, self.site, "Layout"))
        inicio = timezone.now() - timedelta(minutes=40)
        Cronometro.objects.filter(membro=bia).update(inicio=inicio)
        # on the same card it goes on as it was
        self.assertIsNone(servicos.iniciar(bia, self.site))
        self.assertEqual(Cronometro.objects.get(membro=bia).inicio, inicio)

        # on another card the first one stops and records its time
        anterior = servicos.iniciar(bia, self.folheto)
        self.assertEqual((anterior.card, anterior.minutos, anterior.descricao, anterior.pessoa), (self.site, 40, "Layout", self.bia))
        self.assertEqual(Cronometro.objects.get(membro=bia).card, self.folheto)

        # under a minute: nothing; over a day: a day
        self.assertIsNone(servicos.parar(bia))
        self.assertIsNone(servicos.parar(bia))
        servicos.iniciar(bia, self.site)
        Cronometro.objects.filter(membro=bia).update(inicio=timezone.now() - timedelta(hours=30))
        registro = servicos.parar(bia)
        self.assertEqual((registro.minutos, registro.dia), (24 * 60, timezone.localdate(timezone.now() - timedelta(hours=30))))

        servicos.iniciar(bia, self.site)
        servicos.descartar(bia)
        self.assertFalse(Cronometro.objects.exists())
        self.assertEqual(Registro.objects.count(), 2)

    def test_cronometro_pelas_paginas(self):
        self.client.force_login(self.bia)
        iniciar = reverse("horas:iniciar", args=[self.slug, self.site.numero])
        cronometro = reverse("horas:cronometro", args=[self.slug])
        resposta = self.client.post(iniciar, {"descricao": "Layout", "voltar": self.pagina_do_card}, follow=True)
        self.assertContains(resposta, "Cronômetro ligado no card #1.")
        self.assertContains(resposta, "Parar e registrar")
        self.assertContains(self.client.get(reverse("trabalho:painel", args=[self.slug])), "Cronômetro ligado")
        self.assertContains(
            self.client.get(reverse("trabalho:card", args=[self.slug, self.folheto.numero])), "Seu cronômetro está ligado no card #1"
        )

        Cronometro.objects.update(inicio=timezone.now() - timedelta(minutes=25))
        resposta = self.client.post(
            reverse("horas:iniciar", args=[self.slug, self.folheto.numero]), {"voltar": self.pagina_do_card}, follow=True
        )
        self.assertContains(resposta, "Tempo registrado no card #1: 25min. O cronômetro agora conta no card #2.")

        Cronometro.objects.update(inicio=timezone.now() - timedelta(minutes=50))
        resposta = self.client.post(cronometro, {"acao": "parar", "voltar": self.pagina_do_card}, follow=True)
        self.assertContains(resposta, "Tempo registrado no card #2: 50min.")
        self.client.post(iniciar)
        Cronometro.objects.update(inicio=timezone.now() - timedelta(hours=26))
        resposta = self.client.post(cronometro, {"acao": "parar"}, follow=True)
        self.assertContains(resposta, "O cronômetro passou de 24 horas")
        self.assertContains(self.client.post(cronometro, {"acao": "parar"}, follow=True), "Seu cronômetro não estava ligado.")
        self.client.post(iniciar)
        self.assertContains(self.client.post(cronometro, {"acao": "parar"}, follow=True), "menos de um minuto")
        self.client.post(iniciar)
        self.assertContains(self.client.post(cronometro, {"acao": "descartar"}, follow=True), "Cronômetro descartado")
        self.assertEqual(self.client.get(cronometro).status_code, 405)

    # The card

    def test_painel_do_card(self):
        servicos.registrar(self.site, self.bia, self.hoje, 150, "Layout")
        servicos.registrar(self.site, self.caio, self.hoje - DIA, 60, "Textos")
        self.client.force_login(self.bia)
        resposta = self.client.get(self.pagina_do_card)
        self.assertContains(resposta, "<strong>3h 30min</strong>", html=True)
        self.assertContains(resposta, "Caio Prado")
        self.assertContains(resposta, "Ligar o cronômetro")
        # her own entry can be corrected, Caio's not
        self.assertContains(resposta, "Corrigir", count=1)

        resposta = self.client.post(
            self.horas_do_card, {"dia": self.hoje.isoformat(), "tempo": "45min", "descricao": "Fotos", "voltar": self.pagina_do_card}, follow=True
        )
        self.assertRedirects(resposta, self.pagina_do_card)
        self.assertContains(resposta, "Tempo registrado no card #1: 45min.")
        self.assertContains(resposta, "<strong>4h 15min</strong>", html=True)

        resposta = self.client.post(self.horas_do_card, {"dia": (self.hoje + DIA).isoformat(), "tempo": "1h70"})
        self.assertContains(resposta, "O dia não pode estar no futuro.")
        self.assertContains(resposta, "Escreva o tempo como 1h30, 45min ou 1,5.")
        self.assertEqual(Registro.objects.count(), 3)

        resposta = self.client.get(self.horas_do_card)
        self.assertContains(resposta, "4h 15min registradas")
        self.assertContains(resposta, "Textos")

    def test_quem_ve_e_onde(self):
        servicos.registrar(self.site, self.bia, self.hoje, 60)
        # a guest sees no hours, and may not record them
        convidada = membro(self.organizacao, "dora@example.com", papel=Membro.Papel.CONVIDADO)
        trabalho.editar_card(self.site, self.ana, equipe=[convidada])
        self.client.force_login(convidada)
        self.assertNotContains(self.client.get(self.pagina_do_card), "titulo-horas-do-card")
        self.assertEqual(self.client.get(self.horas_do_card).status_code, 403)
        self.assertEqual(self.client.get(reverse("horas:folha", args=[self.slug])).status_code, 403)
        self.assertNotContains(self.client.get(reverse("trabalho:painel", args=[self.slug])), "Suas horas")

        # turned off in the card's only flow: no panel, no pages, no link on the board
        self.client.force_login(self.ana)
        quadro = reverse("trabalho:quadro", args=[self.slug, self.quadro.pk])
        self.assertContains(self.client.get(quadro), reverse("horas:equipe", args=[self.slug]))
        self.quadro.modulos_desligados = ["horas"]
        self.quadro.save()
        self.assertNotContains(self.client.get(self.pagina_do_card), "titulo-horas-do-card")
        self.assertEqual(self.client.get(self.horas_do_card).status_code, 404)
        self.assertNotContains(self.client.get(quadro), reverse("horas:equipe", args=[self.slug]))
        # on in another of the card's flows, or with the card in no flow at all, time is recorded again
        outro = fluxo(self.organizacao, self.ana, nome="Comercial")
        trabalho.vincular_card(self.site, outro.colunas.first(), self.ana)
        self.assertContains(self.client.get(self.pagina_do_card), "titulo-horas-do-card")
        for vinculo in self.site.vinculos.all():
            trabalho.desvincular_card(vinculo, self.ana)
        self.assertEqual(self.client.get(self.horas_do_card).status_code, 200)

        # off in the organization, which is how it starts
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertNotContains(self.client.get(self.pagina_do_card), "titulo-horas-do-card")
        self.assertEqual(self.client.get(reverse("horas:folha", args=[self.slug])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("trabalho:painel", args=[self.slug])), "Suas horas")

    # The timesheet

    def test_folha(self):
        servicos.registrar(self.site, self.bia, self.segunda, 90, "Layout")
        servicos.registrar(self.site, self.bia, self.segunda, 30)
        servicos.registrar(self.folheto, self.bia, self.hoje, 60)
        servicos.registrar(self.site, self.bia, self.segunda - DIA, 240)  # the week before
        servicos.registrar(self.site, self.caio, self.hoje, 60)
        semana = folha.semana(membro_de(self.organizacao, self.bia), self.bia.pk, self.segunda)
        self.assertEqual([linha.card for linha in semana.linhas], [self.site, self.folheto])
        self.assertEqual(semana.linhas[0].por_dia[0], 120)
        self.assertEqual(semana.total, 180)
        self.assertEqual(semana.por_dia[(self.hoje - self.segunda).days], 60 + (120 if self.hoje == self.segunda else 0))

        self.client.force_login(self.bia)
        pagina = reverse("horas:folha", args=[self.slug])
        resposta = self.client.get(pagina)
        self.assertContains(resposta, "<h1>Folha de horas</h1>", html=True)
        self.assertContains(resposta, "3h na semana")
        self.assertContains(resposta, "2:00")
        # without "horas.gerenciar", someone else's week is not hers to see
        self.assertNotContains(self.client.get(f"{pagina}?pessoa={self.caio.pk}"), "Caio Prado")
        resposta = self.client.get(f"{pagina}?semana={(self.segunda - DIA).isoformat()}")
        self.assertContains(resposta, "4h na semana")
        # no weeks ahead of this one
        self.assertContains(self.client.get(f"{pagina}?semana={(self.hoje + 30 * DIA).isoformat()}"), "3h na semana")
        self.assertContains(self.client.get(f"{pagina}?semana=2026-13-45"), "3h na semana")

        self.client.force_login(self.ana)
        resposta = self.client.get(f"{pagina}?pessoa={self.caio.pk}")
        self.assertContains(resposta, "Folha de horas: Caio Prado")
        self.assertContains(resposta, "1h na semana")

    def test_perfis_personalizados(self):
        servicos.registrar(self.site, self.bia, self.hoje, 60, "Layout")
        servicos.registrar(self.site, self.caio, self.hoje, 30, "Textos")
        # records their own hours without seeing anyone else's
        so_registra = organizacoes.criar_perfil(self.organizacao, "Só registra", ["fluxos.ver_publicos", "horas.registrar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.caio), f"perfil:{so_registra.pk}")
        self.client.force_login(self.caio)
        resposta = self.client.get(self.pagina_do_card)
        self.assertContains(resposta, "<strong>30min</strong>", html=True)
        self.assertNotContains(resposta, "Layout")
        # sees the hours, records none
        so_ve = organizacoes.criar_perfil(self.organizacao, "Só vê", ["fluxos.ver_publicos", "horas.ver"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.caio), f"perfil:{so_ve.pk}")
        self.assertContains(self.client.get(self.horas_do_card), "Layout")
        self.assertEqual(self.client.post(self.horas_do_card, {"dia": self.hoje.isoformat(), "tempo": "1h"}).status_code, 403)
        # manages hours without seeing every card: the ones out of sight come together, with no title
        secreto = trabalho.criar_card(self.organizacao, "Projeto secreto", self.ana, coluna=self.entrada)
        trabalho.editar_card(secreto, self.ana, secreto=True)
        servicos.registrar(secreto, self.bia, self.hoje, 45)
        gerente = organizacoes.criar_perfil(self.organizacao, "Gerente", ["fluxos.ver_publicos", "horas.gerenciar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.caio), f"perfil:{gerente.pk}")
        dados = folha.equipe(membro_de(self.organizacao, self.caio), self.hoje, self.hoje)
        self.assertEqual([(linha.card, linha.minutos) for linha in dados.por_card], [(self.site, 90), (None, 45)])
        resposta = self.client.get(reverse("horas:equipe", args=[self.slug]))
        self.assertContains(resposta, "Cards que você não vê")
        self.assertNotContains(resposta, "Projeto secreto")

    def test_cards_que_a_pessoa_nao_ve(self):
        secreto = trabalho.criar_card(self.organizacao, "Projeto secreto", self.ana, coluna=self.entrada)
        trabalho.editar_card(secreto, self.ana, secreto=True, equipe=[self.caio])
        servicos.registrar(secreto, self.caio, self.hoje, 60)
        servicos.registrar(self.site, self.caio, self.hoje, 30)
        trabalho.editar_card(secreto, self.ana, equipe=[])
        # Caio left the card's team: his hour stays in his week, without the card's title
        semana = folha.semana(membro_de(self.organizacao, self.caio), self.caio.pk, self.segunda)
        self.assertEqual([linha.card for linha in semana.linhas], [self.site, None])
        self.assertEqual(semana.total, 90)
        self.client.force_login(self.caio)
        resposta = self.client.get(reverse("horas:folha", args=[self.slug]))
        self.assertContains(resposta, "Cards que você não vê")
        self.assertNotContains(resposta, "Projeto secreto")

    def test_painel(self):
        servicos.registrar(self.site, self.bia, self.hoje, 90)
        servicos.registrar(self.site, self.bia, self.hoje - 8 * DIA, 30)  # an earlier week
        self.client.force_login(self.bia)
        resposta = self.client.get(reverse("trabalho:painel", args=[self.slug]))
        self.assertContains(resposta, "Suas horas")
        self.assertContains(resposta, "<dd>1h 30min</dd>", html=True, count=2)
        self.assertContains(resposta, reverse("horas:folha", args=[self.slug]))

    # The team

    def test_equipe(self):
        servicos.registrar(self.site, self.bia, self.hoje, 120)
        servicos.registrar(self.site, self.caio, self.hoje, 60)
        servicos.registrar(self.folheto, self.bia, self.hoje, 30)
        servicos.registrar(self.folheto, self.bia, self.hoje - 400 * DIA, 30)  # long before
        servicos.prever(self.site, 150, self.ana)
        dados = folha.equipe(membro_de(self.organizacao, self.ana), self.hoje - 7 * DIA, self.hoje)
        self.assertEqual(dados.total, 210)
        self.assertEqual([(linha.card, linha.minutos, linha.pessoas) for linha in dados.por_card], [(self.site, 180, 2), (self.folheto, 30, 1)])
        self.assertTrue(dados.por_card[0].acima_do_previsto)
        self.assertEqual(dados.por_card[1].total, 60)
        self.assertEqual([(pessoa, minutos, cards) for pessoa, minutos, cards in dados.por_pessoa], [(self.bia, 150, 2), (self.caio, 60, 1)])

        # a flow counts the cards that were ever in it, even after they left
        outro = fluxo(self.organizacao, self.ana, nome="Comercial")
        trabalho.vincular_card(self.folheto, outro.colunas.first(), self.ana)
        trabalho.desvincular_card(self.folheto.vinculos.get(fluxo=outro), self.ana)
        dados = folha.equipe(membro_de(self.organizacao, self.ana), self.hoje - 7 * DIA, self.hoje, fluxo=outro)
        self.assertEqual([linha.card for linha in dados.por_card], [self.folheto])
        dados = folha.equipe(membro_de(self.organizacao, self.ana), self.hoje - 7 * DIA, self.hoje, pessoa_id=self.caio.pk)
        self.assertEqual(dados.total, 60)

        pagina = reverse("horas:equipe", args=[self.slug])
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(pagina).status_code, 403)
        self.assertNotContains(self.client.get(reverse("horas:folha", args=[self.slug])), pagina)
        self.client.force_login(self.ana)
        resposta = self.client.get(pagina)
        self.assertContains(resposta, "<dd>3h 30min</dd>", html=True)
        self.assertContains(resposta, "acima")
        resposta = self.client.get(f"{pagina}?fluxo={outro.pk}&periodo=semana")
        self.assertContains(resposta, "Horas da equipe: Comercial")
        self.assertContains(resposta, "<dd>30min</dd>", html=True)
        resposta = self.client.get(f"{pagina}?de={(self.hoje - 500 * DIA).isoformat()}&ate={self.hoje.isoformat()}")
        self.assertContains(resposta, "<dd>4h</dd>", html=True)
        # a range the wrong way round, or too long, falls back to this month
        for consulta in (f"de={self.hoje.isoformat()}&ate={(self.hoje - DIA).isoformat()}", "de=2020-01-01&ate=2026-12-31", "periodo=mes_passado"):
            with self.subTest(consulta=consulta):
                self.assertEqual(self.client.get(f"{pagina}?{consulta}").status_code, 200)

    def linhas(self, resposta):
        texto = resposta.content.decode()
        self.assertTrue(texto.startswith("﻿"))
        separador = ";" if texto.count(";") > texto.count(",") else ","
        return separador, list(csv.reader(io.StringIO(texto[1:]), delimiter=separador))

    def test_planilha(self):
        servicos.registrar(self.site, self.bia, self.hoje, 90, "Layout")
        registro = servicos.registrar(self.folheto, self.caio, self.hoje, 45)
        servicos.corrigir(registro, self.ana, self.hoje, 40, "")
        self.client.force_login(self.ana)
        planilha = reverse("horas:planilha", args=[self.slug])
        resposta = self.client.get(f"{planilha}?periodo=semana")
        self.assertIn("attachment;", resposta["Content-Disposition"])
        separador, linhas = self.linhas(resposta)
        self.assertEqual(separador, ";")
        self.assertEqual(linhas[0], ["Dia", "Pessoa", "Número", "Card", "Horas", "Minutos", "O que foi feito", "Corrigido por"])
        self.assertIn([self.hoje.strftime("%d/%m/%Y"), "Bia Lima", "1", "Site da padaria", "1,50", "90", "Layout", ""], linhas)
        self.assertIn("Ana", [linha[-1] for linha in linhas if linha[1] == "Caio Prado"][0])

        self.client.cookies["django_language"] = "en"
        separador, linhas = self.linhas(self.client.get(f"{planilha}?periodo=semana&pessoa={self.bia.pk}"))
        self.assertEqual(separador, ",")
        self.assertEqual(linhas[0][4], "Hours")
        self.assertEqual(linhas[1][4], "1.50")
        self.assertEqual(len(linhas), 2)

        resposta = self.client.get(reverse("horas:planilha_excel", args=[self.slug]), {"periodo": "semana"})
        self.assertTrue(resposta["Content-Disposition"].endswith('.xlsx"'))
        cabecalho, *corpo = ler_xlsx(resposta.content)
        self.assertEqual(cabecalho[:2], ["Day", "Person"])
        self.assertIn(["%d" % (self.hoje - date(1899, 12, 30)).days, "Bia Lima", "1", "Site da padaria", "1.50", "90", "Layout"], corpo)

        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(planilha).status_code, 403)

    # Personal data

    def test_dados_pessoais(self):
        servicos.registrar(self.site, self.bia, self.hoje, 90, "Layout")
        servicos.iniciar(membro_de(self.organizacao, self.bia), self.folheto, "Textos")
        dados = servicos.dados_pessoais(self.bia, [self.organizacao.pk])
        self.assertEqual(dados["registros"], [{"organizacao": self.slug, "card": 1, "dia": self.hoje.isoformat(), "minutos": 90, "descricao": "Layout"}])
        self.assertEqual(dados["cronometros"][0]["card"], 2)
        # when the account goes, the hours stay with the card
        self.bia.delete()
        self.assertIsNone(Registro.objects.get().pessoa)
        self.assertFalse(Cronometro.objects.exists())
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.horas_do_card), "Alguém que saiu")


class CopiarEApagarCardTestes(TestCase):
    def test_copia_leva_as_horas_previstas_e_apagar_avisa(self):
        organizacao, ana = organizacao_com_admin()
        organizacao.estado_dos_modulos = {"horas": True}
        organizacao.save()
        card = trabalho.criar_card(organizacao, "Site", ana, coluna=fluxo(organizacao, ana).colunas.first())
        servicos.prever(card, 600, ana)
        servicos.registrar(card, ana, timezone.localdate(), 90)
        copia = trabalho.duplicar_card(card, membro_de(organizacao, ana), "Outro site")
        self.assertEqual((copia.horas_previstas.minutos, copia.registros_de_horas.count()), (600, 0))
        self.client.force_login(ana)
        pagina = self.client.get(reverse("trabalho:apagar_card", args=[organizacao.slug, card.numero]))
        self.assertContains(pagina, "1 registro de horas")
