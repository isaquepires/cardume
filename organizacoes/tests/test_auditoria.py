"""The organization's audit log: what the services write and what admins read."""

from django.test import TestCase
from django.urls import reverse

from modulos.registro import ligados
from organizacoes import auditoria, servicos
from organizacoes.models import RegistroDeAuditoria
from trabalho import servicos as trabalho
from trabalho.models import Tag
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin, pessoa

Acao = RegistroDeAuditoria.Acao


class AuditoriaTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.url = reverse("auditoria", args=[self.slug])

    def ultimo(self):
        return self.organizacao.auditoria.first()

    def linha(self, registro):
        return f"{auditoria.quem(registro)} {auditoria.frase(registro)}"

    def test_criar_a_organizacao_e_o_primeiro_registro(self):
        registro = self.ultimo()
        self.assertEqual((registro.acao, registro.autor), (Acao.ORGANIZACAO_CRIADA, self.ana))

    def test_pessoas_e_perfis(self):
        pessoa("bia@example.com")
        bia = servicos.adicionar_membro(self.organizacao, "bia@example.com", por=self.ana)
        self.assertEqual(self.linha(self.ultimo()), "Ana Souza adicionou bia com o perfil Membro")
        perfil = servicos.criar_perfil(self.organizacao, "Atendimento", ["cards.comentar"], por=self.ana)
        self.assertEqual(self.ultimo().dados["permissoes"], ["cards.comentar"])
        servicos.alterar_papel(bia, f"perfil:{perfil.pk}", por=self.ana)
        self.assertEqual(self.linha(self.ultimo()), "Ana Souza mudou o perfil de bia de Membro para Atendimento")
        total = self.organizacao.auditoria.count()
        servicos.alterar_papel(bia, f"perfil:{perfil.pk}", por=self.ana)
        self.assertEqual(self.organizacao.auditoria.count(), total, "nothing changed, nothing logged")
        servicos.alterar_perfil(perfil, "Suporte", ["cards.comentar", "cards.criar"], por=self.ana)
        registro = self.ultimo()
        self.assertEqual(
            auditoria.detalhes(registro), ["Nome anterior: Atendimento", "Passou a poder: Criar cards"]
        )
        servicos.alterar_papel(bia, "membro", por=self.ana)
        servicos.apagar_perfil(perfil, por=self.ana)
        self.assertEqual(self.linha(self.ultimo()), "Ana Souza apagou o perfil Suporte")
        servicos.remover_membro(membro_de(self.organizacao, bia.usuario), por=self.ana)
        self.assertEqual(self.linha(self.ultimo()), "Ana Souza tirou bia da organização")

    def test_marca_e_modulos(self):
        servicos.alterar_marca(self.organizacao, nome="Maré Digital", cor="#0e7490", por=self.ana)
        self.assertEqual(
            auditoria.detalhes(self.ultimo()), ["Nome: Agência Maré → Maré Digital", "Cor: — → #0e7490"]
        )
        total = self.organizacao.auditoria.count()
        servicos.alterar_marca(self.organizacao, nome="Maré Digital", cor="#0e7490", por=self.ana)
        servicos.escolher_modulos(self.organizacao, [modulo.codigo for modulo in ligados(self.organizacao)], por=self.ana)
        self.assertEqual(self.organizacao.auditoria.count(), total, "nothing changed, nothing logged")

    def test_fluxos_e_tags(self):
        comercial = fluxo(self.organizacao, self.ana)
        self.assertEqual(self.linha(self.ultimo()), "Ana Souza criou o fluxo Comercial")
        self.client.force_login(self.ana)
        url = reverse("trabalho:configurar_fluxo", args=[self.slug, comercial.pk])
        formulario = self.client.get(url).context
        dados = {
            "fluxo-nome": "Vendas",
            "fluxo-cor": comercial.cor,
            "fluxo-descricao": "",
            "fluxo-privado": "on",
            "fluxo-membros": [self.ana.pk],
        }
        colunas = formulario["colunas"]
        dados.update({f"colunas-{chave}": valor for chave, valor in colunas.management_form.initial.items()})
        for indice, form in enumerate(colunas.forms):
            for nome, campo in form.fields.items():
                valor = form.initial.get(nome, campo.initial)
                if valor is not None and valor is not False:
                    dados[f"colunas-{indice}-{nome}"] = getattr(valor, "pk", valor)
        self.client.post(url, dados)
        registro = self.ultimo()
        self.assertEqual(self.linha(registro), "Ana Souza configurou o fluxo Vendas")
        self.assertEqual(
            auditoria.detalhes(registro), ["Nome anterior: Comercial", "Mudou: nome, privacidade, membros do fluxo"]
        )
        tag = trabalho.criar_tag(self.organizacao, "Urgente")
        self.client.post(reverse("trabalho:apagar_tag", args=[self.slug, tag.pk]))
        self.assertFalse(Tag.objects.exists())
        self.assertEqual(self.linha(self.ultimo()), "Ana Souza apagou a tag Urgente")

    def test_feito_pelo_sistema_e_por_quem_saiu(self):
        pessoa("bia@example.com")
        servicos.adicionar_membro(self.organizacao, "bia@example.com")
        self.assertEqual(auditoria.quem(self.ultimo()), "Sistema")
        caio = membro(self.organizacao, "caio@example.com", papel="admin")
        servicos.criar_perfil(self.organizacao, "Financeiro", [], por=caio)
        caio.delete()
        self.assertEqual(self.linha(self.ultimo()), "Pessoa removida criou o perfil Financeiro")

    def test_pagina_so_para_administradores_e_filtro(self):
        bia = membro(self.organizacao, "bia@example.com")
        servicos.criar_perfil(self.organizacao, "Atendimento", ["cards.comentar"], por=self.ana)
        self.client.force_login(bia)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.ana)
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "criou o perfil Atendimento")
        self.assertContains(pagina, "criou a organização")
        self.assertContains(pagina, "Pode: Comentar nos cards")
        filtrada = self.client.get(self.url, {"acao": Acao.PERFIL_CRIADO})
        self.assertContains(filtrada, "criou o perfil Atendimento")
        self.assertNotContains(filtrada, "criou a organização")
        self.assertContains(self.client.get(reverse("configuracoes", args=[self.slug])), self.url)

    def test_outra_organizacao_nao_aparece(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        servicos.criar_perfil(outra, "Perfil da Outra", [], por=beto)
        self.client.force_login(self.ana)
        self.assertNotContains(self.client.get(self.url), "Perfil da Outra")
