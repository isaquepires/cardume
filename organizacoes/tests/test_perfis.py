"""Access profiles: what each member may do, the built-in profiles and the ones the admins create."""

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from modulos.tests import SO_O_NUCLEO
from organizacoes import permissoes, servicos
from organizacoes.models import Membro, Perfil
from trabalho import servicos as trabalho
from trabalho.models import Card, Fluxo
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

ATENDIMENTO = ["fluxos.ver_publicos", "cards.criar", "cards.comentar"]


@SO_O_NUCLEO
class PerfisProntosTestes(TestCase):
    def test_cada_perfil_pronto_mantem_o_que_podia(self):
        self.assertEqual(permissoes.do_papel("admin"), permissoes.codigos())
        self.assertEqual(
            permissoes.do_papel("membro"),
            {
                "fluxos.ver_publicos", "fluxos.criar", "fluxos.configurar", "cards.criar", "cards.editar",
                "cards.comentar", "tarefas.gerenciar", "tags.gerenciar",
            },
        )
        self.assertEqual(permissoes.do_papel("convidado"), {"cards.comentar"})
        self.assertEqual(permissoes.do_papel("dono"), set())


class PerfisTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.publico = fluxo(self.organizacao, self.ana, nome="Público")
        self.diretoria = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        self.card = trabalho.criar_card(self.organizacao, "Site", self.ana, coluna=self.publico.colunas.first())

    def com_perfil(self, usuario, codigos, nome="Atendimento"):
        perfil = servicos.criar_perfil(self.organizacao, nome, codigos)
        servicos.alterar_papel(membro_de(self.organizacao, usuario), f"perfil:{perfil.pk}")
        return perfil

    def test_admin_cria_o_perfil_e_da_a_uma_pessoa(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(
            reverse("novo_perfil", args=[self.slug]), {"nome": " Atendimento ", "permissoes": ATENDIMENTO}
        )
        self.assertRedirects(resposta, reverse("perfis", args=[self.slug]))
        perfil = Perfil.objects.get()
        self.assertEqual((perfil.nome, perfil.permissoes), ("Atendimento", sorted(ATENDIMENTO)))
        tabela = self.client.get(reverse("perfis", args=[self.slug]))
        self.assertContains(tabela, f'<a href="{reverse("perfil", args=[self.slug, perfil.pk])}">Atendimento</a>')
        self.assertContains(tabela, "Comentar nos cards")
        pessoas = self.client.get(reverse("membros", args=[self.slug]))
        self.assertContains(pessoas, f'<option value="perfil:{perfil.pk}" >Atendimento</option>', html=False)
        bia = membro_de(self.organizacao, self.bia)
        resposta = self.client.post(
            reverse("alterar_membro", args=[self.slug, bia.pk]), {"papel": f"perfil:{perfil.pk}"}, follow=True
        )
        self.assertContains(resposta, "agora tem o perfil Atendimento")
        bia.refresh_from_db()
        self.assertEqual((bia.papel, bia.perfil, bia.acesso), (Membro.Papel.PERSONALIZADO, perfil, "Atendimento"))
        self.assertContains(resposta, f'<option value="perfil:{perfil.pk}" selected>Atendimento</option>', html=False)

    def test_a_pessoa_so_faz_o_que_o_perfil_permite(self):
        self.com_perfil(self.bia, ATENDIMENTO)
        self.client.force_login(self.bia)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.publico.pk]))
        self.assertContains(quadro, 'class="novo-card"')
        self.assertNotContains(quadro, "Configurar fluxo")
        self.assertNotContains(quadro, "data-quadro")
        coluna = self.publico.colunas.first()
        self.client.post(reverse("trabalho:novo_card", args=[self.slug, self.publico.pk, coluna.pk]), {"titulo": "Novo"})
        self.assertTrue(Card.objects.filter(titulo="Novo").exists())
        card = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(card, 'name="texto"')
        self.assertNotContains(card, "Editar card")
        negadas = [
            reverse("trabalho:editar_card", args=[self.slug, self.card.numero]),
            reverse("trabalho:alterar_status", args=[self.slug, self.card.numero]),
            reverse("trabalho:nova_tarefa", args=[self.slug, self.card.numero]),
            reverse("trabalho:novo_fluxo", args=[self.slug]),
            reverse("trabalho:configurar_fluxo", args=[self.slug, self.publico.pk]),
        ]
        for url in negadas:
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, {"titulo": "x"}).status_code, 403)
        self.assertNotContains(self.client.get(reverse("trabalho:fluxos", args=[self.slug])), "Criar fluxo")

    def test_sem_comentar_nao_ha_caixa_de_comentario(self):
        self.com_perfil(self.bia, ["fluxos.ver_publicos"], nome="Leitura")
        self.client.force_login(self.bia)
        url = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.assertNotContains(self.client.get(url), 'name="texto"')
        resposta = self.client.post(reverse("trabalho:comentar", args=[self.slug, self.card.numero]), {"texto": "Oi"})
        self.assertEqual(resposta.status_code, 403)

    def test_visibilidade_vem_do_perfil(self):
        def fluxos():
            return set(Fluxo.objects.visiveis_para(membro_de(self.organizacao, self.bia)).values_list("nome", flat=True))

        perfil = self.com_perfil(self.bia, [], nome="Fechado")
        self.assertEqual(fluxos(), set())
        servicos.alterar_perfil(perfil, "Fechado", ["fluxos.ver_publicos"])
        self.assertEqual(fluxos(), {"Público"})
        servicos.alterar_perfil(perfil, "Gestão", ["organizacao.ver_tudo"])
        self.assertEqual(fluxos(), {"Público", "Diretoria"})

    def test_nomes_e_permissoes_conferidos(self):
        servicos.criar_perfil(self.organizacao, "Atendimento", [])
        for nome, codigos, mensagem in [
            ("  ", [], "precisa de um nome"),
            ("membro", [], "nome de um perfil pronto"),
            ("ATENDIMENTO", [], "Já existe um perfil chamado"),
            ("Outro", ["cards.apagar_tudo"], "Permissão desconhecida: cards.apagar_tudo."),
        ]:
            with self.subTest(nome=nome), self.assertRaisesMessage(ValidationError, mensagem):
                servicos.criar_perfil(self.organizacao, nome, codigos)
        self.client.force_login(self.ana)
        resposta = self.client.post(reverse("novo_perfil", args=[self.slug]), {"nome": "Atendimento"})
        self.assertContains(resposta, "Já existe um perfil chamado Atendimento.")

    def test_perfil_em_uso_nao_e_apagado(self):
        perfil = self.com_perfil(self.bia, ATENDIMENTO)
        self.client.force_login(self.ana)
        url = reverse("perfil", args=[self.slug, perfil.pk])
        self.assertContains(self.client.get(url), "1 pessoa tem este perfil.")
        resposta = self.client.post(url, {"acao": "apagar"})
        self.assertContains(resposta, "Mude o perfil dela antes de apagar.")
        self.assertTrue(Perfil.objects.filter(pk=perfil.pk).exists())
        servicos.alterar_papel(membro_de(self.organizacao, self.bia), "membro")
        self.assertRedirects(self.client.post(url, {"acao": "apagar"}), reverse("perfis", args=[self.slug]))
        self.assertFalse(Perfil.objects.filter(pk=perfil.pk).exists())

    def test_editar_o_perfil(self):
        perfil = servicos.criar_perfil(self.organizacao, "Atendimento", ATENDIMENTO)
        self.client.force_login(self.ana)
        url = reverse("perfil", args=[self.slug, perfil.pk])
        self.assertContains(self.client.get(url), 'value="cards.criar" checked>', html=False)
        self.client.post(url, {"nome": "Suporte", "permissoes": ["cards.comentar"]})
        perfil.refresh_from_db()
        self.assertEqual((perfil.nome, perfil.permissoes), ("Suporte", ["cards.comentar"]))

    def test_so_administradores_cuidam_dos_perfis(self):
        perfil = servicos.criar_perfil(self.organizacao, "Atendimento", ATENDIMENTO)
        self.client.force_login(self.bia)
        for url in (
            reverse("perfis", args=[self.slug]),
            reverse("novo_perfil", args=[self.slug]),
            reverse("perfil", args=[self.slug, perfil.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("membros", args=[self.slug])), reverse("perfis", args=[self.slug]))

    def test_perfil_de_outra_organizacao_nao_serve(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        alheio = servicos.criar_perfil(outra, "Alheio", [])
        bia = membro_de(self.organizacao, self.bia)
        for valor in (f"perfil:{alheio.pk}", "perfil:", "perfil:x", "dono"):
            with self.subTest(valor=valor), self.assertRaisesMessage(ValidationError, "Perfil de acesso inválido."):
                servicos.alterar_papel(bia, valor)
        bia.papel, bia.perfil = Membro.Papel.PERSONALIZADO, alheio
        with self.assertRaisesMessage(ValidationError, "Esse perfil é de outra organização."):
            bia.full_clean()
        bia.perfil = None
        with self.assertRaisesMessage(ValidationError, "Escolha o perfil personalizado"):
            bia.full_clean()
        self.client.force_login(beto)
        self.assertEqual(self.client.get(reverse("perfil", args=[self.slug, alheio.pk])).status_code, 404)

    def test_adicionar_pessoa_ja_com_um_perfil(self):
        perfil = servicos.criar_perfil(self.organizacao, "Atendimento", ATENDIMENTO)
        membro(organizacao_com_admin("Outra", "beto@example.com")[0], "ze@example.com")
        novo = servicos.adicionar_membro(self.organizacao, "ze@example.com", f"perfil:{perfil.pk}")
        self.assertEqual((novo.papel, novo.perfil), (Membro.Papel.PERSONALIZADO, perfil))
        self.assertEqual(str(novo), "ze em Agência Maré (Atendimento)")
