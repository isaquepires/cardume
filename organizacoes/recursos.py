"""Core features an organization can turn off when its work does not need them, so the screens show only what it
uses. Turning one off hides it and refuses new uses of it; what already exists stays as it is (a secret card stays
secret, a task group's tasks stay on the card) and comes back with the feature."""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class Recurso:
    codigo: str
    titulo: str
    descricao: str


RECURSOS = [
    Recurso("equipes", _("Equipes"), _("Juntar pessoas em equipes com nome, para abrir um fluxo ou pôr num card todas de uma vez.")),
    Recurso("lista", _("Visão em lista e ações em lote"), _("Ver cada fluxo como tabela e mudar vários cards de uma vez.")),
    Recurso("filtros_salvos", _("Filtros salvos"), _("Guardar um filtro com nome, só para si ou para todos que veem o fluxo.")),
    Recurso("varios_fluxos", _("Um card em vários fluxos"), _("Colocar um card em outros fluxos além do seu.")),
    Recurso("aguardando", _("Status Aguardando"), _("Dizer que o card espera por alguém: o prazo continua contando, mas ele não aparece como parado.")),
    Recurso("cards_filhos", _("Cards filhos"), _("Criar cards dentro de um card, para dividir o trabalho.")),
    Recurso("grupos_de_tarefas", _("Grupos de tarefas"), _("Juntar as tarefas de um card em grupos com nome e progresso.")),
    Recurso("hora_nas_tarefas", _("Hora nas tarefas"), _("Dizer a que horas uma tarefa vence, além do dia.")),
    Recurso("tarefas_em_lote", _("Várias tarefas de uma vez"), _("Marcar várias tarefas e mudar o prazo, o responsável ou outra coisa de todas.")),
    Recurso("tags_em_tarefas", _("Tags em tarefas"), _("Marcar as tarefas com as mesmas tags dos cards e filtrar por elas.")),
    Recurso("marcos", _("Marcos de entrega"), _("Destacar as tarefas que são entregas combinadas no card, na agenda e no cronograma.")),
    Recurso("tarefa_vira_card", _("Transformar tarefa em card"), _("Uma tarefa que cresceu vira um card, com o que já tinha.")),
    Recurso("tarefas_privadas", _("Tarefas privadas"), _("Tarefas que só quem criou, o responsável e quem vê tudo enxergam.")),
    Recurso("cards_secretos", _("Cards secretos"), _("Cards que só administradores e quem participa deles veem.")),
]
CODIGOS = [recurso.codigo for recurso in RECURSOS]
POR_CODIGO = {recurso.codigo: recurso for recurso in RECURSOS}
