"""In-memory stand-ins for the services."""
import hashlib
import math
import re

DIMS = 64


class FakeLLM:
    def __init__(self, responses=None, default: str = "ok", log: list | None = None):
        self.log = log
        self.responses = list(responses or [])
        self.default = default
        self.generate_calls: list[dict] = []
        self.embed_calls: list[dict] = []

    def generate(self, prompt, *, system=None, image_png=None):
        if self.log is not None:
            self.log.append("GENERATE")
        self.generate_calls.append(
            {"prompt": prompt, "system": system, "image_png": image_png}
        )
        if not self.responses:
            return self.default
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def embed(self, texts, *, task):
        self.embed_calls.append({"texts": list(texts), "task": task})
        return [self._vec(t) for t in texts]

    @staticmethod
    def _vec(text):
        v = [0.0] * DIMS
        for w in re.findall(r"\w+", text.lower()):
            h = int.from_bytes(hashlib.md5(w.encode()).digest()[:4], "big")
            v[h % DIMS] += 1.0
        n = math.sqrt(sum(x * x for x in v))
        return [x / n for x in v] if n else v


class FakeCatalog:
    def __init__(self, refs):
        self.refs = list(refs)

    def load(self):
        return list(self.refs)


class FakeDownloader:
    """Writes the bytes given for each URL, or raises the exception given for it."""

    def __init__(self, files: dict[str, bytes | Exception]):
        self.files = files

    def download(self, url, dest):
        if url not in self.files:
            raise LookupError(f"unexpected download: {url}")
        content = self.files[url]
        if isinstance(content, Exception):
            raise content
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return dest


class FakeTranscriber:
    """Returns or raises the result given for each slug."""

    def __init__(self, results: dict):
        self.results = results
        self.calls: list[dict] = []

    def transcribe(self, slug, pdf, hocr):
        self.calls.append({"slug": slug, "pdf": pdf, "hocr": hocr})
        result = self.results[slug]
        if isinstance(result, Exception):
            raise result
        return result


class FakeAnswerer:
    """Returns the reply, raises it, or calls it with the `answer` arguments."""

    def __init__(self, reply="ok"):
        self.reply = reply
        self.calls: list[dict] = []

    def answer(self, question, *, slug, title, history):
        self.calls.append(
            {"question": question, "slug": slug, "title": title, "history": history}
        )
        if isinstance(self.reply, Exception):
            raise self.reply
        if callable(self.reply):
            return self.reply(question, slug=slug, title=title, history=history)
        return self.reply
