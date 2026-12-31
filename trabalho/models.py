from django.conf import settings
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone, translation
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Equipe, Organizacao


class Cor(models.TextChoices):
    """The colors people pick from, for tags and for flows."""

    CINZA = "cinza", _("Cinza")
    AZUL = "azul", _("Azul")
    VERDE = "verde", _("Verde")
    AMARELO = "amarelo", _("Amarelo")
    LARANJA = "laranja", _("Laranja")
    VERMELHO = "vermelho", _("Vermelho")
    ROXO = "roxo", _("Roxo")
    ROSA = "rosa", _("Rosa")


class FluxoQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """Flows the member can see: all of them with "organizacao.ver_tudo" (admins); the public ones and their own
        with "fluxos.ver_publicos" (members); otherwise only their own (guests). Their own are the ones they are a
        member of, or one of their teams is."""
        fluxos = self.filter(organizacao_id=membro.organizacao_id)
        if membro.pode("organizacao.ver_tudo"):
            return fluxos
        participa = Exists(
            Fluxo.membros.through.objects.filter(fluxo_id=OuterRef("pk"), usuario_id=membro.usuario_id)
        ) | Exists(
            Fluxo.equipes.through.objects.filter(fluxo_id=OuterRef("pk"), equipe__pessoas=membro.usuario_id)
        )
        if not membro.pode("fluxos.ver_publicos"):
            return fluxos.filter(participa)
        return fluxos.filter(Q(privado=False) | participa)

    def com_favorito(self, membro):
        """Sets `favorito` on each flow: whether it is among the member's favorites."""
        favoritos = Fluxo.favoritado_por.through.objects.filter(fluxo_id=OuterRef("pk"), usuario_id=membro.usuario_id)
        return self.annotate(favorito=Exists(favoritos))


class Fluxo(models.Model):
    """A board of columns. Cards join it through a Vinculo (flow link), and a card can be in several flows."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="fluxos")
    nome = models.CharField(_("nome"), max_length=120)
    descricao = models.TextField(_("descrição"), blank=True)
    # free text: the flows with the same one stand together in the side menu, and there is nothing else to set up
    categoria = models.CharField(
        _("categoria"),
        max_length=60,
        blank=True,
        help_text=_("Junta os fluxos no menu. Escreva uma nova ou escolha uma que já existe, como Comercial ou RH."),
    )
    cor = models.CharField(
        _("cor"), max_length=10, choices=Cor.choices, default=Cor.CINZA, help_text=_("A cor do fluxo no menu.")
    )
    favoritado_por = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="fluxos_favoritos")
    privado = models.BooleanField(
        _("privado"), default=False, help_text=_("Só administradores, os membros e as equipes do fluxo veem um fluxo privado.")
    )
    membros = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="fluxos", verbose_name=_("membros do fluxo")
    )
    equipes = models.ManyToManyField(
        Equipe,
        blank=True,
        related_name="fluxos",
        verbose_name=_("equipes do fluxo"),
        help_text=_("Quem está na equipe vê o fluxo como um membro dele, e quem sair dela deixa de ver."),
    )
    arquivado = models.BooleanField(_("arquivado"), default=False)
    # codes of the modules turned off in this flow only, while they stay on in the organization's other flows
    modulos_desligados = models.JSONField(default=list, blank=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    objects = FluxoQuerySet.as_manager()

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Coluna(models.Model):
    class Tipo(models.TextChoices):
        ENTRADA = "entrada", _("Entrada")
        ANDAMENTO = "andamento", _("Andamento")
        FINALIZADO = "finalizado", _("Finalizado")

    fluxo = models.ForeignKey(Fluxo, on_delete=models.CASCADE, related_name="colunas")
    nome = models.CharField(_("nome"), max_length=80)
    tipo = models.CharField(_("tipo"), max_length=12, choices=Tipo.choices, default=Tipo.ANDAMENTO)
    ordem = models.PositiveIntegerField(_("ordem"), default=0)
    limite_wip = models.PositiveSmallIntegerField(
        _("limite de WIP"), null=True, blank=True, help_text=_("Quantos cards cabem na coluna ao mesmo tempo.")
    )
    tempo_estimado_horas = models.PositiveIntegerField(
        _("tempo estimado (horas)"),
        null=True,
        blank=True,
        help_text=_("Quanto tempo um card deve ficar na coluna."),
    )
    # people may take cards out of it and put them in order, but only what comes on its own puts one in
    sem_entrada_a_mao = models.BooleanField(_("sem entrada à mão"), default=False)
    # who looks after the stage, whoever leads each card: shown at its top and told when a card gets there
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("responsável pela coluna"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    instrucoes = models.TextField(_("instruções"), blank=True, max_length=3000)

    class Meta:
        ordering = ["ordem", "id"]

    def __str__(self):
        return f"{self.fluxo} › {self.nome}"


class Tag(models.Model):
    Cor = Cor

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="tags")
    nome = models.CharField(_("nome"), max_length=40)
    cor = models.CharField(_("cor"), max_length=10, choices=Cor.choices, default=Cor.CINZA)

    class Meta:
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="tag_unica_por_organizacao")]

    def __str__(self):
        return self.nome


class FiltroSalvoQuerySet(models.QuerySet):
    def de(self, membro):
        """The ones the member has at hand: their own and those shown to everybody."""
        return self.filter(Q(dono=None) | Q(dono=membro.usuario_id))


class FiltroSalvo(models.Model):
    """The filters of a flow's views, or of the page of all the cards (no flow), kept with a name (trabalho/filtros.py).
    It belongs to someone or, with no `dono`, to everybody who sees the flow."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="filtros_salvos")
    fluxo = models.ForeignKey(Fluxo, null=True, on_delete=models.CASCADE, related_name="filtros_salvos")
    dono = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE, related_name="+")
    nome = models.CharField(_("nome"), max_length=60)
    # a query string with the filters and nothing else
    consulta = models.CharField(max_length=500)

    objects = FiltroSalvoQuerySet.as_manager()

    class Meta:
        ordering = ["nome", "pk"]

    def __str__(self):
        return self.nome


class CardQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """Cards the member can see. Whoever takes part in a card (lead, team, creator) always sees it. Everyone else
        sees the non-secret cards that are in some flow visible to them, or in no flow at all."""
        cards = self.filter(organizacao_id=membro.organizacao_id)
        if membro.pode("organizacao.ver_tudo"):
            return cards
        usuario_id = membro.usuario_id
        na_equipe = Exists(Card.equipe.through.objects.filter(card_id=OuterRef("pk"), usuario_id=usuario_id))
        participa = Q(lider_id=usuario_id) | Q(criado_por_id=usuario_id) | na_equipe
        fluxos_visiveis = Fluxo.objects.visiveis_para(membro)
        em_fluxo_visivel = Exists(Vinculo.objects.filter(card_id=OuterRef("pk"), fluxo__in=fluxos_visiveis))
        sem_fluxo = ~Exists(Vinculo.objects.filter(card_id=OuterRef("pk")))
        if not membro.pode("fluxos.ver_publicos"):
            return cards.filter(participa | (Q(secreto=False) & em_fluxo_visivel))
        return cards.filter(participa | (Q(secreto=False) & (em_fluxo_visivel | sem_fluxo)))


class Card(models.Model):
    """The unit of work: a project, client, ticket or request."""

    class Status(models.TextChoices):
        ATIVO = "ativo", _("Ativo")
        # open, but it is somebody else's turn: the due date goes on counting, the time standing still does not
        AGUARDANDO = "aguardando", _("Aguardando")
        FINALIZADO = "finalizado", _("Finalizado")
        CANCELADO = "cancelado", _("Cancelado")

    # work not over yet
    ABERTOS = (Status.ATIVO, Status.AGUARDANDO)

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="cards")
    numero = models.PositiveIntegerField(_("número"), editable=False)
    titulo = models.CharField(_("título"), max_length=200)
    descricao = models.TextField(_("descrição"), blank=True)
    status = models.CharField(_("status"), max_length=12, choices=Status.choices, default=Status.ATIVO)
    secreto = models.BooleanField(
        _("secreto"),
        default=False,
        help_text=_("Só administradores e quem participa do card (líder, equipe, quem criou) o veem."),
    )
    lider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("líder"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cards_liderados",
    )
    equipe = models.ManyToManyField(
        settings.AUTH_USER_MODEL, verbose_name=_("equipe"), blank=True, related_name="cards_em_equipe"
    )
    tags = models.ManyToManyField(Tag, verbose_name=_("tags"), blank=True, related_name="cards")
    prazo = models.DateField(_("prazo"), null=True, blank=True)
    card_pai = models.ForeignKey(
        "self", verbose_name=_("card pai"), null=True, blank=True, on_delete=models.SET_NULL, related_name="filhos"
    )
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="cards_criados"
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    finalizado_em = models.DateTimeField(null=True, blank=True)

    objects = CardQuerySet.as_manager()

    class Meta:
        ordering = ["-criado_em"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "numero"], name="numero_de_card_unico")]

    def __str__(self):
        return f"#{self.numero} {self.titulo}"

    @property
    def aberto(self):
        return self.status in self.ABERTOS

    @property
    def atrasado(self):
        return self.aberto and self.prazo is not None and self.prazo < timezone.localdate()

    def participa(self, usuario):
        return (
            self.lider_id == usuario.pk
            or self.criado_por_id == usuario.pk
            or self.equipe.filter(pk=usuario.pk).exists()
        )


class Vinculo(models.Model):
    """A card's presence in a flow: the column, its position in it and since when."""

    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="vinculos")
    fluxo = models.ForeignKey(Fluxo, on_delete=models.CASCADE, related_name="vinculos")
    # RESTRICT: a column holding cards cannot be deleted on its own, but goes away with the whole flow
    coluna = models.ForeignKey(Coluna, on_delete=models.RESTRICT, related_name="vinculos")
    posicao = models.PositiveIntegerField(_("posição"), default=0)
    entrou_no_fluxo_em = models.DateTimeField(default=timezone.now)
    entrou_na_coluna_em = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = _("vínculo")
        ordering = ["posicao", "id"]
        constraints = [models.UniqueConstraint(fields=["card", "fluxo"], name="um_vinculo_por_fluxo")]
        indexes = [models.Index(fields=["coluna", "posicao"])]

    def __str__(self):
        return _("%(card)s em %(coluna)s") % {"card": self.card, "coluna": self.coluna}

    @property
    def tempo_estourado(self):
        horas = self.coluna.tempo_estimado_horas
        if not horas:
            return False
        return (timezone.now() - self.entrou_na_coluna_em).total_seconds() > horas * 3600


def privacidade_das_tarefas(membro, prefixo=""):
    """The condition (a Q) for the tasks the member may see among those of cards they see: the ones that are not
    private, and the private ones they created or are assigned to. None with "organizacao.ver_tudo"."""
    if membro.pode("organizacao.ver_tudo"):
        return None
    usuario_id = membro.usuario_id
    return (
        Q(**{f"{prefixo}privada": False})
        | Q(**{f"{prefixo}criada_por_id": usuario_id})
        | Q(**{f"{prefixo}responsavel_id": usuario_id})
    )


def tarefas_vencidas():
    """The filter for `Tarefa.venceu`."""
    agora = timezone.localtime()
    return Q(prazo__lt=agora.date()) | Q(prazo=agora.date(), hora__isnull=False, hora__lt=agora.time())


class TarefaQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """Tasks the member can see: those of cards they see, except other people's private ones, and the tasks
        without a card they created or are assigned to. Everything with "organizacao.ver_tudo"."""
        tarefas = self.filter(organizacao_id=membro.organizacao_id)
        privacidade = privacidade_das_tarefas(membro)
        if privacidade is None:
            return tarefas
        usuario_id = membro.usuario_id
        sem_card_dela = Q(card__isnull=True) & (Q(criada_por_id=usuario_id) | Q(responsavel_id=usuario_id))
        return tarefas.filter((Q(card__in=Card.objects.visiveis_para(membro)) & privacidade) | sem_card_dela)


class GrupoDeTarefas(models.Model):
    """A named set of a card's tasks, such as "Briefing" or "Launch", shown together with its progress."""

    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="grupos_de_tarefas")
    nome = models.CharField(_("nome"), max_length=80)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criado_em", "pk"]
        verbose_name = _("grupo de tarefas")

    def __str__(self):
        return self.nome


class Tarefa(models.Model):
    class Prioridade(models.IntegerChoices):
        BAIXA = 1, _("Baixa")
        NORMAL = 2, _("Normal")
        ALTA = 3, _("Alta")
        URGENTE = 4, _("Urgente")

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="tarefas")
    card = models.ForeignKey(Card, null=True, blank=True, on_delete=models.CASCADE, related_name="tarefas")
    # deleting a group keeps its tasks, without a group
    grupo = models.ForeignKey(
        GrupoDeTarefas, verbose_name=_("grupo"), null=True, blank=True, on_delete=models.SET_NULL, related_name="tarefas"
    )
    titulo = models.CharField(_("título"), max_length=200)
    descricao = models.TextField(_("descrição"), blank=True)
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name=_("responsável"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tarefas",
    )
    prazo = models.DateField(_("prazo"), null=True, blank=True)
    # what time it is due, on the day of `prazo`; without one, any time that day
    hora = models.TimeField(_("hora"), null=True, blank=True)
    tags = models.ManyToManyField(Tag, verbose_name=_("tags"), blank=True, related_name="tarefas")
    # seen only by its creator, its assignee and whoever sees everything; it leaves no trace in the card's timeline
    privada = models.BooleanField(
        _("privada"), default=False, help_text=_("Só quem criou, o responsável e quem vê tudo na organização enxergam a tarefa.")
    )
    # an agreed delivery, such as a layout's approval: shown apart from the other tasks
    marco = models.BooleanField(
        _("marco de entrega"), default=False, help_text=_("Uma entrega combinada, que ganha destaque no card, na agenda e no cronograma.")
    )
    prioridade = models.PositiveSmallIntegerField(
        _("prioridade"), choices=Prioridade.choices, default=Prioridade.NORMAL
    )
    concluida_em = models.DateTimeField(_("concluída em"), null=True, blank=True)
    concluida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criada_em = models.DateTimeField(auto_now_add=True)

    objects = TarefaQuerySet.as_manager()

    class Meta:
        ordering = [F("prazo").asc(nulls_last=True), F("hora").asc(nulls_last=True), "-prioridade", "criada_em"]
        constraints = [
            models.CheckConstraint(condition=Q(hora__isnull=True) | Q(prazo__isnull=False), name="hora_so_com_prazo")
        ]

    def __str__(self):
        return self.titulo

    @property
    def concluida(self):
        return self.concluida_em is not None

    @property
    def venceu(self):
        """Whether its due date, or the time it is due that day, has passed."""
        if self.prazo is None:
            return False
        agora = timezone.localtime()
        return self.prazo < agora.date() or (
            self.prazo == agora.date() and self.hora is not None and self.hora < agora.time()
        )

    @property
    def atrasada(self):
        return not self.concluida and self.venceu


class Evento(models.Model):
    """One line in the card's timeline. Move events also feed the reports."""

    class Tipo(models.TextChoices):
        CRIADO = "criado", _("Card criado")
        COMENTARIO = "comentario", _("Comentário")
        # who deleted it and when: the comment itself is gone
        COMENTARIO_APAGADO = "comentario_apagado", _("Comentário apagado")
        MOVIDO = "movido", _("Movido de coluna")
        VINCULADO = "vinculado", _("Entrou num fluxo")
        DESVINCULADO = "desvinculado", _("Saiu de um fluxo")
        STATUS = "status", _("Status alterado")
        EDITADO = "editado", _("Card editado")
        CARD_FILHO = "card_filho", _("Card filho criado")
        TAREFA_CRIADA = "tarefa_criada", _("Tarefa criada")
        TAREFA_CONCLUIDA = "tarefa_concluida", _("Tarefa concluída")
        # a module's own line (servicos.registrar_no_card): dados holds its sentence and the sentence's values
        MODULO = "modulo", _("Registro de um módulo")
        TAREFA_REABERTA = "tarefa_reaberta", _("Tarefa reaberta")
        TAREFA_EDITADA = "tarefa_editada", _("Tarefa editada")
        TAREFA_APAGADA = "tarefa_apagada", _("Tarefa apagada")
        TAREFA_VIROU_CARD = "tarefa_virou_card", _("Tarefa transformada em card")

    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="eventos")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    quando = models.DateTimeField(default=timezone.now)
    texto = models.TextField(blank=True)
    # when a comment's text last changed, if it did
    editado_em = models.DateTimeField(null=True, blank=True)
    fluxo = models.ForeignKey(Fluxo, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    de_coluna = models.ForeignKey(Coluna, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    para_coluna = models.ForeignKey(Coluna, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    dados = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-quando", "-id"]
        indexes = [
            models.Index(fields=["card", "-quando"]),
            models.Index(fields=["fluxo", "tipo", "quando"]),
        ]

    def __str__(self):
        return _("%(tipo)s em %(card)s") % {"tipo": self.get_tipo_display(), "card": self.card}

    @staticmethod
    def _rotulo_de_status(valor):
        return Card.Status(valor).label.lower() if valor in Card.Status.values else valor

    @property
    def status_de(self):
        return self._rotulo_de_status(self.dados.get("de"))

    @property
    def status_para(self):
        return self._rotulo_de_status(self.dados.get("para"))

    @property
    def mencoes(self):
        """The names a comment calls with an @, as they were written in it."""
        return list(self.dados.get("mencoes", ()))

    @property
    def ids_mencionados(self):
        return sorted({pk for ids in self.dados.get("mencoes", {}).values() for pk in ids})

    @property
    def frase_do_modulo(self):
        """A module's line, in the reader's language; empty when its values no longer fit the sentence."""
        try:
            return gettext(self.dados["frase"]) % self.dados.get("valores", {})
        except (KeyError, ValueError, TypeError):
            return ""

    @property
    def campos_da_tarefa(self):
        """The names of the fields changed in a task, in the current language."""
        return [str(Tarefa._meta.get_field(campo).verbose_name) for campo in self.dados.get("campos", [])]

    @property
    def campos_editados(self):
        """The edited fields' names in the current language. Older events stored the Portuguese names; newer ones
        store the field names."""
        with translation.override("pt-br"):
            por_nome_antigo = {
                str(campo.verbose_name): campo.name
                for campo in Card._meta.get_fields()
                if getattr(campo, "verbose_name", None)
            }
        nomes = []
        for item in self.dados.get("campos", []):
            try:
                campo = Card._meta.get_field(por_nome_antigo.get(item, item))
            except FieldDoesNotExist:
                # a module's own word (kept untranslated, see servicos.registrar_edicao) or a custom field's name
                nomes.append(gettext(item))
            else:
                nomes.append(str(campo.verbose_name))
        return nomes
