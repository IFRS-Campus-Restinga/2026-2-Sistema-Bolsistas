from decimal import Decimal

from django.db import migrations

# US95 (#504): as 9 combinações de modalidade e carga horária ficam no catálogo. O valor
# de cada edital é livre; o valor aqui é só a referência sugerida.
NOVAS = [
    ("BAT", 8, Decimal("385.00")),
    ("BAT", 12, Decimal("577.50")),
]


def completar_catalogo(apps, schema_editor):
    TipoBolsaModalidade = apps.get_model("bolsas", "TipoBolsaModalidade")
    for modalidade, carga_horaria, referencia in NOVAS:
        TipoBolsaModalidade.objects.get_or_create(
            modalidade=modalidade,
            carga_horaria_semanal=carga_horaria,
            defaults={"valor_maximo": referencia},
        )


class Migration(migrations.Migration):
    dependencies = [
        ("bolsas", "0010_revisao_da_bolsa"),
    ]

    operations = [
        migrations.RunPython(completar_catalogo, migrations.RunPython.noop),
    ]
