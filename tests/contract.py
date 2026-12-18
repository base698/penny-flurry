"""Validate the review document and examples, without opening a network connection."""
from pathlib import Path
import yaml
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate

api = yaml.safe_load((Path(__file__).resolve().parents[1] / "docs/openapi.yaml").read_text())
validate(api)
schemas = api["components"]["schemas"]
new = schemas["NewRequest"]["examples"][0]
offer = schemas["Request"]["examples"][0]
for name in ["NewRequest", "Request"]:
    schema = schemas[name]
    Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER).validate(schema["examples"][0])
assert all(offer[k] == v for k, v in new.items())
assert offer["beforeCents"] - offer["amountCents"] == offer["afterCents"] == 3750
for change in [{"amountCents": 0}, {"amountCents": -1}, {"amountCents": 1.5}, {"balanceCents": 10}, {"account": "other"}]:
    assert not Draft202012Validator(schemas["NewRequest"]).is_valid(new | change)
print(f"PF-1: {len(api['paths'])} valid paths, example withdrawal and rejection cases passed")
