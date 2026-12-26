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
