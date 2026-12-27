import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from config import ConfigError, Limits, Source, load
from settings.store import Ai, ChangedElsewhere, Store, Values, new_ai, problem

EXAMPLE = Path(__file__).resolve().parents[2] / "config.example.toml"
AGENT = Ai(Source("agent", "Coding agent"))


def store(tmp_path: Path, text: str | bytes) -> Store:
    path = tmp_path / "config.toml"
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return Store(path, tmp_path / "data" / "config.before.toml")


def changed_lines(before: str, after: str) -> tuple[list[str], list[str]]:
    old, new = before.splitlines(), after.splitlines()
    return [x for x in old if x not in new], [x for x in new if x not in old]


def test_nothing_changed_writes_nothing(tmp_path: Path) -> None:
    files = store(tmp_path, EXAMPLE.read_bytes())
    files.save(files.load())
    assert files.path.read_bytes() == EXAMPLE.read_bytes()
    assert not (tmp_path / "data").exists()


def test_only_the_changed_lines_change(tmp_path: Path) -> None:
    before = EXAMPLE.read_text(encoding="utf-8")
    files = store(tmp_path, before)
    values = files.load()
    files.save(
        replace(
            values,
            song=False,
            hotkey="ctrl+shift+m",
            disks=("C",),
            limits=replace(values.limits, graphics_percent=25.0, game_graphics_gb=7.5),
        )
    )
    after = files.path.read_text(encoding="utf-8")
    gone, came = changed_lines(before, after)
    assert len(gone) == len(came) == 5
    assert "graphics_percent = 25    # of the graphics card that" in after
    config = load(files.path)
    assert config.disks == ("C",) and not config.song and config.hotkey == (0x11, 0x10, 0x4D)
    assert config.limits == Limits(graphics_percent=25, game_graphics_gb=7.5)
    assert (tmp_path / "data" / "config.before.toml").read_text(encoding="utf-8") == before


def test_an_ai_is_changed_added_and_removed_beside_its_comments(tmp_path: Path) -> None:
    before = EXAMPLE.read_text(encoding="utf-8")
    files = store(tmp_path, before)
    values = files.load()
    ollama = values.ais[0]
    ollama = replace(ollama, source=replace(ollama.source, name="Llama", url="http://localhost/"))
    values = files.save(replace(values, ais=(ollama, AGENT)))
    text = files.path.read_text(encoding="utf-8")
    assert changed_lines(before, text)[0] == ['name = "Local model"']
    assert [ai.source.id for ai in values.ais] == ["ollama", "agent"]
    assert values.ais[0].source.url == "http://localhost/"

    values = files.save(replace(values, ais=(values.ais[1], new_ai(values, Source("agent", "B")))))
    assert [ai.source.id for ai in load_ids(files)] == ["agent", "agent-2"]
    files.save(replace(values, ais=()))
    assert load(files.path).sources == ()
    comments = [line for line in before.splitlines() if line.startswith("#")]
    after = files.path.read_text(encoding="utf-8").splitlines()
    assert [line for line in after if line.startswith("#")] == comments


def load_ids(files: Store) -> tuple[Ai, ...]:
    return files.load().ais


def test_an_ai_stops_watching_a_server(tmp_path: Path) -> None:
    files = store(tmp_path, EXAMPLE.read_bytes())
    values = files.load()
    ai = values.ais[0]
    files.save(replace(values, ais=(replace(ai, source=replace(ai.source, server="", listen=0)),)))
    (source,) = load(files.path).sources
    assert (source.id, source.server, source.listen) == ("ollama", "", 0)


@pytest.mark.parametrize("text", ["", "# mine\n", "[pc]\ndisks = ['D']", "[board]\nsong = true\n"])
def test_a_short_file_gets_what_it_needs(tmp_path: Path, text: str) -> None:
    files = store(tmp_path, text)
    values = replace(files.load(), ais=(AGENT,), port=9000, flip=True, heavy=("blender.exe",))
    assert files.save(values).ais[0].source == AGENT.source
    config = load(files.path)
    assert (config.port, config.flip, config.heavy) == (9000, True, ("blender.exe",))


def test_without_a_file_one_is_made(tmp_path: Path) -> None:
    files = Store(tmp_path / "config.toml", tmp_path / "data" / "before.toml")
    assert files.load() == Values()
    files.save(replace(Values(), ais=(AGENT,)))
    assert load(files.path).sources == (AGENT.source,)


def test_a_mark_in_front_and_windows_line_ends(tmp_path: Path) -> None:
    text = EXAMPLE.read_text(encoding="utf-8").replace("\n", "\r\n")
    files = store(tmp_path, text.encode("utf-8-sig"))
    files.save(replace(files.load(), song=False, ais=(AGENT,)))
    after = files.path.read_bytes()
    assert after.count(b"\n") == after.count(b"\r\n")
    assert not load(files.path).song


def test_a_change_made_elsewhere_is_never_written_over(tmp_path: Path) -> None:
    files = store(tmp_path, "[ai]\nport = 9000\n")
    values = files.load()
    files.path.write_text("[ai]\nport = 9001\n")
    with pytest.raises(ChangedElsewhere):
        files.save(replace(values, song=False))
    assert load(files.path).port == 9001


def test_ais_on_one_line_are_shown_but_not_changed(tmp_path: Path) -> None:
    text = '[ai]\nsource = [{id = "a"}, {id = "b"}]\n'
    files = store(tmp_path, text)
    values = files.load()
    assert len(values.ais) == 2
    with pytest.raises(ConfigError, match="Nothing was saved"):
        files.save(replace(values, ais=values.ais[:1]))
    assert files.path.read_text() == text
    files.save(replace(values, song=False))
    assert not load(files.path).song


def test_text_that_looks_like_a_block_is_not_mistaken_for_one(tmp_path: Path) -> None:
    text = '[ai]\n[[ai.source]]\nid = "a"\nname = """\n[[ai.source]]\n"""\n'
    files = store(tmp_path, text)
    values = files.load()
    with pytest.raises(ConfigError):
        files.save(replace(values, ais=()))
    assert files.path.read_text() == text


def test_quotes_and_backslashes_in_a_name(tmp_path: Path) -> None:
    files = store(tmp_path, "")
    ai = Ai(Source("a", 'My "own" \\ AI é'))
    files.save(replace(files.load(), ais=(ai,)))
    assert tomllib.loads(files.path.read_text("utf-8"))["ai"]["source"][0]["name"] == ai.source.name


@pytest.mark.parametrize(
    ("source", "where"),
    [
        (Source("a", " "), "name"),
        (Source("a b", "A"), "id"),
        (Source("x", "A"), "id"),
        (Source("a", "A", url="example.com"), "url"),
        (Source("a", "A", server="127.0.0.1:1", listen=2000), "server"),
        (Source("a", "A", server="http://127.0.0.1:1234/v1", listen=2000), "server"),
        (Source("a", "A", server="http://127.0.0.1:99999", listen=2000), "server"),
        (Source("a", "A", server="http://127.0.0.1:1234", listen=80), "listen"),
        (Source("a", "A", server="http://127.0.0.1:1234", listen=1234), "listen"),
        (Source("a", "A", server="http://127.0.0.1:1234", listen=8765), "listen"),
        (Source("a", "A", server="", listen=2000), "server"),
    ],
)
def test_what_is_wrong_is_named_before_saving(source: Source, where: str) -> None:
    values = Values(ais=(Ai(Source("x", "X")), Ai(source)))
    found = problem(values)
    assert found is not None and (found.where, found.ai) == (where, 1)


def test_what_is_fine_has_no_problem() -> None:
    watched = Source("b", "B", server="http://192.168.1.5:8080", listen=8080)
    assert problem(Values(ais=(AGENT, Ai(watched)))) is None
    assert problem(replace(Values(), port=80)) is not None
    many = tuple(Ai(Source(f"a{n}", "A")) for n in range(17))
    assert problem(Values(ais=many)) is not None


def test_a_second_ollama_gets_its_own_id_and_port() -> None:
    first = Source("ollama", "Local model", server="http://127.0.0.1:11434", listen=11435)
    second = new_ai(Values(ais=(Ai(first),)), first).source
    assert (second.id, second.listen) == ("ollama-2", 11436)


def test_comments_inside_a_list_stay(tmp_path: Path) -> None:
    text = '[pc]\nheavy_programs = [\n  "a.exe", # one\n  "b.exe", # two\n]\n'
    files = store(tmp_path, text)
    values = files.load()
    values = files.save(replace(values, heavy=("a.exe", "b.exe", "c.exe")))
    after = files.path.read_text(encoding="utf-8")
    assert "# one" in after and "# two" in after
    files.save(replace(values, heavy=("b.exe", "c.exe")))
    assert load(files.path).heavy == ("b.exe", "c.exe")
    assert "# two" in files.path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ['"""A\n[x]"""', '"""A\n#B"""', '"A\u2028[b"'])
def test_a_name_that_looks_like_toml(tmp_path: Path, name: str) -> None:
    text = f'[[ai.source]]\nid = "a"\nname = {name}\n'
    files = store(tmp_path, text)
    values = files.load()
    ai = values.ais[0]
    try:
        files.save(replace(values, ais=(replace(ai, source=replace(ai.source, icon="cube")),)))
        assert load(files.path).sources[0].icon == "cube"
    except ConfigError:
        assert files.path.read_text(encoding="utf-8") == text


def test_an_empty_url_of_another_kind(tmp_path: Path) -> None:
    files = store(tmp_path, '[[ai.source]]\nid = "a"\nurl = false\n')
    assert files.load().ais[0].source.url == ""
