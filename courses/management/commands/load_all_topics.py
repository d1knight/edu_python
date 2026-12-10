"""Management command to load all topic JSON files from data/topics/."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from courses.management.commands.load_topic import load_topic_from_file


class Command(BaseCommand):
    """Sequentially load all *.json topic files from data/topics/."""

    help = 'Load or update all topic JSON files from data/topics/.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dir',
            dest='topics_dir',
            type=str,
            default=str(Path(settings.BASE_DIR) / 'data' / 'topics'),
            help='Directory containing topic JSON files.',
        )

    def handle(self, *args, **options):
        topics_dir = Path(options['topics_dir'])
        if not topics_dir.exists():
            self.stdout.write(self.style.WARNING(f'Topics directory not found: {topics_dir}'))
            return

        files = sorted(topics_dir.glob('*.json'))
        if not files:
            self.stdout.write(self.style.WARNING(f'No JSON topic files found in {topics_dir}'))
            return

        for file_path in files:
            topic = load_topic_from_file(file_path)
            self.stdout.write(
                self.style.SUCCESS(
                    f'Loaded {file_path.name} -> {topic} '
                    f'({topic.stages.count()} stages, {topic.homework_tasks.count()} homework tasks)'
                )
            )
