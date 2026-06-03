import json
import random

from src.arxml_validator import validate_string

# import the generator module by path-independent import
import importlib.util
import os

_spec_path = os.path.join(os.path.dirname(__file__), "..", "scripts", "make_dataset.py")
_spec = importlib.util.spec_from_file_location("make_dataset", _spec_path)
make_dataset = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_dataset)


def test_random_specs_are_always_valid():
    rng = random.Random(123)
    for _ in range(50):
        spec = make_dataset.random_spec(rng)
        from src.arxml_generator import generate_arxml
        res = validate_string(generate_arxml(spec))
        assert res.ok, res.errors


def test_instruction_mentions_component():
    rng = random.Random(5)
    spec = make_dataset.random_spec(rng)
    instr = make_dataset.instruction_for(spec, rng)
    assert spec.name in instr
    assert spec.package in instr


def test_spec_roundtrips_through_dict():
    rng = random.Random(99)
    spec = make_dataset.random_spec(rng)
    d = make_dataset._spec_to_dict(spec)
    from src.arxml_model import ComponentSpec
    rebuilt = ComponentSpec.from_dict(d)
    assert rebuilt.name == spec.name
    assert len(rebuilt.ports) == len(spec.ports)
    assert len(rebuilt.runnables) == len(spec.runnables)
