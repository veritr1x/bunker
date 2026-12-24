"""Lazy Pod Programs templates and build-time Jinja bytecode for Calendar and Archive pages."""

import threading
from functools import lru_cache
from pathlib import Path
from pickle import UnpicklingError

import bunker_text
from jinja2 import FileSystemBytecodeCache
from jinja2.bccache import Bucket
from starlette.templating import Jinja2Templates


class PodTemplateCache(FileSystemBytecodeCache):
    def __init__(self, directory):
        super().__init__(str(Path(__file__).with_name(directory)))

    def get_cache_key(self, name, filename=None):
        # The installation directory can differ from the build directory.
        return super().get_cache_key(name)

    def load_bytecode(self, bucket):
        try:
            super().load_bytecode(bucket)
        except (OSError, EOFError, UnpicklingError):
            bucket.reset()

    def dump_bytecode(self, bucket):
        # Missing or edited templates compile in memory on the user's machine.
        pass


class LazyTemplates:
    """A Jinja2Templates built on first use, with Bunker's own text installed.

    Route modules import the module-level instances below instead of building
    a template environment while they are imported. The directory, bytecode
    cache and bunker_text installation are applied when a page first uses it.
    """

    def __init__(self, directory=None, *, bytecode_cache_name=None):
        self._directory = None if directory is None else Path(directory)
        self._bytecode_cache_name = bytecode_cache_name
        self._templates = None
        self._lock = threading.Lock()

    def _build(self):
        if self._directory is None:
            from lunar_base.web import config  # noqa: PLC0415 - Lunar Base web config is generated at runtime

            directory = config.ROOT / "lunar_base" / "web" / "templates"
        else:
            directory = self._directory
        templates = Jinja2Templates(directory=str(directory))
        if self._bytecode_cache_name is not None:
            templates.env.bytecode_cache = PodTemplateCache(self._bytecode_cache_name)
        bunker_text.install(templates)  # Bunker's own text, in the chosen language
        return templates

    def _get_templates(self):
        templates = self._templates
        if templates is None:
            with self._lock:
                templates = self._templates
                if templates is None:
                    templates = self._build()
                    self._templates = templates
        return templates

    def __getattr__(self, name):
        """Resolve template environment attributes after building the environment lazily."""
        return getattr(self._get_templates(), name)


page_templates = LazyTemplates()
calendar_templates = LazyTemplates(bytecode_cache_name="calendar-templates")


def archive_templates(directory):
    """Build Archive templates with Bunker's text filters and bytecode cache."""
    from archive.content import plain, prose, quoted, rich  # noqa: PLC0415 - deferred until archive templates; keeps Archive content out of the Pod Programs template cache

    templates = Jinja2Templates(directory=str(directory))
    templates.env.filters.update(plain=plain, prose=lru_cache(maxsize=512)(prose), quoted=quoted, rich=rich)
    templates.env.bytecode_cache = PodTemplateCache("archive-templates")
    return templates


def compile_templates(env, names):
    """Compile named templates into the environment's bytecode cache."""
    cache = env.bytecode_cache
    Path(cache.directory).mkdir(exist_ok=True)
    for name in names:
        source, _, _ = env.loader.get_source(env, name)
        bucket = Bucket(env, cache.get_cache_key(name), cache.get_source_checksum(source))
        bucket.code = env.compile(source, name=name, filename=name)
        FileSystemBytecodeCache.dump_bytecode(cache, bucket)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    calendar = Jinja2Templates(directory=str(root / "lunar_base" / "web" / "templates")).env
    calendar.bytecode_cache = PodTemplateCache("calendar-templates")
    compile_templates(calendar, ("base.html", "_info.html", "_calendar_update_choice.html", "calendar_jump.html", "calendar_next.html"))
    archive = archive_templates(root / "archive" / "templates").env
    compile_templates(archive, archive.list_templates(extensions=["html"]))
