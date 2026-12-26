"""The application's contract with Nest: module.yml's deps (by ecosystem, with versions)
and pyproject.toml's dependencies say the same, and Nest plans the application by them."""

import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from paths import APPLICATION

from nest.catalog import Catalog, Entry
from nest.contract import load_contracts
from nest.manifest import load_manifest
from nest.resolve import ecosystem_of, plan


def distribution(entry):
    """The Python distribution a Nest package comes in (its code is in src/<package>/)."""
    pyproject = Path(entry.manifest.root).parents[1] / "pyproject.toml"
    return tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["name"]


def test_every_dependency_names_its_ecosystem_and_version():
    manifest = load_manifest(APPLICATION)
    catalog, contract = Catalog.discover(APPLICATION), load_contracts()
    for name, spec in manifest.deps.items():
        entry, _ = catalog.find(name)
        assert entry is not None, name
        assert spec, f"{name} has no version range"
        assert manifest.dep_ecosystems[name] == ecosystem_of(entry, contract), name
    plan(Entry(manifest=manifest, source="application"), catalog, contract)  # it runs by them


def test_pyproject_asks_for_the_same_versions():
    manifest = load_manifest(APPLICATION)
    catalog = Catalog.discover(APPLICATION)
    project = tomllib.loads((APPLICATION / "pyproject.toml").read_text(encoding="utf-8"))
    asked = {r.name: str(r.specifier) for r in map(Requirement, project["project"]["dependencies"])}
    wanted = {distribution(catalog.find(n)[0]): spec for n, spec in manifest.deps.items()}
    for dist, spec in wanted.items():
        assert dist in asked, f"pyproject.toml lacks {dist}"
        assert sorted(asked[dist].split(",")) == sorted(spec.split(",")), (dist, asked[dist], spec)
    extra = set(asked) - set(wanted) - {"nest-core"}
    assert not extra, f"pyproject.toml asks for {extra}, which module.yml does not list"


def test_the_readme_states_its_version():
    """The application's version is in module.yml; its README says the same (raise both)."""
    from nest.manifest import load_manifest

    version = load_manifest(APPLICATION).version
    readme = (Path(APPLICATION) / "README.md").read_text(encoding="utf-8")
    assert f"**Version {version}**" in readme


def test_games_yml_and_module_yml_tell_of_the_same_places():
    """A game's places are said in games.yml; Nest reads the rooms, the boards' groups, the games' accounts and their sites in
    module.yml: the two agree."""
    import yaml

    said = yaml.safe_load((APPLICATION / "module.yml").read_text(encoding="utf-8"))
    whole = yaml.safe_load((APPLICATION / "games.yml").read_text(encoding="utf-8"))
    games, levels, zones = {g["slug"]: g for g in whole["games"]}, {}, {}
    for p in whole["places"]:
        for slug in games if "{game}" in p["at"] else [p.get("game", "")]:
            levels[p["at"].replace("{game}", slug)] = (p["level"].partition(":")[0], p.get("write"))
            zones[p["at"].replace("{game}", slug)] = slug
            assert p["level"].partition(":")[2] in ("", "{game}", slug), p["at"]  # a place is read by its own zone's people
    rooms = {f"hub:{r['slug']}": r for s in said["hub"]["spaces"] for r in s["rooms"]}
    assert set(rooms) == {at for at in levels if at.startswith("hub:")}
    # a room's space is its zone, by its key; each has its team's room, the last and always open, and one for its members before
    assert [s.get("key") for s in said["hub"]["spaces"]] == ["playhub", *games]
    for s in said["hub"]["spaces"]:
        assert {zones[f"hub:{r['slug']}"] or "playhub" for r in s["rooms"]} == {s["key"]}
        of = [levels[f"hub:{r['slug']}"] for r in s["rooms"]]
        assert [level == "team" for level, _write in of] == [False] * (len(of) - 1) + [True] and any(write != "team" for _level, write in of[:-1])
        assert [r["slug"] for r in s["rooms"] if r.get("keep")] == [r["slug"] for r, (level, write) in zip(s["rooms"], of, strict=True) if "team" in (level, write)]
    assert [p["at"] for p in whole["places"] if p.get("covers")] == ["hub:{game}"]
    for at, r in rooms.items():
        level, write = levels[at]
        assert r.get("read", "members") == ("everyone" if level == "public" else "staff" if level == "team" else "members"), at
        assert (r.get("write") == "staff") is (write == "team" or level == "team"), at
    assert [g["key"] for g in said["forum"]["groups"]] == ["playhub", *games]
    config = {m["name"]: m.get("config") or {} for m in said["modules"]}
    from_ = {line.split("|")[0].strip() for line in config["vouch"]["vouch_from"].splitlines() if line.strip()}
    assert {a for g in games.values() for a in g["accounts"]} == from_
    sources = [tuple(x.strip() for x in line.split("|")) for line in config["releases"]["sources"].splitlines() if line.strip()]
    assert sources == [(g["portal"], g["title"]) for g in games.values() if g.get("portal")]
    pairs = lambda name: dict(tuple(x.strip() for x in part.split("=")) for part in config["contact"][name].split(";"))  # noqa: E731
    assert pairs("topic_scopes") == {slug: f"game:{slug}" for slug in games}
    assert {slug: pairs("topics").get(slug) for slug in games} == {slug: g["title"] for slug, g in games.items()}
    assert "@" not in (APPLICATION / "module.yml").read_text(encoding="utf-8")  # no address in a public repository
    assert said["content_types"]["noutate"]["fields"]["joc"]["choices"] == list(games)
    # each game's proposals: a shelf on the board games.yml names, its team's scope, its releases; and PlayHub's own, the common zone's
    shelves = {s["key"]: s for s in said["proposals"]["shelves"]}
    assert list(shelves) == [*games, "playhub"] and config["proposals"]["under"] == next(p["page"] for p in whole["places"] if p["at"].endswith("-propuneri"))
    own = shelves.pop("playhub")
    assert levels[f"forum:{own['board']}"][0] == "members" and (own["group"], own["scope"]) == ("playhub", "zone:common")
    for slug, s in shelves.items():
        assert f"forum:{s['board']}" in levels and (s["group"], s["scope"], s["title"], s["product"]) == (slug, f"game:{slug}", games[slug]["title"], games[slug]["title"])


def test_every_modules_migrations_have_one_end():
    """Two branches joined may each bring a migration after the same one: then a start would not know which is the last."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    catalog, seen = Catalog.discover(APPLICATION), []
    for unit in plan(Entry(manifest=load_manifest(APPLICATION), source="application"), catalog, load_contracts()).units:
        for folder in Path(unit.entry.manifest.root).rglob("migrations/versions"):
            config = Config()
            config.set_main_option("script_location", str(folder.parent))
            heads = ScriptDirectory.from_config(config).get_heads()
            assert len(heads) == 1, (unit.name, heads)
            seen.append(unit.name)
    assert {"auth", "contact", "playhub-team"} <= set(seen)


def test_the_words_for_a_week_stand_beside_a_week():
    """A moderator's card says they stop somebody for a week at most: the setting it is read by says seven days."""
    import yaml

    said = yaml.safe_load((APPLICATION / "module.yml").read_text(encoding="utf-8"))
    assert next(m["config"] for m in said["modules"] if m["name"] == "auth")["stop_most_days"] == 7
