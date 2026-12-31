"""Creates an example organization, with made-up people, flows, cards and tasks, to explore Cardume.

Only runs with DEBUG=True: the example accounts have a known password and must never exist in a real installation.
"""

from datetime import time, timedelta
from email.utils import make_msgid

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from organizacoes.models import Membro, Organizacao
from organizacoes.servicos import salvar_equipe
from trabalho import servicos
from trabalho.models import Card, Cor, Evento, Fluxo, Tag, Tarefa

from ._desenhos import cafe, flores, padaria

SENHA_DE_EXEMPLO = "cardume-exemplo-2026"
EMAIL_DE_EXEMPLO = "ana@exemplo.cardume.test"

PESSOAS = [
    (EMAIL_DE_EXEMPLO, "Ana Souza", Membro.Papel.ADMIN),
    ("bia@exemplo.cardume.test", "Bia Lima", Membro.Papel.MEMBRO),
    ("caio@exemplo.cardume.test", "Caio Prado", Membro.Papel.MEMBRO),
    ("dora@exemplo.cardume.test", "Dora Ramos", Membro.Papel.CONVIDADO),
]

TAGS = [("Cliente novo", Tag.Cor.VERDE), ("Urgente", Tag.Cor.VERMELHO), ("Recorrente", Tag.Cor.AZUL), ("Site", Tag.Cor.ROXO)]

# title, column in Comercial (index) or None, column in Produção or None, lead, tags, due date in days
CARDS = [
    ("Padaria Pão Quente: site novo", 3, 1, "Bia Lima", ["Cliente novo", "Site"], 2),
    ("Clínica Sorriso: campanha de verão", 2, None, "Ana Souza", ["Cliente novo"], 5),
    ("Ótica Visão: redes sociais", 3, 2, "Caio Prado", ["Recorrente"], 3),
    ("Academia Ritmo: identidade visual", 1, None, "Bia Lima", [], None),
    ("Pet Shop Patas: loja virtual", 2, None, "Caio Prado", ["Site", "Urgente"], -2),
    ("Escola Saber: folheto de matrículas", 0, None, None, [], None),
    ("Restaurante Brasa: cardápio digital", 0, None, None, ["Cliente novo"], None),
    ("Livraria Página: newsletter", 2, None, "Ana Souza", ["Recorrente"], 9),
    ("Floricultura Ipê: fotos de produto", 2, None, "Bia Lima", [], 1),
    ("Café Grão: relatório mensal", 3, 3, "Caio Prado", ["Recorrente"], None),
    ("Mercado Bom Preço: encarte", 3, 0, "Ana Souza", ["Urgente"], 6),
]

INSTRUCOES_DA_REVISAO = """Antes de mandar ao cliente:
- confira os textos e os preços
- junte tudo num link só

Sem resposta em 2 dias, ligue."""

# who else is on the team of a card, besides its lead
EQUIPES = {
    "Padaria Pão Quente: site novo": ["Ana Souza", "Caio Prado"],
    "Ótica Visão: redes sociais": ["Bia Lima"],
    "Pet Shop Patas: loja virtual": ["Bia Lima"],
    "Clínica Sorriso: campanha de verão": ["Bia Lima", "Caio Prado"],
}

# the agency's own work, in flows only part of it sees: name, color, columns and cards (title, column, due date in days)
INTERNOS = [
    (
        "Financeiro",
        Cor.LARANJA,
        ["A pagar", "Aprovado", "Pago"],
        [("Aluguel do estúdio", 0, 6), ("Assinatura do banco de imagens", 1, 3), ("Contador, dezembro", 2, None)],
    ),
    (
        "Contratações",
        Cor.ROXO,
        ["Inscritos", "Entrevista", "Contratado"],
        [("Redação: Renata Dias", 0, None), ("Redação: Paulo Nery", 1, 4), ("Atendimento: Lia Moura", 1, 7)],
    ),
]

# the agency's teams; Management also sees the Finance flow
EQUIPES_DA_AGENCIA = [("Criação", ["Bia Lima", "Caio Prado"]), ("Direção", ["Ana Souza", "Bia Lima"])]

# finished work of the last three months, for the reports: title, whether it went through Comercial first, lead, tags
HISTORICO = [
    ("Café Grão: cardápio novo", True, "Bia Lima", []),
    ("Ótica Visão: posts de setembro", False, "Caio Prado", ["Recorrente"]),
    ("Livraria Página: marcadores de livro", True, "Ana Souza", []),
    ("Mercado Bom Preço: encarte de aniversário", True, "Ana Souza", ["Urgente"]),
    ("Floricultura Ipê: catálogo de buquês", True, "Bia Lima", []),
    ("Academia Ritmo: cartazes da recepção", True, "Bia Lima", []),
    ("Café Grão: relatório de setembro", False, "Caio Prado", ["Recorrente"]),
    ("Pet Shop Patas: posts de banho e tosa", True, "Caio Prado", []),
    ("Escola Saber: site das férias", True, "Bia Lima", ["Site"]),
    ("Ótica Visão: posts de outubro", False, "Caio Prado", ["Recorrente"]),
    ("Café Grão: relatório de outubro", False, "Caio Prado", ["Recorrente"]),
    ("Floricultura Ipê: vitrine de primavera", True, "Bia Lima", []),
    ("Mercado Bom Preço: placas das gôndolas", True, "Ana Souza", []),
    ("Ótica Visão: posts de novembro", False, "Caio Prado", ["Recorrente"]),
    ("Café Grão: relatório de novembro", False, "Caio Prado", ["Recorrente"]),
    ("Livraria Página: vitrine de Natal", True, "Ana Souza", ["Urgente"]),
]
# for each one: how many days ago it was delivered, and the days it spent in Briefing, Criação and Revisão do cliente
ENTREGAS = [
    (86, 2, 5, 1.5), (80, 1, 3, 1), (75, 2, 6, 3), (69, 1, 4, 2), (64, 2, 7, 1), (58, 3, 5, 4), (54, 1, 2, 1),
    (49, 2, 4, 2.5), (43, 3, 9, 3), (38, 1, 3, 1), (33, 1, 2, 0.8), (28, 2, 5, 1.5), (22, 2, 6, 2), (17, 1, 3, 1),
    (12, 1, 2, 1), (6, 2, 5, 3.5),
]
# for the ones that went through Comercial, in order: the days in Contatos, Reunião marcada and Proposta enviada
NO_COMERCIAL = [(3, 4, 6), (4, 2, 3), (2, 3, 12), (5, 4, 4), (2, 2, 4), (2, 5, 9), (4, 3, 14), (3, 2, 5), (2, 4, 6), (6, 3, 2)]

# --idioma en: the same agency, for an interface in English (the README's screenshots use it)
EM_INGLES = {
    "Agência Maré (exemplo)": "Tide Agency (example)",
    "Interno": "Internal",
    "Financeiro": "Finance",
    "A pagar": "To pay",
    "Aprovado": "Approved",
    "Pago": "Paid",
    "Aluguel do estúdio": "Studio rent",
    "Assinatura do banco de imagens": "Stock photo subscription",
    "Contador, dezembro": "Accountant, December",
    "Contratações": "Hiring",
    "Inscritos": "Applicants",
    "Entrevista": "Interview",
    "Contratado": "Hired",
    "Redação: Renata Dias": "Copywriter: Renata Dias",
    "Redação: Paulo Nery": "Copywriter: Paulo Nery",
    "Atendimento: Lia Moura": "Client service: Lia Moura",
    "Vitrine.png": "Shop window.png",
    "Buquês.png": "Bouquets.png",
    "Xícara.png": "Cup.png",
    "Cliente novo": "New client",
    "Urgente": "Urgent",
    "Recorrente": "Recurring",
    "Site": "Website",
    "Escrever os textos das páginas": "Write the pages' copy",
    "Cliente de exemplo. Site novo, com o cardápio e encomendas pela internet.": "Example client. New website, with the menu and online orders.",
    "Pedido de orçamento": "Quote request",
    "Conte o que você precisa e respondemos em até um dia útil.": "Tell us what you need and we will reply within one business day.",
    "Seu nome": "Your name",
    "Empresa": "Company",
    "Email": "Email",
    "Telefone": "Phone",
    "Arquivos que ajudem a entender o pedido": "Files that help us understand the request",
    "O que você precisa?": "What do you need?",
    "Site\nCampanha\nIdentidade visual\nRedes sociais": "Website\nCampaign\nBrand identity\nSocial media",
    "Detalhes": "Details",
    "Briefing da padaria.txt": "Bakery briefing.txt",
    "Guia da marca da agência.txt": "Agency brand guide.txt",
    "Aqui você acompanha o que estamos fazendo e fala com a equipe.": (
        "Here you follow what we are working on and talk to the team."
    ),
    "Site novo da padaria": "The bakery's new website",
    "O site com o cardápio e as encomendas pela internet, das primeiras telas até entrar no ar.": (
        "The website with the menu and online orders, from the first screens until it goes live."
    ),
    "Relatório de outubro": "October report",
    "Como foram as redes do café no mês.": "How the coffee shop's social media did in the month.",
    "Oi, Marta! Subimos o resumo do que combinamos. Falta alguma coisa?": (
        "Hi, Marta! We uploaded a summary of what we agreed on. Is anything missing?"
    ),
    "Está ótimo! Só faltou o pão de fermentação natural, que sai aos sábados.": (
        "It looks great! Only the sourdough bread is missing, which we bake on Saturdays."
    ),
    "Reunião de equipe": "Team meeting",
    "Briefing com a padaria": "Briefing with the bakery",
    "Padaria Pão Quente, centro": "Warm Loaf Bakery, downtown",
    "Sessão de fotos da ótica": "Optician photo shoot",
    "Dentista": "Dentist",
    "Apresentação do encarte": "Flyer presentation",
    "Clientes": "Clients",
    "Fornecedores": "Suppliers",
    "Padaria Pão Quente": "Warm Loaf Bakery",
    "Clínica Sorriso": "Smile Clinic",
    "Pet Shop Patas": "Paws Pet Shop",
    "Café Grão": "Bean Café",
    "Gráfica Ponto": "Dot Print Shop",
    "Proprietária": "Owner",
    "Gerente de marketing": "Marketing manager",
    "Sócia": "Partner",
    "Sócio": "Partner",
    "Fornecedor dos encartes e folhetos.": "Supplier of the flyers and leaflets.",
    "Oi, Marta!\n\nSegue o link da primeira versão do layout. Podemos conversar esta semana?": (
        "Hi, Marta!\n\nHere is the link to the first version of the layout. Can we talk this week?"
    ),
    "Oi, Ana!\n\nAdorei as cores. Só queria a foto dos pães maior na página inicial. Podemos fazer o briefing aqui na padaria?": (
        "Hi, Ana!\n\nI love the colors. I'd just like the bread photo bigger on the home page. Can we do the briefing here at the bakery?"
    ),
    "Proposta (R$)": "Proposal (US$)",
    INSTRUCOES_DA_REVISAO: """Before it goes to the client:
- check the copy and the prices
- put everything in a single link

No answer in 2 days? Call them.""",
    "Origem": "Source",
    "Indicação": "Referral",
    "Segmento": "Industry",
    "Alimentação": "Food",
    "Saúde": "Health",
    "Animais": "Pets",
    "Fim do contrato": "Contract ends",
    "Instagram": "Instagram",
    "Link dos arquivos": "Files link",
    "Aprovado pelo cliente": "Approved by the client",
    "Designer": "Designer",
    "Publicar os posts da semana": "Publish the week's posts",
    "Enviar o relatório do mês": "Send the monthly report",
    "Comercial": "Sales",
    "Contatos": "Leads",
    "Reunião marcada": "Meeting booked",
    "Proposta enviada": "Proposal sent",
    "Fechado": "Won",
    "Produção": "Production",
    "Briefing": "Briefing",
    "Criação": "Design",
    "Direção": "Management",
    "Revisão do cliente": "Client review",
    "Entregue": "Delivered",
    "Padaria Pão Quente: site novo": "Warm Loaf Bakery: new website",
    "Clínica Sorriso: campanha de verão": "Smile Clinic: summer campaign",
    "Ótica Visão: redes sociais": "Clear View Optics: social media",
    "Academia Ritmo: identidade visual": "Rhythm Gym: brand identity",
    "Pet Shop Patas: loja virtual": "Paws Pet Shop: online store",
    "Escola Saber: folheto de matrículas": "Bright School: enrollment flyer",
    "Restaurante Brasa: cardápio digital": "Ember Grill: digital menu",
    "Livraria Página: newsletter": "Page Bookshop: newsletter",
    "Floricultura Ipê: fotos de produto": "Bloom Florist: product photos",
    "Café Grão: relatório mensal": "Bean Café: monthly report",
    "Mercado Bom Preço: encarte": "Fair Price Market: weekly flyer",
    "Cliente de exemplo.": "Example client.",
    "Cliente mandou as fotos da vitrine. Começo a criação amanhã.": "The client sent the shop window photos. I'll start the design tomorrow.",
    "Montar o mapa do site": "Draft the sitemap",
    "Aprovar o layout com o cliente": "Get the client to approve the layout",
    "Reunião de briefing": "Briefing meeting",
    "Página de contato": "Contact page",
    "Revisar a proposta com o cliente": "Go over the proposal with the client",
    "Renovar o domínio da agência": "Renew the agency's domain",
    "Ligar para o Renato sobre a proposta": "Call Renato about the proposal",
    "Separar as fotos do encarte": "Pick the photos for the flyer",
    "Fechou: vai para a produção": "Won: on to production",
    "Agendar o briefing": "Schedule the briefing",
    "Café Grão: cardápio novo": "Bean Café: new menu",
    "Ótica Visão: posts de setembro": "Clear View Optics: September posts",
    "Livraria Página: marcadores de livro": "Page Bookshop: bookmarks",
    "Mercado Bom Preço: encarte de aniversário": "Fair Price Market: anniversary flyer",
    "Floricultura Ipê: catálogo de buquês": "Bloom Florist: bouquet catalog",
    "Academia Ritmo: cartazes da recepção": "Rhythm Gym: front desk posters",
    "Café Grão: relatório de setembro": "Bean Café: September report",
    "Pet Shop Patas: posts de banho e tosa": "Paws Pet Shop: grooming posts",
    "Escola Saber: site das férias": "Bright School: holiday camp website",
    "Ótica Visão: posts de outubro": "Clear View Optics: October posts",
    "Café Grão: relatório de outubro": "Bean Café: October report",
    "Floricultura Ipê: vitrine de primavera": "Bloom Florist: spring window",
    "Mercado Bom Preço: placas das gôndolas": "Fair Price Market: shelf signs",
    "Ótica Visão: posts de novembro": "Clear View Optics: November posts",
    "Café Grão: relatório de novembro": "Bean Café: November report",
    "Livraria Página: vitrine de Natal": "Page Bookshop: Christmas window",
    "Proposta enviada. O Renato responde até sexta.": "Proposal sent. Renato will answer by Friday.",
    "Cobrar o retorno do cliente": "Chase the client's feedback",
    "Briefing aprovado: começa a criação": "Briefing approved: design starts",
    "Reunião com o cliente": "Meeting with the client",
    "Escrever o briefing": "Write the briefing",
    "Aprovar o briefing com o cliente": "Get the client to approve the briefing",
    "Mapa do site e textos": "Site map and copy",
    "Layout da página inicial": "Home page layout",
    "Ajustes no layout": "Layout tweaks",
    "Página do cardápio": "Menu page",
    "Fotos dos arranjos": "Photos of the arrangements",
    "Posts da semana": "The week's posts",
    "Respostas aos comentários": "Replies to comments",
    "Relatório do mês": "Monthly report",
    "Proposta da loja virtual": "Online store proposal",
    "Textos do encarte": "Flyer copy",
    "Revisão com o cliente": "Review with the client",
    "Proposta da campanha": "Campaign proposal",
    "Revisar o layout com a Bia": "Review the layout with Bia",
    "Visão da agência": "Agency overview",
    "Cards atrasados": "Late cards",
    "Propostas em aberto": "Open proposals",
    "Tempo de produção": "Production time",
    "Projetos entregues por semana": "Projects delivered per week",
    "Produção por coluna": "Production by column",
    "Cards por líder": "Cards by lead",
    "Vencem nos próximos 7 dias": "Due in the next 7 days",
    "Meus cards": "My cards",
    "Meus cards em aberto": "My open cards",
}


class Command(BaseCommand):
    help = "Cria a organização de exemplo (só com DEBUG=True). Rode de novo para recriá-la do zero."

    def add_arguments(self, parser):
        parser.add_argument(
            "--idioma", choices=["pt-br", "en"], default="pt-br", help="Idioma dos nomes, cards e tarefas de exemplo."
        )

    def handle(self, *args, idioma, **options):
        if not settings.DEBUG:
            raise CommandError("Os dados de exemplo só podem ser criados com DEBUG=True.")
        self.t = (lambda texto: EM_INGLES[texto]) if idioma == "en" else (lambda texto: texto)
        with transaction.atomic():
            criado = self._criar()
        self._automacoes(*criado)
        self._grupo_pronto(criado[0], criado[1])
        self._campos(criado[0], criado[1])
        self._nova_descricao(criado[0])
        self._contatos(criado[0], criado[1])
        self._formulario(criado[0], criado[2])
        self._atendimento(criado[0], criado[2])
        self._arquivos(criado[0], criado[1])
        self._portal(criado[0], criado[1], criado[2])
        self._agenda(criado[0], criado[1])
        self._recorrencia(criado[0], criado[1])
        self._horas(criado[0], criado[1])
        self._cronograma(criado[0])
        self._indicadores(criado[0], criado[1])
        self._internos(criado[0], criado[1])
        if apps.is_installed("notificacoes"):
            from notificacoes.models import Notificacao

            # building the demo is nobody's news: no emails about it
            Notificacao.objects.filter(organizacao=criado[0]).delete()
        self.stdout.write(self.style.SUCCESS(f"Organização de exemplo criada. Entre com {EMAIL_DE_EXEMPLO}."))
        self.stdout.write("A senha de todas as contas de exemplo está em SENHA_DE_EXEMPLO, neste comando.")

    def _internos(self, organizacao, ana):
        """The flows of the agency's own work, last so that the clients' cards keep the first numbers."""
        t, hoje = self.t, timezone.localdate()
        direcao = organizacao.equipes.filter(nome=t("Direção")).first()
        for nome, cor, colunas, cards in INTERNOS:
            fluxo = servicos.criar_fluxo(
                organizacao, t(nome), ana, colunas=[t(coluna) for coluna in colunas], categoria=t("Interno"), cor=cor, privado=True
            )
            if direcao is not None and nome == "Financeiro":
                fluxo.equipes.add(direcao)
            etapas = list(fluxo.colunas.all())
            for titulo, etapa, prazo in cards:
                card = servicos.criar_card(organizacao, t(titulo), ana, coluna=etapas[etapa])
                if prazo is not None:
                    servicos.editar_card(card, ana, prazo=hoje + timedelta(days=prazo))

    def _criar(self):
        Organizacao.objects.filter(slug="exemplo").delete()
        modelo = get_user_model()
        modelo.objects.filter(email__endswith="@exemplo.cardume.test").delete()

        t = self.t
        organizacao = Organizacao.objects.create(nome=t("Agência Maré (exemplo)"), slug="exemplo")
        pessoas = {}
        for email, nome, papel in PESSOAS:
            usuario = modelo.objects.create_user(email=email, password=SENHA_DE_EXEMPLO, nome=nome)
            Membro.objects.create(organizacao=organizacao, usuario=usuario, papel=papel)
            pessoas[nome] = usuario
        ana = pessoas["Ana Souza"]
        for nome, da_equipe in EQUIPES_DA_AGENCIA:
            salvar_equipe(organizacao, t(nome), [pessoas[pessoa] for pessoa in da_equipe], por=ana)
        tags = {nome: servicos.criar_tag(organizacao, t(nome), cor) for nome, cor in TAGS}

        comercial = servicos.criar_fluxo(
            organizacao,
            t("Comercial"),
            ana,
            colunas=[t(nome) for nome in ("Contatos", "Reunião marcada", "Proposta enviada", "Fechado")],
            categoria=t("Clientes"),
        )
        producao = servicos.criar_fluxo(
            organizacao,
            t("Produção"),
            ana,
            colunas=[t(nome) for nome in ("Briefing", "Criação", "Revisão do cliente", "Entregue")],
            categoria=t("Clientes"),
        )
        producao.membros.add(pessoas["Dora Ramos"])
        colunas_comercial = list(comercial.colunas.all())
        colunas_producao = list(producao.colunas.all())
        proposta = colunas_comercial[2]
        proposta.limite_wip = 3
        proposta.save()
        reuniao = colunas_comercial[1]
        reuniao.tempo_estimado_horas = 120
        reuniao.save()
        revisao = colunas_producao[2]
        revisao.tempo_estimado_horas = 48
        revisao.responsavel = pessoas["Bia Lima"]
        revisao.instrucoes = t(INSTRUCOES_DA_REVISAO)
        revisao.save()

        hoje = timezone.localdate()
        cards = {}
        for titulo, no_comercial, na_producao, lider, nomes_de_tags, prazo in CARDS:
            card = cards[titulo] = servicos.criar_card(organizacao, t(titulo), ana, coluna=colunas_comercial[no_comercial])
            if na_producao is not None:
                vinculo = servicos.vincular_card(card, colunas_producao[0], ana)
                if na_producao:
                    servicos.mover_card(vinculo, colunas_producao[na_producao], ana)
            servicos.editar_card(
                card,
                ana,
                lider=pessoas.get(lider),
                equipe=[pessoas[nome] for nome in (lider, *EQUIPES.get(titulo, [])) if nome],
                tags=[tags[nome] for nome in nomes_de_tags],
                prazo=hoje + timedelta(days=prazo) if prazo is not None else None,
                descricao=f"{t('Cliente de exemplo.')} {t(titulo).split(':')[1].strip().capitalize()}.",
            )

        site = cards["Padaria Pão Quente: site novo"]
        servicos.comentar(site, pessoas["Bia Lima"], t("Cliente mandou as fotos da vitrine. Começo a criação amanhã."))
        briefing = servicos.criar_grupo_de_tarefas(site, t("Briefing"))
        no_site = servicos.criar_grupo_de_tarefas(site, t("Site"))
        servicos.criar_tarefa(
            organizacao, t("Montar o mapa do site"), ana, card=site, responsavel=pessoas["Bia Lima"], prazo=hoje,
            grupo=no_site, tags=[tags["Site"]],
        )
        servicos.criar_tarefa(
            organizacao, t("Escrever os textos das páginas"), ana, card=site, responsavel=pessoas["Bia Lima"],
            prazo=hoje + timedelta(days=5), grupo=no_site,
        )
        servicos.criar_tarefa(
            organizacao, t("Aprovar o layout com o cliente"), ana, card=site, responsavel=pessoas["Bia Lima"],
            prazo=hoje + timedelta(days=1), hora=time(15), grupo=no_site, marco=True,
        )
        feita = servicos.criar_tarefa(
            organizacao, t("Reunião de briefing"), ana, card=site, responsavel=ana, grupo=briefing
        )
        servicos.concluir_tarefa(feita, ana)
        servicos.criar_card(organizacao, t("Página de contato"), ana, card_pai=site)

        clinica = cards["Clínica Sorriso: campanha de verão"]
        servicos.comentar(clinica, ana, t("Proposta enviada. O Renato responde até sexta."))
        servicos.alterar_status(clinica, Card.Status.AGUARDANDO, ana)
        petshop = cards["Pet Shop Patas: loja virtual"]
        servicos.criar_tarefa(
            organizacao,
            t("Revisar a proposta com o cliente"),
            ana,
            card=petshop,
            responsavel=ana,
            prazo=hoje - timedelta(days=1),
            prioridade=Tarefa.Prioridade.URGENTE,
            tags=[tags["Cliente novo"]],
        )
        for titulo, card in (
            ("Ligar para o Renato sobre a proposta", "Clínica Sorriso: campanha de verão"),
            ("Separar as fotos do encarte", "Mercado Bom Preço: encarte"),
        ):
            servicos.criar_tarefa(organizacao, t(titulo), ana, card=cards[card], responsavel=ana, prazo=hoje)
        servicos.criar_tarefa(
            organizacao, t("Renovar o domínio da agência"), ana, responsavel=ana, prazo=hoje + timedelta(days=4)
        )
        revisao_vinculo = cards["Ótica Visão: redes sociais"].vinculos.get(fluxo=producao)
        revisao_vinculo.entrou_na_coluna_em = timezone.now() - timedelta(days=5)
        revisao_vinculo.save(update_fields=["entrou_na_coluna_em"])
        revisao_vinculo.card.eventos.filter(fluxo=producao, tipo=Evento.Tipo.MOVIDO).update(
            quando=revisao_vinculo.entrou_na_coluna_em
        )
        # cards nobody has touched for days, for the color signals
        for titulo, dias in (("Academia Ritmo: identidade visual", 4), ("Escola Saber: folheto de matrículas", 8)):
            antes = timezone.now() - timedelta(days=dias)
            card = cards[titulo]
            card.eventos.update(quando=antes)
            card.vinculos.update(entrou_no_fluxo_em=antes, entrou_na_coluna_em=antes)
            Card.objects.filter(pk=card.pk).update(criado_em=antes)
        self._historico(organizacao, pessoas, tags, colunas_comercial, colunas_producao, cards)

        return organizacao, ana, colunas_comercial, revisao, colunas_producao

    def _historico(self, organizacao, pessoas, tags, colunas_comercial, colunas_producao, cards):
        """Three months of finished work for the reports. Each card goes through the columns with its moves dated in
        the past, is finished a couple of hours after delivery and leaves the flows, so the boards show only today's
        work. The cards above also get the day they entered each flow moved back, so they did not all start today."""
        agora = timezone.now()

        def datar(card, momento):
            # the lines the last step wrote are the only ones dated after `agora`
            card.eventos.filter(quando__gte=agora).update(quando=momento)

        comerciais = iter(NO_COMERCIAL)
        for indice, ((titulo, pelo_comercial, lider, nomes_de_tags), (dias, briefing, criacao, revisao)) in enumerate(
            zip(HISTORICO, ENTREGAS, strict=True)
        ):
            entregue = agora - timedelta(days=dias, hours=indice * 5 % 9)
            na_producao = [
                entregue - timedelta(days=briefing + criacao + revisao),
                entregue - timedelta(days=criacao + revisao),
                entregue - timedelta(days=revisao),
                entregue,
            ]
            no_comercial = []
            if pelo_comercial:
                contato, reuniao, proposta = next(comerciais)
                fechado = na_producao[0]
                no_comercial = [
                    fechado - timedelta(days=contato + reuniao + proposta),
                    fechado - timedelta(days=reuniao + proposta),
                    fechado - timedelta(days=proposta),
                    fechado,
                ]
            pessoa = pessoas[lider]
            colunas = colunas_comercial if pelo_comercial else colunas_producao
            momentos = no_comercial or na_producao
            card = servicos.criar_card(organizacao, self.t(titulo), pessoa, coluna=colunas[0])
            servicos.editar_card(card, pessoa, lider=pessoa, equipe=[pessoa], tags=[tags[nome] for nome in nomes_de_tags])
            datar(card, momentos[0])
            if pelo_comercial:
                vinculo = card.vinculos.get()
                for coluna, momento in zip(colunas_comercial[1:], no_comercial[1:], strict=True):
                    servicos.mover_card(vinculo, coluna, pessoa)
                    datar(card, momento)
                servicos.vincular_card(card, colunas_producao[0], pessoa)
                datar(card, na_producao[0])
            vinculo = card.vinculos.get(fluxo=colunas_producao[0].fluxo)
            for coluna, momento in zip(colunas_producao[1:], na_producao[1:], strict=True):
                servicos.mover_card(vinculo, coluna, pessoa)
                datar(card, momento)
            fim = entregue + timedelta(hours=2)
            servicos.alterar_status(card, Card.Status.FINALIZADO, pessoa)
            for vinculo in card.vinculos.all():
                servicos.desvincular_card(vinculo, pessoa)
            datar(card, fim)
            Card.objects.filter(pk=card.pk).update(criado_em=momentos[0], finalizado_em=fim)

        for indice, card in enumerate(cards.values()):
            antes = agora - timedelta(days=3 + indice * 2, hours=indice * 3 % 7)
            for vinculo in card.vinculos.all():
                if vinculo.entrou_no_fluxo_em < antes:
                    continue  # never move a date forward
                card.eventos.filter(fluxo=vinculo.fluxo, tipo=Evento.Tipo.VINCULADO).update(quando=antes)
                vinculo.entrou_no_fluxo_em = antes
                vinculo.save(update_fields=["entrou_no_fluxo_em"])
            card.eventos.filter(tipo=Evento.Tipo.CRIADO, quando__gte=antes).update(quando=antes)
            Card.objects.filter(pk=card.pk, criado_em__gt=antes).update(criado_em=antes)

    def _automacoes(self, organizacao, ana, colunas_comercial, revisao, colunas_producao):
        """After the commit, so the signals of the cards created above do not reach them."""
        # the automations module comes with Cardume but an installation may leave it out (MODULOS)
        if apps.is_installed("automacoes"):
            from automacoes.models import Automacao

            t = self.t
            Automacao.objects.create(
                organizacao=organizacao,
                coluna=colunas_comercial[3],
                nome=t("Fechou: vai para a produção"),
                acoes={
                    "vincular_a": colunas_producao[0].pk,
                    "tarefa": {"titulo": t("Agendar o briefing"), "responsavel": "lider", "prazo_em_dias": 2},
                },
                criada_por=ana,
            )
            Automacao.objects.create(
                organizacao=organizacao,
                coluna=revisao,
                nome=t("Cobrar o retorno do cliente"),
                atraso_em_minutos=2 * 24 * 60,
                contagem=Automacao.Contagem.DIAS_UTEIS,
                condicoes={"status": "aberto"},
                acoes={
                    "tarefa": {"titulo": t("Cobrar o retorno do cliente"), "responsavel": "lider", "prazo_em_dias": 0}
                },
                criada_por=ana,
            )
            # the task it waits for is in the ready-made group below
            Automacao.objects.create(
                organizacao=organizacao,
                coluna=colunas_producao[0],
                nome=t("Briefing aprovado: começa a criação"),
                gatilho=Automacao.Gatilho.TAREFA_CONCLUIDA,
                condicoes={"tarefa": t("Aprovar o briefing com o cliente")},
                acoes={"mover_para": colunas_producao[1].pk},
                criada_por=ana,
            )

    def _grupo_pronto(self, organizacao, ana):
        if not apps.is_installed("modelos"):
            return
        from modelos import grupos

        t = self.t
        tarefas = [
            {"titulo": t("Reunião com o cliente"), "do_lider": True, "prazo_em_dias": 2},
            {"titulo": t("Escrever o briefing"), "do_lider": True, "prazo_em_dias": 4},
            {"titulo": t("Aprovar o briefing com o cliente"), "do_lider": True, "prazo_em_dias": 6, "marco": True},
        ]
        grupos.salvar(organizacao, t("Briefing"), tarefas, por=ana)

    def _campos(self, organizacao, ana):
        """Custom fields on both flows, filled on some cards (not on the idle ones, which a change would wake)."""
        if not apps.is_installed("campos"):
            return
        from decimal import Decimal

        from campos import servicos as campos
        from campos.models import Campo, Opcao

        t = self.t
        comercial, producao = organizacao.fluxos.order_by("pk")
        cards = {card.numero: card for card in organizacao.cards.all()}
        pessoas = {pessoa.nome: pessoa for pessoa in get_user_model().objects.filter(participacoes__organizacao=organizacao)}

        def campo(fluxo, nome, tipo, opcoes=(), **outros):
            criado = Campo.objects.create(organizacao=organizacao, fluxo=fluxo, nome=t(nome), tipo=tipo, **outros)
            return criado, {opcao: Opcao.objects.create(campo=criado, nome=t(opcao)) for opcao in opcoes}

        valor, _ = campo(comercial, "Proposta (R$)", Campo.Tipo.NUMERO, no_quadro=True, somar=True, ordem=1)
        origem, origens = campo(
            comercial, "Origem", Campo.Tipo.LISTA, ("Indicação", "Site", "Instagram"), ordem=2
        )
        arquivos, _ = campo(producao, "Link dos arquivos", Campo.Tipo.LINK, ordem=1)
        aprovado, _ = campo(producao, "Aprovado pelo cliente", Campo.Tipo.SIM_NAO, no_quadro=True, ordem=2)
        designer, _ = campo(producao, "Designer", Campo.Tipo.PESSOA, ordem=3)

        no_comercial = {
            1: (9800, "Indicação"), 2: (4800, "Indicação"), 3: (3200, "Instagram"), 5: (12500, "Site"),
            7: (None, "Instagram"), 8: (1900, "Instagram"), 9: (2400, "Indicação"), 10: (1500, "Indicação"),
            11: (2700, "Site"),
        }
        for numero, (quanto, de_onde) in no_comercial.items():
            valores = {valor: Decimal(quanto)} if quanto is not None else {}
            valores[origem] = origens[de_onde]
            campos.salvar_valores(cards[numero], valores, ana)
        campos.salvar_valores(
            cards[1],
            {arquivos: "https://arquivos.example.com/padaria", designer: pessoas["Bia Lima"]},
            pessoas["Bia Lima"],
        )
        campos.salvar_valores(cards[3], {aprovado: False, designer: pessoas["Caio Prado"]}, pessoas["Caio Prado"])
        campos.salvar_valores(cards[10], {aprovado: True}, ana)

    def _recorrencia(self, organizacao, ana):
        """Tasks that repeat: the agency's domain every year, a client's posts every week and its report every month."""
        if not apps.is_installed("recorrencia"):
            return
        from recorrencia import servicos as recorrencia
        from recorrencia.models import Recorrencia

        t = self.t
        hoje = timezone.localdate()
        Unidade = Recorrencia.Unidade
        caio = get_user_model().objects.get(email="caio@exemplo.cardume.test")
        cards = {card.numero: card for card in organizacao.cards.filter(numero__in=[3, 10])}
        dominio = Tarefa.objects.get(organizacao=organizacao, titulo=t("Renovar o domínio da agência"))
        recorrencia.repetir(dominio, Unidade.ANO, 1)
        for numero, titulo, dias, unidade in (
            (3, "Publicar os posts da semana", 3, Unidade.SEMANA),
            (10, "Enviar o relatório do mês", 6, Unidade.MES),
        ):
            tarefa = servicos.criar_tarefa(
                organizacao, t(titulo), ana, card=cards[numero], responsavel=caio, prazo=hoje + timedelta(days=dias)
            )
            recorrencia.repetir(tarefa, unidade, 1)

    def _cronograma(self, organizacao):
        """The planned start of three production cards, so their bars in the Gantt view start where the work does;
        card #10, without a due date, stays out of the chart."""
        if not apps.is_installed("cronograma"):
            return
        from cronograma.models import Inicio

        hoje = timezone.localdate()
        for numero, dias in ((1, -10), (3, -14), (11, 1)):
            card = Card.objects.get(organizacao=organizacao, numero=numero)
            if card.prazo and hoje + timedelta(days=dias) <= card.prazo:
                Inicio.objects.create(card=card, data=hoje + timedelta(days=dias))

    def _indicadores(self, organizacao, ana):
        """A dashboard shared with the agency, with one indicator of each type, and one only Ana sees."""
        if not apps.is_installed("indicadores"):
            return
        from indicadores import servicos as indicadores
        from indicadores.models import Indicador

        t = self.t
        comercial = Fluxo.objects.get(organizacao=organizacao, nome=t("Comercial"))
        producao = Fluxo.objects.get(organizacao=organizacao, nome=t("Produção"))
        tipo, agrupar, metade = Indicador.Tipo, Indicador.Agrupar, Indicador.Largura.METADE
        painel = indicadores.criar_painel(organizacao, t("Visão da agência"), ana, compartilhado=True)
        for campos in (
            {"tipo": tipo.NUMERO, "titulo": t("Cards atrasados"), "prazo": Indicador.Prazo.ATRASADOS},
            {"tipo": tipo.NUMERO, "titulo": t("Propostas em aberto"), "fluxo": comercial},
            {"tipo": tipo.LEAD_TIME, "titulo": t("Tempo de produção"), "fluxo": producao, "status": ""},
            {"tipo": tipo.VAZAO, "titulo": t("Projetos entregues por semana"), "fluxo": producao, "status": "", "largura": metade},
            {"tipo": tipo.AGRUPADO, "titulo": t("Produção por coluna"), "fluxo": producao, "agrupar_por": agrupar.COLUNA, "largura": metade},
            {"tipo": tipo.AGRUPADO, "titulo": t("Cards por líder"), "agrupar_por": agrupar.LIDER, "largura": metade},
            {"tipo": tipo.LISTA, "titulo": t("Vencem nos próximos 7 dias"), "prazo": Indicador.Prazo.SEMANA, "largura": metade},
        ):
            indicadores.salvar_indicador(Indicador(painel=painel, **campos), ana)
        meu = indicadores.criar_painel(organizacao, t("Meus cards"), ana, compartilhado=False)
        indicadores.salvar_indicador(
            Indicador(
                painel=meu, tipo=tipo.LISTA, titulo=t("Meus cards em aberto"), lider=Indicador.Lider.EU,
                largura=Indicador.Largura.INTEIRA,
            ),
            ana,
        )

    def _horas(self, organizacao, ana):
        """Three weeks of hours on the production and sales cards, one of them corrected by Ana, the hours planned
        for three cards and Ana's timer running on card #1. The module is off by default, so the demo turns it on."""
        if not apps.is_installed("horas"):
            return
        from horas import servicos as horas

        organizacao.estado_dos_modulos["horas"] = True
        organizacao.save(update_fields=["estado_dos_modulos"])
        t = self.t
        modelo = get_user_model()
        bia = modelo.objects.get(email="bia@exemplo.cardume.test")
        caio = modelo.objects.get(email="caio@exemplo.cardume.test")
        cards = {card.numero: card for card in organizacao.cards.filter(numero__in=[1, 2, 3, 5, 9, 10, 11])}
        hoje = timezone.localdate()
        dias, dia = [], hoje
        while len(dias) < 15:
            if dia.weekday() < 5:
                dias.append(dia)
            dia -= timedelta(days=1)
        dias.reverse()
        site = ("Mapa do site e textos", "Layout da página inicial", "Ajustes no layout", "Página do cardápio")
        posts = ("Posts da semana", "Respostas aos comentários")
        encarte = ("Textos do encarte", "Revisão com o cliente")
        corrigir = None
        for indice, dia in enumerate(dias):
            # (person, card, minutes, what they did); zero minutes: nothing that day
            do_dia = [
                (bia, 1, (240, 180, 300, 150, 210)[indice % 5], site[indice % 4]),
                (bia, 9, 60 if indice % 3 == 0 else 0, "Fotos dos arranjos"),
                (caio, 3, (120, 90, 150, 120, 60)[indice % 5], posts[indice % 2]),
                (caio, 10, 120 if indice % 5 == 4 else 0, "Relatório do mês"),
                (caio, 5, 90 if indice % 4 == 1 else 0, "Proposta da loja virtual"),
                (ana, 11, (90, 60, 120, 0, 60)[indice % 5], encarte[indice % 2]),
                (ana, 2, 60 if indice % 5 == 3 else 0, "Proposta da campanha"),
            ]
            for pessoa, numero, minutos, descricao in do_dia:
                if minutos:
                    registro = horas.registrar(cards[numero], pessoa, dia, minutos, t(descricao))
                    corrigir = corrigir or (registro if pessoa == caio else None)
        # Caio wrote down 2h for his first day of posts; Ana knows it was 1h30
        horas.corrigir(corrigir, ana, corrigir.dia, 90, corrigir.descricao)
        for numero, previstas in ((1, 60), (3, 24), (11, 20)):
            horas.prever(cards[numero], previstas * 60, ana)
        membro = organizacao.membros.get(usuario=ana)
        horas.iniciar(membro, cards[1], t("Revisar o layout com a Bia"))
        membro.cronometro.inicio = timezone.now() - timedelta(minutes=25)
        membro.cronometro.save(update_fields=["inicio"])

    def _nova_descricao(self, organizacao):
        """After the commit, so the first description is already saved: Bia rewrites card #1's description, which
        the description versions module (when installed) keeps as a second version."""
        bia = get_user_model().objects.get(email="bia@exemplo.cardume.test")
        site = organizacao.cards.get(numero=1)
        servicos.editar_card(site, bia, descricao=self.t("Cliente de exemplo. Site novo, com o cardápio e encomendas pela internet."))

    def _contatos(self, organizacao, ana):
        """The clients behind some cards, each a company with a person to talk to, and a supplier."""
        if not apps.is_installed("contatos"):
            return
        from contatos import servicos as contatos
        from contatos.models import CampoDeContato, Contato, Mensagem, OpcaoDeContato

        t = self.t
        # the agency's own fields for its clients
        segmento = CampoDeContato.objects.create(
            organizacao=organizacao, nome=t("Segmento"), tipo=CampoDeContato.Tipo.LISTA, na_lista=True, ordem=1
        )
        contrato = CampoDeContato.objects.create(
            organizacao=organizacao, nome=t("Fim do contrato"), tipo=CampoDeContato.Tipo.DATA, ordem=2
        )
        segmentos = {
            nome: OpcaoDeContato.objects.create(campo=segmento, nome=t(nome)) for nome in ("Alimentação", "Saúde", "Animais")
        }
        clientes = contatos.criar_grupo(organizacao, t("Clientes"))
        fornecedores = contatos.criar_grupo(organizacao, t("Fornecedores"))
        cards = {card.numero: card for card in organizacao.cards.filter(numero__in=[1, 2, 5, 10])}
        for empresa, ramo, meses, pessoa, cargo, email, numero in (
            ("Padaria Pão Quente", "Alimentação", 11, "Marta Lopes", "Proprietária", "marta@paoquente.example", 1),
            ("Clínica Sorriso", "Saúde", 5, "Renato Alves", "Gerente de marketing", "renato@clinicasorriso.example", 2),
            ("Pet Shop Patas", "Animais", 8, "Júlia Prado", "Sócia", "julia@petshoppatas.example", 5),
            ("Café Grão", "Alimentação", 3, "Davi Rocha", "Sócio", "davi@cafegrao.example", 10),
        ):
            da_empresa = contatos.criar_contato(
                organizacao, {"tipo": Contato.Tipo.EMPRESA, "nome": t(empresa)}, [clientes],
                {segmento: segmentos[ramo], contrato: timezone.localdate() + timedelta(days=30 * meses)},
            )
            alguem = contatos.criar_contato(
                organizacao, {"nome": pessoa, "empresa": da_empresa, "cargo": t(cargo), "email": email}, [clientes]
            )
            for contato in (da_empresa, alguem):
                contatos.vincular(cards[numero], contato, ana)
            if numero == 1:
                marta = alguem
        # the bakery's first email, two days ago (written here, not sent: the demo emails nobody)
        card = cards[1]
        enviada = Mensagem.objects.create(
            organizacao=organizacao,
            card=card,
            direcao=Mensagem.Direcao.ENVIADA,
            assunto=card.titulo,
            corpo=t("Oi, Marta!\n\nSegue o link da primeira versão do layout. Podemos conversar esta semana?"),
            enviada_por=ana,
            message_id=make_msgid(domain="cardume.example"),
        )
        enviada.contatos.set([marta])
        quando = timezone.now() - timedelta(days=2, hours=3)
        Mensagem.objects.filter(pk=enviada.pk).update(enviada_em=quando)
        linha = servicos.registrar_no_card(card, ana, contatos.ENVIOU, assunto=card.titulo)
        type(linha).objects.filter(pk=linha.pk).update(quando=quando)
        contatos.criar_contato(
            organizacao,
            {
                "tipo": Contato.Tipo.EMPRESA,
                "nome": t("Gráfica Ponto"),
                "telefone": "(11) 3000-0000",
                "observacoes": t("Fornecedor dos encartes e folhetos."),
            },
            [fornecedores],
        )

    def _formulario(self, organizacao, colunas_comercial):
        """A public quote request form that drops its answers as cards in the first column of the sales flow."""
        if not apps.is_installed("formularios"):
            return
        from formularios.models import Formulario, Pergunta

        t = self.t
        Tipo = Pergunta.Tipo
        formulario = Formulario.objects.create(
            organizacao=organizacao,
            nome=t("Pedido de orçamento"),
            descricao=t("Conte o que você precisa e respondemos em até um dia útil."),
            coluna=colunas_comercial[0],
        )
        for ordem, (rotulo, tipo, obrigatoria, opcoes, titulo, destino) in enumerate(
            (
                ("Seu nome", Tipo.TEXTO, True, "", True, "contatos.nome"),
                ("Empresa", Tipo.TEXTO, False, "", False, "contatos.empresa"),
                ("Email", Tipo.EMAIL, True, "", False, "contatos.email"),
                ("Telefone", Tipo.TELEFONE, False, "", False, "contatos.telefone"),
                ("O que você precisa?", Tipo.LISTA, True, "Site\nCampanha\nIdentidade visual\nRedes sociais", False, ""),
                ("Detalhes", Tipo.PARAGRAFO, False, "", False, ""),
                ("Arquivos que ajudem a entender o pedido", Tipo.ARQUIVO, False, "", False, ""),
            )
        ):
            Pergunta.objects.create(
                formulario=formulario, rotulo=t(rotulo), tipo=tipo, obrigatoria=obrigatoria,
                opcoes=t(opcoes) if opcoes else "", titulo=titulo, destino=destino, ordem=ordem,
            )

    def _atendimento(self, organizacao, colunas_comercial):
        """The service inbox drops new conversations in the sales flow's first column, and the bakery has answered
        the agency's email on card #1 (yesterday)."""
        if not apps.is_installed("atendimento"):
            return
        from atendimento import servicos as atendimento
        from contatos.models import Contato, Mensagem

        caixa = atendimento.caixa_de(organizacao)
        caixa.coluna = colunas_comercial[0]
        caixa.save(update_fields=["coluna"])
        card = organizacao.cards.get(numero=1)
        enviada = card.mensagens.first()
        if enviada is None:
            return
        assunto = f"Re: {enviada.assunto}"
        recebida = Mensagem.objects.create(
            organizacao=organizacao,
            card=card,
            direcao=Mensagem.Direcao.RECEBIDA,
            assunto=assunto,
            corpo=self.t(
                "Oi, Ana!\n\nAdorei as cores. Só queria a foto dos pães maior na página inicial. Podemos fazer o briefing aqui na padaria?"
            ),
            message_id="<resposta-1@paoquente.example>",
        )
        recebida.contatos.set(Contato.objects.filter(organizacao=organizacao, email="marta@paoquente.example"))
        quando = timezone.now() - timedelta(days=1, hours=5)
        Mensagem.objects.filter(pk=recebida.pk).update(enviada_em=quando)
        linha = servicos.registrar_no_card(card, None, atendimento.RECEBEU, assunto=assunto)
        type(linha).objects.filter(pk=linha.pk).update(quando=quando)

    def _arquivos(self, organizacao, ana):
        """A briefing on card #1 and a brand guide of the agency, as small text files, and pictures on some card faces."""
        if not apps.is_installed("arquivos"):
            return
        from django.core.files.uploadedfile import SimpleUploadedFile

        from arquivos import servicos as arquivos

        t = self.t
        site = organizacao.cards.get(numero=1)
        bia = get_user_model().objects.get(email="bia@exemplo.cardume.test")
        briefing = "Padaria Pão Quente\n\n- Site com cardápio e encomendas\n- Fotos da vitrine\n"
        arquivos.enviar(organizacao, SimpleUploadedFile(t("Briefing da padaria.txt"), briefing.encode()), bia, card=site)
        guia = "Agência Maré\n\nCores, fontes e o uso do logo.\n"
        arquivos.enviar(organizacao, SimpleUploadedFile(t("Guia da marca da agência.txt"), guia.encode()), ana)
        for numero, nome, desenho in ((1, "Vitrine.png", padaria), (9, "Buquês.png", flores), (10, "Xícara.png", cafe)):
            envio = SimpleUploadedFile(t(nome), desenho(), content_type="image/png")
            arquivos.usar_na_capa(arquivos.enviar(organizacao, envio, bia, card=organizacao.cards.get(numero=numero)), bia)

    def _portal(self, organizacao, ana, colunas_comercial):
        """The bakery follows its site in the client portal: a message with a file from the team, and Marta's answer.
        The coffee shop has its report there, and Davi has not come in yet."""
        if not apps.is_installed("portal"):
            return
        from contatos.models import Contato
        from portal import servicos as portal
        from portal.models import Acesso, Novidade, Publicacao, Recado

        t = self.t
        organizacao.estado_dos_modulos["portal"] = True
        organizacao.save(update_fields=["estado_dos_modulos"])
        escolhas = portal.portal_de(organizacao)
        escolhas.coluna, escolhas.lider = colunas_comercial[0], ana
        escolhas.boas_vindas = t("Aqui você acompanha o que estamos fazendo e fala com a equipe.")
        escolhas.save()
        agora = timezone.now()
        for email, entrou_em in (("marta@paoquente.example", agora - timedelta(hours=4)), ("davi@cafegrao.example", None)):
            Acesso.objects.create(
                organizacao=organizacao, contato=Contato.objects.get(organizacao=organizacao, email=email), email=email,
                dado_por=ana, entrou_em=entrou_em,
            )
        bia = get_user_model().objects.get(email="bia@exemplo.cardume.test")
        producao = organizacao.fluxos.get(nome=t("Produção"))
        site, relatorio = organizacao.cards.get(numero=1), organizacao.cards.get(numero=10)
        portal.publicar(
            site, bia, titulo=t("Site novo da padaria"), fluxo=producao, mostrar_prazo=True,
            texto=t("O site com o cardápio e as encomendas pela internet, das primeiras telas até entrar no ar."),
        )
        portal.publicar(relatorio, ana, titulo=t("Relatório de outubro"), texto=t("Como foram as redes do café no mês."))
        layout = portal.escrever(
            site, bia, t("Oi, Marta! Subimos o resumo do que combinamos. Falta alguma coisa?"), list(site.arquivos.all()[:1])
        )
        resposta = portal.responder(
            Acesso.objects.get(email="marta@paoquente.example", organizacao=organizacao), site,
            t("Está ótimo! Só faltou o pão de fermentação natural, que sai aos sábados."),
        )
        Publicacao.objects.filter(card=site).update(publicada_em=agora - timedelta(days=1, hours=2))
        Recado.objects.filter(pk=layout.pk).update(criado_em=agora - timedelta(days=1))
        Recado.objects.filter(pk=resposta.pk).update(criado_em=agora - timedelta(hours=4))
        # the demo emails nobody
        Novidade.objects.filter(card__organizacao=organizacao).delete()

    def _agenda(self, organizacao, ana):
        """A week of events around today: a team meeting, a briefing and a shoot on cards, a private appointment of
        Ana's, and a past presentation."""
        if not apps.is_installed("agenda"):
            return
        from datetime import datetime, time

        from agenda.models import Compromisso

        t = self.t
        Usuario = get_user_model()
        bia = Usuario.objects.get(email="bia@exemplo.cardume.test")
        caio = Usuario.objects.get(email="caio@exemplo.cardume.test")
        hoje = timezone.localdate()

        def momento(dias, hora=0, minuto=0):
            return timezone.make_aware(datetime.combine(hoje + timedelta(days=dias), time(hora, minuto)))

        cards = {card.numero: card for card in organizacao.cards.filter(numero__in=[1, 3, 11])}
        for titulo, inicio, fim, dia_inteiro, card, local, privado, pessoas in (
            ("Reunião de equipe", momento(1, 9), momento(1, 9, 30), False, None, "", False, (ana, bia, caio)),
            ("Briefing com a padaria", momento(2, 10), momento(2, 11), False, cards[1], "Padaria Pão Quente, centro", False, (ana, bia)),
            ("Sessão de fotos da ótica", momento(5), momento(6), True, cards[3], "", False, (bia, caio)),
            ("Dentista", momento(3, 16), momento(3, 17), False, None, "", True, (ana,)),
            ("Apresentação do encarte", momento(-2, 14), momento(-2, 15), False, cards[11], "", False, (ana, caio)),
        ):
            compromisso = Compromisso.objects.create(
                organizacao=organizacao, titulo=t(titulo), inicio=inicio, fim=fim, dia_inteiro=dia_inteiro, card=card,
                local=t(local) if local else "", privado=privado, criado_por=ana,
            )
            compromisso.participantes.set(pessoas)
