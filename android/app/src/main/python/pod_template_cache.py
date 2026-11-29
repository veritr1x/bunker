"""Build-time Jinja bytecode for desktop Calendar and Archive pages."""
from functools import lru_cache
from pathlib import Path
from pickle import UnpicklingError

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


def archive_templates(directory):
    from archive.content import plain, prose, quoted, rich

    templates = Jinja2Templates(directory=str(directory))
    templates.env.filters.update(plain=plain, prose=lru_cache(maxsize=512)(prose), quoted=quoted, rich=rich)
    templates.env.bytecode_cache = PodTemplateCache("archive-templates")
    return templates


def compile_templates(env, names):
    cache = env.bytecode_cache
    Path(cache.directory).mkdir(exist_ok=True)
    for name in names:
        source, _, _ = env.loader.get_source(env, name)
        bucket = Bucket(env, cache.get_cache_key(name), cache.get_source_checksum(source))
        bucket.code = env.compile(source, name=name, filename=name)
        FileSystemBytecodeCache.dump_bytecode(cache, bucket)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    calendar = Jinja2Templates(directory=str(root / "web" / "templates")).env
    calendar.bytecode_cache = PodTemplateCache("calendar-templates")
    compile_templates(calendar, ("base.html", "_info.html", "_calendar_update_choice.html",
                                 "calendar_jump.html", "calendar_next.html"))
    archive = archive_templates(root / "archive" / "templates").env
    compile_templates(archive, archive.list_templates(extensions=["html"]))
