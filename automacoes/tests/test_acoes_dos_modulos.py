"""The actions the modules give the automations: custom fields, emails to the contacts and the client portal."""

from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone, translation

from automacoes import motor, resumo
from automacoes import servicos as automacoes
from automacoes.models import Automacao, Execucao
from campos import servicos as campos
from campos.models import Campo, Valor
from contatos import servicos as contatos
from contatos.models import Mensagem
from modulos.automacao import palavras, preencher
from organizacoes import servicos as organizacoes
from portal import servicos as portal
from portal.models import Novidade, Recado
from trabalho import servicos
from trabalho.models import Card, Evento
from trabalho.tests.fabrica import membro_de

from .test_automacoes import Base, Gatilho

Estado, Tipo = Execucao.Estado, Campo.Tipo


class ComModulos(Base):
    def setUp(self):
        super().setUp()
        self.nova = reverse("automacoes:nova", args=[self.slug, self.comercial.pk])

    def criar_campo(self, nome, tipo, opcoes=()):
        return campos.criar_campo(self.comercial, nome, tipo, opcoes)

    def dados(self, **mais):
        return {"nome": "Regra", "coluna": self.proposta.pk, "gatilho": Gatilho.ENTROU, "atraso": 0, "unidade": "minutos",
                "ativa": "on", **mais}

    def ligar(self, *codigos):
        self.organizacao.estado_dos_modulos = {**self.organizacao.estado_dos_modulos, **dict.fromkeys(codigos, True)}
        self.organizacao.save()

    def frases(self, regra):
        return resumo.acoes(regra, resumo.Nomes(self.organizacao))


class CamposTestes(ComModulos):
    def setUp(self):
        super().setUp()
        self.origem = self.criar_campo("Origem", Tipo.LISTA, ["Indicação", "Site"])
        self.servicos_ = self.criar_campo("Serviços", Tipo.VARIAS, ["Site", "Marca", "Vídeo"])
        self.valor = self.criar_campo("Valor", Tipo.NUMERO)
        self.retorno = self.criar_campo("Retorno", Tipo.DATA)
        self.assinado = self.criar_campo("Assinado", Tipo.SIM_NAO)
        self.gerente = self.criar_campo("Gerente", Tipo.PESSOA)
        self.nota_ = self.criar_campo("Nota", Tipo.TEXTO)

    def valores(self, card):
        return {valor.campo.nome: valor.mostrar() for valor in Valor.objects.filter(card=card)}

    def test_da_pagina_ao_card(self):
        self.client.force_login(self.bia)
        pagina = self.client.get(self.nova)
        self.assertContains(pagina, "preencher os campos deste fluxo")
        resposta = self.client.post(
            self.nova,
            self.dados(
                **{
                    f"campos-campo_{self.origem.pk}": self.origem.opcoes.first().pk,
                    f"campos-campo_{self.servicos_.pk}": [opcao.pk for opcao in self.servicos_.opcoes.all()[:2]],
                    f"campos-campo_{self.valor.pk}": "1.500,50",
                    f"campos-campo_{self.retorno.pk}": "3",
                    f"campos-campo_{self.assinado.pk}": "false",
                    f"campos-campo_{self.gerente.pk}": "lider",
                }
            ),
        )
        self.assertRedirects(resposta, reverse("automacoes:fluxo", args=[self.slug, self.comercial.pk]))
        regra = Automacao.objects.get()
        with translation.override("pt-br"):
            self.assertEqual(
                self.frases(regra),
                ["preencher Origem com Indicação", "preencher Serviços com Site, Marca", "preencher Valor com 1.500,50",
                 "preencher Retorno com 3 dias depois", "preencher Assinado com Não", "preencher Gerente com o líder do card"],
            )
        card = self.card()
        servicos.editar_card(card, self.ana, lider=self.bia)
        self.mover(card, self.proposta)
        self.assertEqual(motor.textos(self.ultima()), ["Preencheu: Origem, Serviços, Valor, Retorno, Assinado, Gerente."])
        with translation.override("pt-br"):
            volta = timezone.localdate() + timedelta(days=3)
            self.assertEqual(
                self.valores(card),
                {"Origem": "Indicação", "Serviços": "Site, Marca", "Valor": "1.500,50", "Retorno": f"{volta:%d/%m/%Y}",
                 "Assinado": "Não", "Gerente": "Bia Lima"},
            )
        edicao = Evento.objects.filter(card=card, tipo=Evento.Tipo.EDITADO, autor=None).get()
        self.assertEqual(edicao.dados["automacao"], "Regra")
        # the page comes back filled in, with only that group open
        pagina = self.client.get(reverse("automacoes:automacao", args=[self.slug, regra.pk]))
        self.assertEqual([str(g["titulo"]) for g in pagina.context["form"].grupos() if g["aberto"]], ["Campos personalizados"])
        self.assertContains(pagina, 'value="1500,50"')
        # again: the same values, nothing to change
        self.mover(card, self.entrada)
        self.mover(card, self.proposta)
        self.assertEqual(motor.textos(self.ultima()), ["Nada precisou mudar."])

    def test_o_que_foi_apagado_fica_de_fora(self):
        regra = self.regra(
            self.proposta,
            modulos={"campos": {"valores": {
                str(self.origem.pk): 999999, str(self.nota_.pk): "Ligar", "999999": "x", str(self.gerente.pk): "lider",
                str(self.valor.pk): "12.00",
            }}},
        )
        card = self.card()
        campos.salvar_valores(card, {self.gerente: self.ana}, self.ana)
        self.mover(card, self.proposta)
        self.assertEqual(
            motor.textos(self.ultima()),
            ["Preencheu: Valor, Nota.", "O card não tem líder para pôr em Gerente.",
             "Deixou de preencher o que já não existe: campo, opção ou pessoa."],
        )
        self.assertEqual(Valor.objects.get(card=card, campo=self.gerente).pessoa, self.ana)
        self.assertEqual(
            self.frases(regra),
            ["preencher Origem com (opção apagada)", "preencher Valor com 12", "preencher Gerente com o líder do card",
             "preencher Nota com “Ligar”", "preencher um campo que foi apagado"],
        )

    def test_vai_no_modelo_do_fluxo_pelos_nomes(self):
        self.regra(
            self.proposta,
            modulos={"campos": {"valores": {
                str(self.origem.pk): self.origem.opcoes.last().pk, str(self.retorno.pk): 2, str(self.gerente.pk): self.bia.pk,
                str(self.servicos_.pk): [self.servicos_.opcoes.first().pk], str(self.valor.pk): "10.00",
                str(self.assinado.pk): True, str(self.nota_.pk): "Olá",
            }}},
        )
        from modulos import registro

        dados = registro.exportar_fluxo(self.organizacao, self.comercial)
        # the fields come in before the rules that name them, whatever the order they were kept in
        dados = dict(sorted(dados.items()))
        novo = servicos.criar_fluxo(self.organizacao, "Outro", self.ana, colunas=["Um", "Dois", "Três"])
        registro.importar_fluxo(self.organizacao, novo, dados, self.ana)
        copia = Automacao.objects.get(coluna__fluxo=novo)
        self.assertEqual(
            self.frases(copia),
            ["preencher Origem com Site", "preencher Serviços com Site", "preencher Valor com 10", "preencher Retorno com 2 dias depois",
             "preencher Assinado com Sim", "preencher Nota com “Olá”"],
        )
        self.assertNotIn(str(self.origem.pk), copia.acoes["modulos"]["campos"]["valores"])

    def test_modulo_desligado_guarda_e_pula(self):
        regra = self.regra(
            self.proposta, adicionar_tag=self.vip.pk, modulos={"campos": {"valores": {str(self.nota_.pk): "Olá"}}}
        )
        servicos.escolher_modulos_do_fluxo(self.comercial, ["campos"])
        regra = Automacao.objects.get(pk=regra.pk)
        self.assertEqual(self.frases(regra), ["pôr a tag VIP", "algo de Campos personalizados, que está desligado"])
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual(
            motor.textos(self.ultima()), ["Pôs a tag VIP.", "Pulei um passo: Campos personalizados está desligado."]
        )
        self.client.force_login(self.bia)
        url = reverse("automacoes:automacao", args=[self.slug, regra.pk])
        self.assertContains(self.client.get(url), "algo de Campos personalizados, que está desligado")
        self.client.post(url, self.dados(nome="Outro nome"))
        regra.refresh_from_db()
        self.assertEqual((regra.nome, regra.acoes["modulos"]), ("Outro nome", {"campos": {"valores": {str(self.nota_.pk): "Olá"}}}))
        servicos.escolher_modulos_do_fluxo(self.comercial, [])

    def test_valor_que_nao_serve(self):
        self.client.force_login(self.bia)
        resposta = self.client.post(self.nova, self.dados(**{f"campos-campo_{self.valor.pk}": "muito"}))
        self.assertEqual(resposta.status_code, 200)
        [grupo] = [g for g in resposta.context["form"].grupos() if g["aberto"]]
        self.assertEqual(str(grupo["titulo"]), "Campos personalizados")
        self.assertNotContains(resposta, "Escolha pelo menos uma ação em Então.")
        self.assertFalse(Automacao.objects.exists())

    def test_o_que_vem_num_modelo_escrito_a_mao_e_conferido(self):
        from campos.automacao import acao

        itens = [("Valor", "abc"), ("Valor", "NaN"), ("Retorno", -1), ("Retorno", True), ("Assinado", "sim"), ("Gerente", self.bia.pk),
                 ("Origem", "Rádio"), ("Serviços", ["Rádio"]), ("Nota", ""), ("Nenhum", "x")]
        for campo, valor in itens:
            with self.subTest(campo=campo, valor=valor):
                self.assertEqual(acao.importar({"valores": [{"campo": campo, "valor": valor}]}, self.comercial), {})
        self.assertEqual(
            acao.importar({"valores": [{"campo": "valor", "valor": 7}]}, self.comercial), {"valores": {str(self.valor.pk): "7.00"}}
        )

    def test_fluxo_sem_campos_nao_mostra_o_grupo(self):
        Campo.objects.all().delete()
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.nova), "preencher os campos deste fluxo")


class PalavrasTestes(Base):
    def test_viram_o_que_o_card_tem(self):
        card = self.card("Site {fluxo}")
        servicos.editar_card(card, self.ana, prazo=date(2026, 3, 9), lider=self.bia)
        with translation.override("pt-br"):
            texto = preencher("{card} ({Número}) em {coluna}, {FLUXO}: {prazo}, {líder} {lider} {outra} {}", card, self.comercial)
            self.assertEqual(texto, f"Site {{fluxo}} (#{card.numero}) em Entrada, Comercial: 09/03/2026, Bia Lima Bia Lima {{outra}} {{}}")
            self.assertEqual(palavras(), "{card}, {número}, {fluxo}, {coluna}, {prazo}, {líder}")
        with translation.override("en"):
            self.assertEqual(palavras(), "{card}, {number}, {flow}, {column}, {due date}, {lead}")
            self.assertEqual(preencher("{number} {column} {lead}", card, self.comercial), f"#{card.numero} Entrada Bia Lima")
        self.assertEqual(preencher("[{prazo}]", self.card("Sem prazo"), self.comercial), "[]")


@override_settings(DEFAULT_FROM_EMAIL="Cardume <avisos@cardume.example>")
class EmailTestes(ComModulos):
    def setUp(self):
        super().setUp()
        self.marta = contatos.criar_contato(self.organizacao, {"nome": "Marta Lopes", "email": "marta@example.com"})
        self.sem_email = contatos.criar_contato(self.organizacao, {"nome": "Zeca"})
        self.acao = {"contatos": {"assunto": "Sobre {card}", "corpo": "Oi! {card} chegou em {coluna}."}}

    def card_com_contatos(self, *pessoas):
        card = self.card()
        for pessoa in pessoas or (self.marta, self.sem_email):
            contatos.vincular(card, pessoa, self.ana)
        return card

    def test_sai_pelo_trabalhador_em_nome_da_organizacao(self):
        self.regra(self.proposta, nome="Avisar", adicionar_tag=self.vip.pk, modulos=self.acao)
        card = self.card_com_contatos()
        servicos.editar_card(card, self.ana, lider=self.bia)
        self.mover(card, self.proposta)
        self.assertEqual((self.ultima().estado, len(mail.outbox)), (Estado.AGENDADA, 0))
        call_command("trabalhador", "--uma-vez")
        execucao = self.ultima()
        self.assertEqual(
            (execucao.estado, motor.textos(execucao)),
            (Estado.FEITA, ["Pôs a tag VIP.", "Mandou o e-mail “Sobre Site da padaria” a Marta Lopes."]),
        )
        [email] = [email for email in mail.outbox if email.subject.startswith("Sobre")]
        self.assertEqual(email.to, ["Marta Lopes <marta@example.com>"])
        self.assertEqual((email.bcc, email.reply_to), ([], ["bia@example.com"]))
        self.assertEqual(email.from_email, f"{self.organizacao.nome} <avisos@cardume.example>")
        self.assertEqual(email.body, f"Oi! Site da padaria chegou em Proposta.\n\n-- \n{self.organizacao.nome}\n")
        mensagem = Mensagem.objects.get()
        self.assertEqual((mensagem.enviada_por, mensagem.automacao), (None, "Avisar"))
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse("contatos:emails", args=[self.slug, card.numero])), "A automação Avisar")
        self.assertContains(
            self.client.get(reverse("trabalho:card", args=[self.slug, card.numero])), "enviou um e-mail aos contatos"
        )

    def test_sem_quem_receba_e_sem_quem_responda(self):
        self.regra(self.proposta, modulos=self.acao)
        card = self.card_com_contatos(self.sem_email)
        self.mover(card, self.proposta)
        motor.rodar_agendadas()
        self.assertEqual(motor.textos(self.ultima()), ["Não mandou o e-mail: nenhum contato do card tem e-mail."])
        outro = self.card_com_contatos(self.marta)
        self.mover(outro, self.proposta)
        motor.rodar_agendadas()
        self.assertEqual(mail.outbox[-1].reply_to, [])

    def test_uma_sequencia_continua_contada_no_trabalhador(self):
        # two rules that move the card back and forth, each with an email: the contact must not get twenty
        self.regra(self.entrada, nome="Vai", mover_para=self.proposta.pk, modulos=self.acao)
        self.regra(self.proposta, nome="Volta", mover_para=self.entrada.pk, modulos=self.acao)
        card = self.card()
        contatos.vincular(card, self.marta, self.ana)
        for _rodada in range(12):
            with self.captureOnCommitCallbacks(execute=True):
                motor.rodar_agendadas()
        self.assertEqual(len(mail.outbox), motor.PROFUNDIDADE_MAXIMA)
        self.assertEqual(
            motor.textos(self.ultima()), ["Parou aqui uma sequência de automações que disparam umas às outras."]
        )

    def test_com_espera_cada_vez_comeca_do_zero(self):
        self.regra(self.proposta, atraso=60, adicionar_tag=self.vip.pk)
        card = self.card()
        with motor._no_nivel(3):
            self.mover(card, self.proposta)
        self.assertEqual(self.ultima().profundidade, 1)

    def test_pela_pagina(self):
        self.client.force_login(self.bia)
        pagina = self.client.get(self.nova)
        self.assertContains(pagina, "{card}, {número}, {fluxo}, {coluna}, {prazo}, {líder}")
        self.assertContains(self.client.post(self.nova, self.dados(**{"contatos-assunto": "Oi"})), "Escreva a mensagem.")
        self.assertContains(self.client.post(self.nova, self.dados(**{"contatos-corpo": "Oi"})), "Escreva o assunto.")
        self.client.post(self.nova, self.dados(**{"contatos-assunto": "Olá", "contatos-corpo": "Tudo bem?"}))
        regra = Automacao.objects.get()
        self.assertEqual(regra.acoes["modulos"], {"contatos": {"assunto": "Olá", "corpo": "Tudo bem?"}})
        self.assertEqual(self.frases(regra), ["mandar aos contatos o e-mail “Olá”"])

        # who may not send emails sees what the rule does, and saving it changes nothing of that
        perfil = organizacoes.criar_perfil(
            self.organizacao, "Sem e-mail", ["fluxos.ver_publicos", "cards.editar", "automacoes.configurar"]
        )
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        url = reverse("automacoes:automacao", args=[self.slug, regra.pk])
        pagina = self.client.get(url)
        self.assertContains(pagina, "Esta automação também faz o que você não pode mudar aqui: mandar aos contatos o e-mail “Olá”.")
        self.assertNotContains(pagina, "contatos-assunto")
        self.client.post(url, self.dados(adicionar_tag=self.vip.pk, **{"contatos-assunto": "Golpe", "contatos-corpo": "Pague"}))
        regra.refresh_from_db()
        self.assertEqual((regra.acoes["modulos"]["contatos"]["assunto"], regra.acoes["adicionar_tag"]), ("Olá", self.vip.pk))

    def test_erro_do_servidor_de_email_desfaz_o_resto(self):
        self.regra(self.proposta, adicionar_tag=self.vip.pk, modulos=self.acao)
        card = self.card_com_contatos(self.marta)
        self.mover(card, self.proposta)
        with mock.patch("contatos.servicos.EmailMessage.send", side_effect=OSError):
            motor.rodar_agendadas()
        self.assertEqual(self.ultima().estado, Estado.ERRO)
        self.assertFalse(card.tags.exists())
        self.assertFalse(Mensagem.objects.exists())

    def test_no_modelo_do_fluxo(self):
        self.regra(self.proposta, modulos=self.acao)
        dados = automacoes.exportar_fluxo(self.comercial)
        novo = servicos.criar_fluxo(self.organizacao, "Outro", self.ana, colunas=["Um", "Dois", "Três"])
        automacoes.importar_fluxo(novo, dados, self.ana)
        self.assertEqual(Automacao.objects.get(coluna__fluxo=novo).acoes["modulos"], self.acao)
        dados["regras"][0]["acoes"]["modulos"] = {"contatos": {"assunto": "Só o assunto"}, "outro": {"x": 1}}
        vazio = servicos.criar_fluxo(self.organizacao, "Vazio", self.ana, colunas=["Um", "Dois", "Três"])
        automacoes.importar_fluxo(vazio, dados, self.ana)
        self.assertFalse(Automacao.objects.filter(coluna__fluxo=vazio).exists())


class PortalTestes(ComModulos):
    def setUp(self):
        super().setUp()
        self.ligar("portal")
        self.marta = contatos.criar_contato(self.organizacao, {"nome": "Marta Lopes", "email": "marta@example.com"})
        portal.dar_acesso(self.marta, self.ana)

    def test_escreve_a_quem_acompanha_o_card(self):
        self.client.force_login(self.bia)
        self.client.post(self.nova, self.dados(**{"portal-texto": "Seu pedido {número} está em {coluna}."}))
        regra = Automacao.objects.get()
        self.assertEqual(self.frases(regra), ["escrever no portal do cliente: “Seu pedido {número} está em {coluna}.”"])
        card = self.card()
        contatos.vincular(card, self.marta, self.ana)
        self.mover(card, self.proposta)
        self.assertEqual(motor.textos(self.ultima()), ["Não escreveu no portal do cliente: o card não está lá."])

        portal.publicar(card, self.ana, titulo="Seu site")
        Novidade.objects.all().delete()
        self.mover(card, self.entrada)
        self.mover(card, self.proposta)
        self.assertEqual(motor.textos(self.ultima()), ["Escreveu no portal do cliente."])
        recado = Recado.objects.get()
        self.assertEqual(
            (recado.texto, recado.da_equipe, recado.autor, recado.automacao),
            (f"Seu pedido #{card.numero} está em Proposta.", True, None, "Regra"),
        )
        self.assertEqual(Novidade.objects.get().recado, recado)
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse("portal:card", args=[self.slug, card.numero])), "A automação Regra")
        self.assertContains(self.client.get(reverse("trabalho:card", args=[self.slug, card.numero])), "A automação Regra")

    def test_no_modelo_do_fluxo(self):
        from portal.automacao import acao

        self.assertEqual(acao.exportar({"texto": "Oi"}, self.comercial), {"texto": "Oi"})
        self.assertEqual(acao.importar({"texto": "  Oi "}, self.comercial), {"texto": "Oi"})
        self.assertEqual(acao.importar({"texto": ""}, self.comercial), {})

    def test_desligado_nao_aparece(self):
        organizacoes.escolher_modulos(self.organizacao, ["automacoes"])
        self.client.force_login(self.ana)
        pagina = self.client.get(self.nova)
        self.assertEqual(pagina.context["form"].dos_modulos, {})


class ConferenciaTestes(ComModulos):
    def test_numero_guardado_como_texto(self):
        valor = self.criar_campo("Valor", Tipo.NUMERO)
        self.regra(self.proposta, modulos={"campos": {"valores": {str(valor.pk): "1500.50"}}})
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual(Valor.objects.get(card=card).numero, Decimal("1500.50"))
        self.assertEqual(Card.objects.get(pk=card.pk).status, "ativo")


class ContatoTestes(ComModulos):
    def setUp(self):
        super().setUp()
        self.marta = contatos.criar_contato(self.organizacao, {"nome": "Marta Lopes", "email": "marta@example.com"})

    def test_da_pagina_ao_card(self):
        self.client.force_login(self.bia)
        self.assertContains(self.client.get(self.nova), "Pôr no card o contato")
        self.assertRedirects(
            self.client.post(self.nova, self.dados(**{"contatos.ligar-contato": self.marta.pk})),
            reverse("automacoes:fluxo", args=[self.slug, self.comercial.pk]),
        )
        regra = Automacao.objects.get()
        self.assertEqual(regra.acoes["modulos"], {"contatos.ligar": {"contato": self.marta.pk}})
        self.assertEqual(self.frases(regra), ["pôr no card o contato Marta Lopes"])
        card = self.card()
        self.mover(card, self.proposta)
        self.assertEqual(list(card.contatos.all()), [self.marta])
        self.assertEqual(motor.textos(self.ultima()), ["Pôs no card o contato Marta Lopes."])
        # the page shows it filled in
        self.assertContains(self.client.get(reverse("automacoes:automacao", args=[self.slug, regra.pk])), "Marta Lopes</option>")

    def test_junto_com_o_email_o_contato_vem_antes(self):
        self.regra(
            self.proposta, nome="Avisar",
            modulos={"contatos": {"assunto": "Oi", "corpo": "Chegou."}, "contatos.ligar": {"contato": self.marta.pk}},
        )
        card = self.card()
        self.mover(card, self.proposta)
        call_command("trabalhador", "--uma-vez")
        self.assertEqual([mensagem.to for mensagem in mail.outbox], [["Marta Lopes <marta@example.com>"]])
        self.assertEqual(self.ultima().estado, Estado.FEITA)

    def test_contato_que_ja_estava_ou_foi_apagado(self):
        regra = self.regra(self.proposta, nome="Ligar", modulos={"contatos.ligar": {"contato": self.marta.pk}})
        card = self.card()
        contatos.vincular(card, self.marta, self.ana)
        self.mover(card, self.proposta)
        self.assertEqual(motor.textos(self.ultima()), ["O card já tinha o contato Marta Lopes."])
        contatos.apagar_contato(self.marta)
        self.mover(self.card(), self.proposta)
        self.assertEqual(motor.textos(self.ultima()), ["O contato que ia para o card já não existe."])
        self.assertEqual(self.frases(regra), ["pôr no card o contato (contato apagado)"])

    def test_nao_vai_no_modelo_nem_roda_com_o_modulo_desligado(self):
        regra = self.regra(self.proposta, nome="Ligar", adicionar_tag=self.vip.pk, modulos={"contatos.ligar": {"contato": self.marta.pk}})
        exportada = automacoes.exportar_fluxo(self.comercial)
        self.assertNotIn("Marta", str(exportada))
        self.assertNotIn(str(self.marta.pk), str(exportada["regras"][0]["acoes"].get("modulos")))
        self.organizacao.estado_dos_modulos = {**self.organizacao.estado_dos_modulos, "contatos": False}
        self.organizacao.save()
        card = self.card()
        self.mover(card, self.proposta)
        self.assertFalse(card.contatos.exists())
        self.assertIn("Pulei um passo: Contatos está desligado.", motor.textos(self.ultima()))
        self.assertIn("algo de Contatos, que está desligado", self.frases(Automacao.objects.get(pk=regra.pk)))
