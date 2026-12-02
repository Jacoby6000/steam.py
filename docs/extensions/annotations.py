# automatically add __annotations__ to objects using static analysis & mypy.

from __future__ import annotations

import ast
import contextlib
import importlib
import inspect
import io
import re
from collections import ChainMap
from collections.abc import Callable, Generator
from functools import singledispatchmethod
from types import GenericAlias
from typing import TYPE_CHECKING, Any, Literal, Union

from mypy import nodes, types
from mypy.build import BuildSource, build
from mypy.options import Options
from sphinx.util.inspect import isenumclass

if TYPE_CHECKING:
    from sphinx.application import Sphinx


class NullIO(io.IOBase):
    def write(self, *_, **__) -> None: ...


options = Options()
options.export_types = True
options.incremental = False
options.preserve_asts = True
cache: dict[str, ChainMap[nodes.Expression, types.Type]] = {}

stdout = stderr = NullIO()
MISSING = object()
LiteralGenericAlias = type(Literal[0])


class TypeEvalVisitor:
    @singledispatchmethod
    def visit(self, type: types.Type) -> Any:
        return MISSING

    def visit_simple_type(self, type: type, types: list[types.Type]) -> GenericAlias:
        return type[self.collect_types(types)]

    def collect_types(self, types: list[types.Type]) -> tuple[Any, ...]:
        args = []
        for type in types:
            accepted = self.visit(type)
            if accepted is not MISSING:
                args.append(accepted)

        return tuple(args)

    def get(self, name: str) -> Any:
        parts = name.split(".")
        for end in range(len(parts) - 1, 0, -1):
            module = ".".join(parts[:end])
            try:
                value = importlib.import_module(module)
            except ModuleNotFoundError as exc:
                if exc.name != module and not module.startswith(f"{exc.name}."):
                    raise
                continue
            for part in parts[end:]:
                value = getattr(value, part, MISSING)
            return value
        return MISSING

    @visit.register
    def visit_none_type(self, type: types.NoneType) -> None:
        return None

    @visit.register
    def visit_any(self, t: types.AnyType) -> Any:
        return Any

    @visit.register
    def visit_overloaded(self, t: types.Overloaded) -> GenericAlias:
        return Union[self.collect_types(t.items)]  # noqa: UP007

    @visit.register
    def visit_callable_type(self, t: types.CallableType) -> GenericAlias:
        return Callable[list(self.collect_types(t.arg_types)), self.collect_types([t.ret_type])[0]]

    @visit.register
    def visit_literal_type(self, t: types.LiteralType) -> GenericAlias:
        value = t.value_repr()
        try:
            return Literal[ast.literal_eval(value)]  # this isn't really necessary
        except NameError:  # enum
            return Literal[self.get(value)]

    @visit.register
    def visit_type_var(self, t: types.TypeVarType) -> Any:
        return self.get(t.fullname)

    @visit.register
    def visit_instance(self, t: types.Instance) -> Any:
        instance = self.get(t.type.fullname)
        args = self.collect_types(t.args)
        if args and not all(isinstance(arg, types.AnyType) for arg in args):
            try:
                instance = instance[args]  # construct a generic alias
            except Exception:
                pass
        return instance

    @visit.register
    def visit_tuple_type(self, t: types.TupleType) -> GenericAlias:
        return self.visit_simple_type(tuple, t.items)

    @visit.register
    def visit_type_type(self, t: types.TypeType) -> GenericAlias:
        return self.visit_simple_type(type, [t.item])

    @visit.register
    def visit_union_type(self, t: types.UnionType) -> Any:
        if len(t.items) == 1:
            return t.items[0]
        if all(isinstance(arg, LiteralGenericAlias) for arg in t.items):
            return Literal[tuple(t.__args__[0] for t in self.collect_types(t.items))]
        return Union[self.collect_types(t.items)]  # noqa: UP007

    @visit.register
    def visit_type_alias_type(self, t: types.TypeAliasType) -> Any:
        return self.visit(types.get_proper_type(t)) if not t.is_recursive else self.get(t.alias.fullname)


@contextlib.contextmanager
def load_module(module: str) -> Generator[ChainMap[nodes.Expression, types.Type], None, None]:
    if not module.startswith("steam"):  # typing_extensions.TypeAlias
        yield ChainMap()
        return

    try:
        yield cache[module]
        return
    except KeyError:
        pass

    mod = importlib.import_module(module)

    result = build([BuildSource(mod.__file__, mod.__name__)], options, stdout=stdout, stderr=stderr)
    types = result.types

    for file in result.files.values():
        cache[file.fullname] = ChainMap({func.node: func.type for func in file.names.values()}, types)

    yield cache[module]


def get_annotations(object: object, what: str, name: str) -> Generator[tuple[str, Any], None, None]:
    with load_module(object.__module__) as type_map:
        if isinstance(object, type):
            for expr in type_map:
                if (
                    isinstance(expr, (nodes.NameExpr, nodes.MemberExpr))
                    and isinstance(expr.node, nodes.Var)
                    and not expr.name.startswith("_")
                    and f"{object.__module__}.{object.__name__}" == (expr.node.fullname or "").rpartition(".")[0]
                    and expr.node.type
                ):
                    yield expr.name, TypeEvalVisitor().visit(expr.node.type)
        elif callable(object):
            is_coroutine = inspect.iscoroutinefunction(object)
            if what == "method":
                fullname = f"{object.__module__}.{re.findall(r'([A-Z].*)', name)[0]}"

            for node, type_ in type_map.maps[0].items():
                if what == "method":
                    if not isinstance(node, nodes.TypeInfo) or fullname.rpartition(".")[0] != node.fullname:
                        continue
                    method = node[object.__name__]
                    is_static = isinstance(object, staticmethod)

                    if isinstance(method.type, types.CallableType):
                        return_type = method.type.ret_type.args[-1] if is_coroutine else method.type.ret_type
                        names = method.type.arg_names[1 if not is_static else 0 :]
                        arg_types = method.type.arg_types[1 if not is_static else 0 :]
                    elif isinstance(method.type, types.Overloaded):
                        items = method.type.items
                        union = types.UnionType(
                            [t.ret_type.args[-1] if is_coroutine else t.ret_type for t in items],
                            uses_pep604_syntax=True,
                        )
                        return_type = union if len(union.items) < 5 else types.AnyType(types.TypeOfAny.explicit)
                        names = []
                        arg_types = []
                        for item in items:
                            names.extend(item.arg_names[1 if not is_static else 0 :])
                            arg_types.extend(item.arg_types[1 if not is_static else 0 :])
                    else:
                        continue
                else:
                    if not isinstance(type_, types.CallableType) or type_.name != object.__name__:
                        continue
                    return_type = type_.ret_type.args[-1] if is_coroutine else type_.ret_type
                    names = type_.arg_names
                    arg_types = type_.arg_types
                yield from zip([*names, "return"], [TypeEvalVisitor().visit(t) for t in ([*arg_types, return_type])])
                break


def add_annotations(app: Sphinx, what: str, name: str, object: Any, *args: Any) -> None:
    if what not in {"class", "function", "method"} or isenumclass(object):
        return  # can't have annotations

    if isinstance(object, type):
        annotations: dict[str, Any] = {}
        for base in reversed(object.__mro__[:-1]):
            for name, evaled_type in get_annotations(base, what, f"{base.__module__}.{base.__name__}"):
                if evaled_type is MISSING:
                    continue
                try:
                    base.__annotations__[name] = evaled_type
                except AttributeError:  # TODO remove when postponed annotations are available
                    try:
                        base.__annotations__ = {name: evaled_type}
                    except AttributeError:
                        break

            base.__module__ = (
                "steam"
                if base.__module__.startswith("steam") and not base.__module__.endswith(("abc", "guard", "utils"))
                else base.__module__
            )
            try:
                base.__annotations__ = annotations = getattr(base, "__annotations__", {}) | annotations
            except AttributeError:
                pass
    else:
        for name, evaled_type in get_annotations(object, what, name):
            if evaled_type is MISSING:
                continue
            try:
                object.__annotations__[name] = evaled_type
            except AttributeError:  # TODO remove when postponed annotations are available
                try:
                    object.__annotations__ = {name: evaled_type}
                except AttributeError:
                    break


def setup(app: Sphinx) -> None:
    app.connect("autodoc-process-docstring", add_annotations, priority=1)  # should be ran before any other event
