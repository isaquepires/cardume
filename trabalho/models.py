from django.conf import settings
from django.db import models
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone

from organizacoes.models import Membro, Organizacao


class FluxoQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """Fluxos que o membro vê: todos para o administrador; os públicos e os seus para o membro;
        só os seus para o convidado."""
        fluxos = self.filter(organizacao_id=membro.organizacao_id)
        if membro.e_admin:
            return fluxos
        participa = Exists(
            Fluxo.membros.through.objects.filter(fluxo_id=OuterRef("pk"), usuario_id=membro.usuario_id)
        )
        if membro.papel == Membro.Papel.CONVIDADO:
            return fluxos.filter(participa)
        return fluxos.filter(Q(privado=False) | participa)


class Fluxo(models.Model):
    """Um quadro de colunas. Os cards entram nele por um Vínculo, e um card pode estar em vários fluxos."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="fluxos")
    nome = models.CharField(max_length=120)
    descricao = models.TextField("descrição", blank=True)
    privado = models.BooleanField(
        default=False, help_text="Só administradores e os membros do fluxo veem um fluxo privado."
    )
    membros = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="fluxos", verbose_name="membros do fluxo"
    )
    arquivado = models.BooleanField(default=False)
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
        ENTRADA = "entrada", "Entrada"
        ANDAMENTO = "andamento", "Andamento"
        FINALIZADO = "finalizado", "Finalizado"

    fluxo = models.ForeignKey(Fluxo, on_delete=models.CASCADE, related_name="colunas")
    nome = models.CharField(max_length=80)
    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.ANDAMENTO)
    ordem = models.PositiveIntegerField(default=0)
    limite_wip = models.PositiveSmallIntegerField(
        "limite de WIP", null=True, blank=True, help_text="Quantos cards cabem na coluna ao mesmo tempo."
    )
    tempo_estimado_horas = models.PositiveIntegerField(
        "tempo estimado (horas)", null=True, blank=True, help_text="Quanto tempo um card deve ficar na coluna."
    )

    class Meta:
        ordering = ["ordem", "id"]

    def __str__(self):
        return f"{self.fluxo} › {self.nome}"


class Tag(models.Model):
    class Cor(models.TextChoices):
        CINZA = "cinza", "Cinza"
        AZUL = "azul", "Azul"
        VERDE = "verde", "Verde"
        AMARELO = "amarelo", "Amarelo"
        LARANJA = "laranja", "Laranja"
        VERMELHO = "vermelho", "Vermelho"
        ROXO = "roxo", "Roxo"
        ROSA = "rosa", "Rosa"

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="tags")
    nome = models.CharField(max_length=40)
    cor = models.CharField(max_length=10, choices=Cor.choices, default=Cor.CINZA)

    class Meta:
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="tag_unica_por_organizacao")]

    def __str__(self):
        return self.nome


class CardQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """Cards que o membro vê. Quem participa do card (líder, equipe, quem criou) sempre vê. Os demais veem
        os cards não secretos que estão em algum fluxo visível para eles ou em nenhum fluxo."""
        cards = self.filter(organizacao_id=membro.organizacao_id)
        if membro.e_admin:
            return cards
        usuario_id = membro.usuario_id
        na_equipe = Exists(Card.equipe.through.objects.filter(card_id=OuterRef("pk"), usuario_id=usuario_id))
        participa = Q(lider_id=usuario_id) | Q(criado_por_id=usuario_id) | na_equipe
        fluxos_visiveis = Fluxo.objects.visiveis_para(membro)
        em_fluxo_visivel = Exists(Vinculo.objects.filter(card_id=OuterRef("pk"), fluxo__in=fluxos_visiveis))
        sem_fluxo = ~Exists(Vinculo.objects.filter(card_id=OuterRef("pk")))
        if membro.papel == Membro.Papel.CONVIDADO:
            return cards.filter(participa | (Q(secreto=False) & em_fluxo_visivel))
        return cards.filter(participa | (Q(secreto=False) & (em_fluxo_visivel | sem_fluxo)))


class Card(models.Model):
    """A unidade de trabalho: um projeto, cliente, chamado ou pedido."""

    class Status(models.TextChoices):
        ATIVO = "ativo", "Ativo"
        FINALIZADO = "finalizado", "Finalizado"
        CANCELADO = "cancelado", "Cancelado"

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="cards")
    numero = models.PositiveIntegerField("número", editable=False)
    titulo = models.CharField("título", max_length=200)
    descricao = models.TextField("descrição", blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ATIVO)
    secreto = models.BooleanField(
        default=False, help_text="Só administradores e quem participa do card (líder, equipe, quem criou) o veem."
    )
    lider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="líder",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cards_liderados",
    )
    equipe = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="cards_em_equipe")
    tags = models.ManyToManyField(Tag, blank=True, related_name="cards")
    prazo = models.DateField(null=True, blank=True)
    card_pai = models.ForeignKey(
        "self", verbose_name="card pai", null=True, blank=True, on_delete=models.SET_NULL, related_name="filhos"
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
    def atrasado(self):
        return self.status == self.Status.ATIVO and self.prazo is not None and self.prazo < timezone.localdate()

    def participa(self, usuario):
        return (
            self.lider_id == usuario.pk
            or self.criado_por_id == usuario.pk
            or self.equipe.filter(pk=usuario.pk).exists()
        )


class Vinculo(models.Model):
    """A presença de um card num fluxo: a coluna, a posição nela e desde quando."""

    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="vinculos")
    fluxo = models.ForeignKey(Fluxo, on_delete=models.CASCADE, related_name="vinculos")
    # RESTRICT: uma coluna com cards não pode ser apagada sozinha, mas sai junto com o fluxo inteiro
    coluna = models.ForeignKey(Coluna, on_delete=models.RESTRICT, related_name="vinculos")
    posicao = models.PositiveIntegerField("posição", default=0)
    entrou_no_fluxo_em = models.DateTimeField(default=timezone.now)
    entrou_na_coluna_em = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "vínculo"
        ordering = ["posicao", "id"]
        constraints = [models.UniqueConstraint(fields=["card", "fluxo"], name="um_vinculo_por_fluxo")]
        indexes = [models.Index(fields=["coluna", "posicao"])]

    def __str__(self):
        return f"{self.card} em {self.coluna}"

    @property
    def tempo_estourado(self):
        horas = self.coluna.tempo_estimado_horas
        if not horas:
            return False
        return (timezone.now() - self.entrou_na_coluna_em).total_seconds() > horas * 3600


class Tarefa(models.Model):
    class Prioridade(models.IntegerChoices):
        BAIXA = 1, "Baixa"
        NORMAL = 2, "Normal"
        ALTA = 3, "Alta"
        URGENTE = 4, "Urgente"

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="tarefas")
    card = models.ForeignKey(Card, null=True, blank=True, on_delete=models.CASCADE, related_name="tarefas")
    titulo = models.CharField("título", max_length=200)
    descricao = models.TextField("descrição", blank=True)
    responsavel = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="responsável",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tarefas",
    )
    prazo = models.DateField(null=True, blank=True)
    prioridade = models.PositiveSmallIntegerField(choices=Prioridade.choices, default=Prioridade.NORMAL)
    concluida_em = models.DateTimeField("concluída em", null=True, blank=True)
    concluida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = [F("prazo").asc(nulls_last=True), "-prioridade", "criada_em"]

    def __str__(self):
        return self.titulo

    @property
    def concluida(self):
        return self.concluida_em is not None

    @property
    def atrasada(self):
        return not self.concluida and self.prazo is not None and self.prazo < timezone.localdate()


class Evento(models.Model):
    """Uma linha na linha do tempo do card. Os eventos de movimentação também alimentam os indicadores."""

    class Tipo(models.TextChoices):
        CRIADO = "criado", "Card criado"
        COMENTARIO = "comentario", "Comentário"
        MOVIDO = "movido", "Movido de coluna"
        VINCULADO = "vinculado", "Entrou num fluxo"
        DESVINCULADO = "desvinculado", "Saiu de um fluxo"
        STATUS = "status", "Status alterado"
        EDITADO = "editado", "Card editado"
        CARD_FILHO = "card_filho", "Card filho criado"
        TAREFA_CRIADA = "tarefa_criada", "Tarefa criada"
        TAREFA_CONCLUIDA = "tarefa_concluida", "Tarefa concluída"
        TAREFA_REABERTA = "tarefa_reaberta", "Tarefa reaberta"

    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="eventos")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    quando = models.DateTimeField(default=timezone.now)
    texto = models.TextField(blank=True)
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
        return f"{self.get_tipo_display()} em {self.card}"

    @staticmethod
    def _rotulo_de_status(valor):
        return Card.Status(valor).label.lower() if valor in Card.Status.values else valor

    @property
    def status_de(self):
        return self._rotulo_de_status(self.dados.get("de"))

    @property
    def status_para(self):
        return self._rotulo_de_status(self.dados.get("para"))
