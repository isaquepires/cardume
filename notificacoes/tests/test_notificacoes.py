"""Notifications: what creates them, who gets them, the list in the app, the single email per person and what they
leave out."""

from datetime import timedelta
from unittest import mock

from django.apps import apps
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from notificacoes import servicos
from notificacoes.models import Notificacao, Preferencia
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho.models import Card
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


def por_enviar():
    return Notificacao.objects.filter(por_email=True)


def passar_a_janela():
    Notificacao.objects.update(criada_em=timezone.now() - servicos.JANELA - timedelta(seconds=1))


@override_settings(ENDERECO_DO_SITE="https://cardume.example")
class NotificacoesTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.caio = membro(self.organizacao, "caio@example.com", nome="Caio")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.colunas = list(self.fluxo.colunas.order_by("ordem"))
        with self.captureOnCommitCallbacks(execute=True):
            self.card = trabalho.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.colunas[0])

    def editar(self, autor=None, **valores):
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.editar_card(self.card, autor or self.ana, **valores)

    def test_um_email_por_pessoa_com_tudo_junto(self):
        self.editar(lider=self.bia, equipe=[self.caio])
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.criar_tarefa(self.organizacao, "Revisar o layout", self.ana, card=self.card, responsavel=self.bia)
            trabalho.comentar(self.card, self.caio, "Mandei a <b>primeira</b> versão.")
        self.assertEqual(Notificacao.objects.filter(destinatario=self.ana).count(), 1, "Ana created the card")
        self.assertEqual(servicos.enviar_pendentes(), 0, "they wait for the window")
        passar_a_janela()
        call_command("trabalhador", "--uma-vez")
        self.assertFalse(por_enviar().exists())
        self.assertEqual(Notificacao.objects.filter(destinatario=self.bia, no_app=True).count(), 3, "still in the app")
        por_pessoa = {email.to[0]: email for email in mail.outbox}
        self.assertEqual(set(por_pessoa), {"bia@example.com", "caio@example.com", "ana@example.com"})

        bia = por_pessoa["bia@example.com"]
        self.assertEqual(bia.subject, "3 novidades em Agência Maré")
        self.assertIn("Olá, Bia.", bia.body)
        self.assertIn("Ana Souza fez de você líder do card #1 “Site da padaria”.", bia.body)
        self.assertIn("Ana Souza deu a você a tarefa “Revisar o layout”.", bia.body)
        self.assertIn("Caio comentou no card #1 “Site da padaria”:\n“Mandei a <b>primeira</b> versão.”", bia.body)
        self.assertIn(f"https://cardume.example{reverse('trabalho:card', args=[self.organizacao.slug, 1])}", bia.body)
        self.assertIn(reverse("notificacoes:preferencias", args=[self.organizacao.slug]), bia.body)

        caio = por_pessoa["caio@example.com"]
        self.assertEqual(caio.subject, "Ana Souza incluiu você na equipe do card #1 “Site da padaria”.")
        self.assertNotIn("comentou", caio.body, "nobody hears of what they did themselves")

    def test_quem_e_responsavel_pela_coluna_sabe_do_que_chega(self):
        coluna = self.colunas[1]
        coluna.responsavel = self.bia
        coluna.save()
        vinculo = self.card.vinculos.get()
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.mover_card(vinculo, coluna, self.ana)
        [aviso] = Notificacao.objects.filter(destinatario=self.bia)
        self.assertEqual(aviso.tipo, servicos.COLUNA)
        [(_aviso, linha)] = servicos.lista(Membro.objects.get(usuario=self.bia))
        self.assertEqual(
            linha["texto"], "Ana Souza pôs o card #1 “Site da padaria” em Proposta, a coluna de que você é responsável."
        )
        # nobody hears of what they did, nor twice of the same move when they also lead the card
        Notificacao.objects.all().delete()
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.mover_card(vinculo, self.colunas[0], self.ana)
            trabalho.mover_card(vinculo, coluna, self.bia)
            trabalho.editar_card(self.card, self.bia, lider=self.bia)
            trabalho.mover_card(vinculo, self.colunas[0], self.bia)
            trabalho.mover_card(vinculo, coluna, self.ana)
        self.assertEqual([aviso.tipo for aviso in Notificacao.objects.filter(destinatario=self.bia)], [servicos.MEUS_CARDS])
        # a new card in the column counts too, and one they cannot see is left out
        Notificacao.objects.all().delete()
        with self.captureOnCommitCallbacks(execute=True):
            novo = trabalho.criar_card(self.organizacao, "Cardápio", self.ana, coluna=coluna)
            segredo = trabalho.criar_card(self.organizacao, "Segredo", self.ana, coluna=coluna)
            trabalho.editar_card(segredo, self.ana, secreto=True)
        linhas = [linha["texto"] for _aviso, linha in servicos.lista(Membro.objects.get(usuario=self.bia))]
        self.assertEqual(len(linhas), 1)
        self.assertIn(novo.titulo, linhas[0])

    def test_movimentos_e_status_dos_cards_que_lidera(self):
        self.editar(lider=self.bia)
        Notificacao.objects.all().delete()
        vinculo = self.card.vinculos.get()
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.mover_card(vinculo, self.colunas[1], self.ana)
            trabalho.alterar_status(self.card, Card.Status.FINALIZADO, self.ana)
        with self.captureOnCommitCallbacks(execute=True), trabalho.por_automacao("Fechou, finalizou"):
            trabalho.alterar_status(self.card, Card.Status.ATIVO, None)
        passar_a_janela()
        servicos.enviar_pendentes()
        corpo = mail.outbox[-1].body
        self.assertIn("Ana Souza moveu o card #1 “Site da padaria” para Proposta.", corpo)
        self.assertIn("Ana Souza mudou o status do card #1 “Site da padaria” para finalizado.", corpo)
        self.assertIn("A automação “Fechou, finalizou” mudou o status do card #1", corpo)

    def test_tarefa_que_muda_de_mao(self):
        tarefa = trabalho.criar_tarefa(self.organizacao, "Revisar", self.ana, card=self.card, responsavel=self.bia)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.editar_tarefa(tarefa, self.ana, titulo="Revisar tudo")
        self.assertFalse(Notificacao.objects.exists())
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.editar_tarefa(tarefa, self.ana, responsavel=self.caio)
        self.assertEqual(Notificacao.objects.get().destinatario, self.caio)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.apagar_tarefa(tarefa, self.ana)
        self.assertFalse(Notificacao.objects.exists(), "nothing left to tell about")

    def test_preferencias_e_menu(self):
        self.client.force_login(self.bia)
        url = reverse("notificacoes:preferencias", args=[self.organizacao.slug])
        pagina = self.client.get(url)
        self.assertContains(pagina, f'href="{url}" aria-current="page"')
        self.assertContains(pagina, "Quando alguém me dá uma tarefa")
        escolhas = {"por_email": ["lider", "equipe", "comentario", "meus_cards"], "no_app": ["tarefa", "lider"]}
        resposta = self.client.post(url, escolhas, follow=True)
        self.assertContains(resposta, "Notificações salvas.")
        desligados = Preferencia.objects.get().desligados
        self.assertIn("tarefa", desligados)
        self.assertNotIn("lider", desligados)
        self.assertLessEqual({"equipe", "mencao", "comentario"}, set(Preferencia.objects.get().fora_do_app))
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.criar_tarefa(self.organizacao, "Revisar", self.ana, responsavel=self.bia)
        self.assertFalse(por_enviar().exists())
        self.assertEqual(Notificacao.objects.get().tipo, "tarefa", "turned off only by email")

        Notificacao.objects.create(organizacao=self.organizacao, destinatario=self.bia, tipo="comentario", card=self.card)
        Preferencia.objects.update(desligados=["tarefa", "comentario"])
        passar_a_janela()
        self.assertEqual(servicos.enviar_pendentes(), 0, "turned off while it waited")
        self.assertFalse(por_enviar().exists())
        # neither here nor there: nothing is kept
        self.client.post(url, {"por_email": ["lider"], "no_app": ["lider"]})
        Notificacao.objects.all().delete()
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.criar_tarefa(self.organizacao, "Revisar", self.ana, responsavel=self.bia)
        self.assertFalse(Notificacao.objects.exists())

    def test_deixa_de_fora_o_que_nao_ve_mais(self):
        secreto = Card.objects.filter(pk=self.card.pk)
        self.editar(equipe=[self.caio])
        secreto.update(secreto=True)
        self.editar(equipe=[])
        organizacoes.remover_membro(Membro.objects.get(usuario=self.caio), por=self.ana)
        with self.captureOnCommitCallbacks(execute=True):
            tarefa = trabalho.criar_tarefa(self.organizacao, "Ligar", self.ana, responsavel=self.bia, privada=True)
            trabalho.criar_tarefa(self.organizacao, "Feita", self.ana, responsavel=self.bia)
        trabalho.concluir_tarefa(self.bia_tarefa("Feita"), self.bia)
        passar_a_janela()
        servicos.enviar_pendentes()
        self.assertEqual([email.to for email in mail.outbox], [["bia@example.com"]])
        self.assertIn(f"“{tarefa.titulo}”", mail.outbox[0].body)
        self.assertNotIn("Feita", mail.outbox[0].body)
        self.assertIn(reverse("trabalho:tarefas", args=[self.organizacao.slug]), mail.outbox[0].body)

    def bia_tarefa(self, titulo):
        return self.organizacao.tarefas.get(titulo=titulo)

    def test_modulo_desligado_e_falhas(self):
        self.editar(lider=self.bia)
        organizacoes.escolher_modulos(self.organizacao, [], por=self.ana)
        passar_a_janela()
        self.assertEqual(servicos.enviar_pendentes(), 0)
        self.assertFalse(por_enviar().exists())
        antes = Notificacao.objects.count()
        self.editar(lider=self.caio)
        self.assertEqual(Notificacao.objects.count(), antes, "nothing comes while the module is off")

        organizacoes.escolher_modulos(self.organizacao, ["notificacoes"], por=self.ana)
        self.editar(lider=self.bia)
        passar_a_janela()
        with mock.patch("notificacoes.servicos.send_mail", side_effect=OSError), self.assertLogs("cardume.notificacoes"):
            for _vez in range(servicos.TENTATIVAS - 1):
                servicos.enviar_pendentes()
            self.assertEqual(por_enviar().get().tentativas, servicos.TENTATIVAS - 1)
            servicos.enviar_pendentes()
        self.assertFalse(por_enviar().exists())

    @override_settings(DOMINIOS_PROPRIOS=True)
    def test_idioma_vocabulario_e_dominio(self):
        self.bia.idioma = "en"
        self.bia.save()
        self.organizacao.dominio = "trabalho.mare.example"
        self.organizacao.vocabulario = {"en": {"card": "ticket", "cards": "tickets"}}
        self.organizacao.save()
        self.editar(lider=self.bia)
        passar_a_janela()
        servicos.enviar_pendentes()
        email = mail.outbox[-1]
        self.assertEqual(email.subject, "Ana Souza made you the lead of ticket #1 “Site da padaria”.")
        self.assertIn("Hi, Bia.", email.body)
        self.assertIn("https://trabalho.mare.example/o/", email.body)

    def test_lembra_o_idioma_e_exporta(self):
        self.client.force_login(self.bia)
        self.client.get(reverse("trabalho:painel", args=[self.organizacao.slug]), headers={"accept-language": "en"})
        self.bia.refresh_from_db()
        self.assertEqual(self.bia.idioma, "en")
        servicos.escolher(Membro.objects.get(usuario=self.bia), por_email=["lider"], no_app=[])
        self.editar(lider=self.bia)
        dados = servicos.dados_pessoais(self.bia, [self.organizacao.pk])
        self.assertEqual((dados["esperando_envio"], dados["no_app"]), (1, 0))
        self.assertIn("lider", dados["desligados"][0]["avisos_no_app"])
        self.assertIn("tarefa", dados["desligados"][0]["avisos"])


    # In the app

    def url(self, nome, *args):
        return reverse(f"notificacoes:{nome}", args=[self.organizacao.slug, *args])

    def comentar(self, texto, autor=None):
        with self.captureOnCommitCallbacks(execute=True):
            return trabalho.comentar(self.card, autor or self.ana, texto)

    def test_sino_lista_e_lidas(self):
        self.editar(lider=self.bia)
        comentario = self.comentar("Pode ver as *fotos*?", self.caio)
        self.client.force_login(self.bia)
        painel = self.client.get(reverse("trabalho:painel", args=[self.organizacao.slug]))
        self.assertContains(painel, '<span class="sino-total">2</span>', html=True)
        self.assertEqual(self.client.get(self.url("nao_lidas")).json(), {"total": 2})
        pagina = self.client.get(self.url("central"))
        self.assertContains(pagina, "Caio comentou no card #1 “Site da padaria”:")
        self.assertContains(pagina, "Pode ver as fotos?")
        self.assertContains(pagina, 'class="por-ler"', count=2)
        self.assertLess(pagina.content.index(b"Caio comentou"), pagina.content.index("fez de você líder".encode()))

        do_comentario = Notificacao.objects.get(comentario=comentario, destinatario=self.bia)
        card = reverse("trabalho:card", args=[self.organizacao.slug, self.card.numero])
        resposta = self.client.get(self.url("abrir", do_comentario.pk))
        self.assertRedirects(resposta, f"{card}#evento-{comentario.pk}", fetch_redirect_response=False)
        self.assertEqual(self.client.get(self.url("nao_lidas")).json(), {"total": 1})
        # what was seen in the app does not go by email
        passar_a_janela()
        servicos.enviar_pendentes()
        dela = next(email for email in mail.outbox if email.to == ["bia@example.com"])
        self.assertEqual(dela.subject, "Ana Souza fez de você líder do card #1 “Site da padaria”.")
        self.assertNotIn("comentou", dela.body)

        self.assertEqual(self.client.get(self.url("marcar_como_lidas")).status_code, 405)
        self.assertRedirects(self.client.post(self.url("marcar_como_lidas")), self.url("central"))
        self.assertNotContains(self.client.get(self.url("central")), "Marcar todas como lidas")
        self.assertContains(self.client.get(self.url("central")), '<span class="sino-total" data-zero>0</span>', html=True)

    def test_so_as_suas_e_as_que_ve(self):
        self.editar(equipe=[self.bia])
        da_bia = Notificacao.objects.get()
        self.client.force_login(self.caio)
        self.assertEqual(self.client.get(self.url("abrir", da_bia.pk)).status_code, 404)
        self.assertContains(self.client.get(self.url("central")), "Nada por aqui ainda.")
        self.editar(equipe=[], secreto=True)
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.url("central")), "Site da padaria")
        self.assertEqual(self.client.get(self.url("nao_lidas")).json(), {"total": 0})
        self.assertRedirects(self.client.get(self.url("abrir", da_bia.pk)), self.url("central"))

    def test_tarefa_feita_continua_na_lista(self):
        with self.captureOnCommitCallbacks(execute=True):
            tarefa = trabalho.criar_tarefa(self.organizacao, "Ligar", self.ana, responsavel=self.bia)
        trabalho.concluir_tarefa(tarefa, self.bia)
        linhas = servicos.lista(Membro.objects.get(usuario=self.bia))
        self.assertIn("“Ligar”", linhas[0][1]["texto"])

    def test_as_antigas_vao_embora(self):
        self.editar(lider=self.bia)
        Notificacao.objects.update(criada_em=timezone.now() - servicos.GUARDAR - timedelta(days=1))
        self.assertEqual(servicos.limpar_antigas(), 0, "its email has not gone yet")
        servicos.enviar_pendentes()
        self.assertEqual(servicos.limpar_antigas(), 1)

    def test_modulo_desligado_sem_sino(self):
        organizacoes.escolher_modulos(self.organizacao, [], por=self.ana)
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(reverse("trabalho:painel", args=[self.organizacao.slug])), "sino")
        self.assertEqual(self.client.get(self.url("central")).status_code, 404)

    # Mentions

    def test_mencao(self):
        self.editar(equipe=[self.bia])
        Notificacao.objects.all().delete()
        comentario = self.comentar("@Bia e @Caio, vejam")
        self.assertEqual(
            {(aviso.destinatario, aviso.tipo) for aviso in Notificacao.objects.all()},
            {(self.bia, "mencao"), (self.caio, "mencao")},
            "Bia, in the team, hears once",
        )
        passar_a_janela()
        servicos.enviar_pendentes()
        self.assertIn("Ana Souza mencionou você no card #1", mail.outbox[0].subject)
        Notificacao.objects.all().delete()
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.editar_comentario(comentario, "@Bia, @Caio e @Ana, vejam")
        self.assertFalse(Notificacao.objects.exists(), "they already knew, and nobody calls themselves")
        outro = self.comentar("Vejam")
        Notificacao.objects.all().delete()
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.editar_comentario(outro, "Vejam, @caio")
        self.assertEqual(Notificacao.objects.get().destinatario, self.caio)

    def test_mencao_a_quem_nao_ve(self):
        self.editar(secreto=True)
        self.comentar("@Bia, veja")
        self.assertEqual(servicos.nao_lidas(Membro.objects.get(usuario=self.bia)), 0)
        passar_a_janela()
        self.assertEqual(servicos.enviar_pendentes(), 0)


class AvisoDeModuloTestes(TestCase):
    def test_participante_de_compromisso(self):
        if not apps.is_installed("agenda"):
            self.skipTest("needs the calendar module")
        from agenda import servicos as agenda
        from agenda.models import Compromisso

        organizacao, ana = organizacao_com_admin()
        bia = membro(organizacao, "bia@example.com", nome="Bia")
        bia.idioma = "en"
        bia.save()
        inicio = timezone.make_aware(timezone.datetime(2027, 3, 10, 10, 0))
        compromisso = Compromisso(organizacao=organizacao, titulo="Pauta", inicio=inicio, fim=inicio + timedelta(hours=1))
        with self.captureOnCommitCallbacks(execute=True):
            agenda.salvar(compromisso, [ana, bia], ana)
        with self.captureOnCommitCallbacks(execute=True):
            agenda.salvar(compromisso, [ana, bia], ana)
        self.assertEqual(Notificacao.objects.get().destinatario, bia, "only once, and not to whoever did it")
        passar_a_janela()
        servicos.enviar_pendentes()
        self.assertIn("Ana Souza added you to the event “Pauta” (Wednesday, 03/10/2027, from 10 a.m. to 11 a.m.).", mail.outbox[0].body)
        self.assertIn(reverse("agenda:compromisso", args=[organizacao.slug, compromisso.pk]), mail.outbox[0].body)

        organizacoes.escolher_modulos(organizacao, ["notificacoes"], por=ana)
        Notificacao.objects.create(organizacao=organizacao, destinatario=bia, tipo="agenda.participante", dados={})
        passar_a_janela()
        self.assertEqual(servicos.enviar_pendentes(), 0, "the calendar is off, so its notice is dropped")
