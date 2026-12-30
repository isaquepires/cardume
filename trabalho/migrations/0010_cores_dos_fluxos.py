from django.db import migrations

CORES = ["azul", "verde", "laranja", "roxo", "rosa", "amarelo", "vermelho"]


def colorir(apps, schema_editor):
    """The flows that already existed take turns with the colors, in the order they were created, as new ones do."""
    Fluxo = apps.get_model("trabalho", "Fluxo")
    vez = {}
    for pk, organizacao_id in Fluxo.objects.order_by("pk").values_list("pk", "organizacao_id"):
        atual = vez.get(organizacao_id, 0)
        Fluxo.objects.filter(pk=pk).update(cor=CORES[atual % len(CORES)])
        vez[organizacao_id] = atual + 1


class Migration(migrations.Migration):
    dependencies = [("trabalho", "0009_categoria_cor_e_favoritos")]

    operations = [migrations.RunPython(colorir, migrations.RunPython.noop)]
