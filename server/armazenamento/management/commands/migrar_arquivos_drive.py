from django.apps import apps
from django.conf import settings
from django.core.files.storage import FileSystemStorage, default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db import models


class Command(BaseCommand):
    help = (
        "Envia para o Google Drive os arquivos de MEDIA_ROOT referenciados no banco, "
        "mantendo o mesmo caminho. Pode ser rodado de novo: o que já está no Drive é pulado."
    )

    def add_arguments(self, parser):
        parser.add_argument("--simular", action="store_true", help="Só lista o que seria enviado.")

    def handle(self, *args, simular=False, **opcoes):
        if not settings.ARMAZENAMENTO_DRIVE:
            raise CommandError("O armazenamento no Drive não está ativo (ver .env).")

        local = FileSystemStorage(location=settings.MEDIA_ROOT)
        enviados = pulados = faltando = 0

        for modelo in apps.get_models():
            campos = [c for c in modelo._meta.fields if isinstance(c, models.FileField)]
            for campo in campos:
                nomes = (
                    modelo._default_manager.exclude(**{campo.name: ""})
                    .exclude(**{f"{campo.name}__isnull": True})
                    .values_list(campo.name, flat=True)
                )
                for nome in nomes.iterator():
                    if not local.exists(nome):
                        faltando += 1
                        self.stderr.write(f"Sem arquivo local: {nome}")
                    elif default_storage.exists(nome):
                        pulados += 1
                    else:
                        if not simular:
                            with local.open(nome, "rb") as arquivo:
                                default_storage._save(nome, arquivo)
                        enviados += 1
                        self.stdout.write(f"{'[simulação] ' if simular else ''}Enviado: {nome}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Enviados: {enviados} · já no Drive: {pulados} · sem arquivo local: {faltando}"
            )
        )
