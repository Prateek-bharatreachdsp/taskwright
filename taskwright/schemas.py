"""JSON schemas for structured model output."""

S = {"type": "string"}


def obj(**props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def arr(items):
    return {"type": "array", "items": items}


SPEC = obj(
    feasible={"type": "boolean"}, reason=S, slug=S, title=S, summary=S, motivation=S,
    public_api=arr(obj(name=S, signature=S, description=S)),
    rules=arr(obj(id=S, text=S, example=S)),
    interactions=arr(S), compatibility=arr(S), out_of_scope=arr(S),
)
ISSUES = obj(issues=arr(obj(rule=S, severity={"enum": ["blocking", "minor"]}, problem=S, suggestion=S)))
VERDICTS = obj(verdicts=arr(obj(
    test=S, verdict={"enum": ["implementation_wrong", "test_wrong", "spec_unclear"]},
    reason=S, fix=S, rule_id=S, new_text=S)))
STRENGTHEN = obj(decisions=arr(obj(id=S, decision={"enum": ["test", "equivalent", "unspecified"]}, reason=S)))
SABOTAGE = obj(variants=arr(obj(rule=S, description=S, file=S, search=S, replace=S)))
