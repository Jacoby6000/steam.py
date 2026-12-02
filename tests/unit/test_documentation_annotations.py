from typing import Any

import pytest

pytest.importorskip("mypy")
pytest.importorskip("sphinx")

from mypy import types

from docs.extensions.annotations import MISSING, TypeEvalVisitor


@pytest.mark.parametrize(
    "type_, expected",
    [
        (types.NoneType(), None),
        (types.AnyType(types.TypeOfAny.explicit), Any),
        (types.UnboundType("unresolved"), MISSING),
    ],
)
def test_annotation_visitor_supports_installed_mypy(type_: types.Type, expected: object) -> None:
    assert TypeEvalVisitor().visit(type_) is expected


@pytest.mark.parametrize(
    "name, expected",
    [("builtins.str", str), ("builtins.str.upper", str.upper), ("builtins.missing", MISSING)],
)
def test_annotation_name_resolution(name: str, expected: object) -> None:
    assert TypeEvalVisitor().get(name) is expected
