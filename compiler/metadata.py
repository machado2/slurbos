"""Schema 1 unit records for the hosted stack16 backend."""
import json
import re
from struct import Struct

HEADER = Struct("<4sIQ")
TABLES = ("types", "functions", "data", "conformances", "imports")
FIELD = re.compile(r"_F(\d+)\.([01])([a-zA-Z_]\w*)\.")
VARIANT = re.compile(r"_V(\d+)\.([a-zA-Z_]\w*)\.")


def nominal(name, kind, layout, public):
    item = dict(name=name, kind=kind, public=public, contract=layout, alignment=8)
    if kind == "class":
        fields = []
        start = 0
        for match in FIELD.finditer(layout):
            offset, visibility, field = match.groups()
            fields.append(dict(name=field, type=layout[start:match.start()], offset=int(offset),
                               public=visibility == "1"))
            start = match.end()
        item.update(fields=fields, size=8 * len(fields), bounds=layout[start:])
    elif kind == "enum":
        variants = []
        tags = list(VARIANT.finditer(layout))
        for i, match in enumerate(tags):
            end = tags[i + 1].start() if i + 1 < len(tags) else len(layout)
            types = layout[match.end():end].split("$")[1:]
            variants.append(dict(name=match[2], tag=int(match[1]),
                                 payload=[dict(offset=8 + j * 8, type=t) for j, t in enumerate(types)]))
        item.update(variants=variants, tagOffset=0, parameters=int(layout[1]))
    else:
        item["slots"] = layout
    return item


# Codes are the backend's stable TypeCode vocabulary. Nominal references
# terminate at their qualified identity, including self-referential fields.
SCALARS = {"1": ("int", 4), "2": ("bool", 1), "3": ("string", 8), "4": ("char", 4),
           "5": ("void", 0), "6": ("byte", 1), "a": ("sbyte", 1), "b": ("short", 2),
           "c": ("ushort", 2), "d": ("uint", 4), "e": ("ulong", 8), "f": ("long", 8),
           "g": ("float", 4), "h": ("double", 8), "x": ("TextSlice", 8), "y": ("Bytes", 8)}
UNARY = {"v": "Vector", "b": "Box", "o": "Option", "w": "Result", "l": "Iterator",
         "X": "Mutex", "i": "in", "r": "ref"}


def type_graph(record):
    names = {t["name"] for t in record["types"]}
    names.update(i["name"][:-7] for i in record["imports"] if i["name"].endswith("/layout"))
    identities = {name.split(".")[-1]: name for name in names}
    graph = {}

    def add(code):
        if not isinstance(code, str) or not code:
            raise ValueError("empty SLMD type reference")
        if code in graph:
            return
        item = graph[code] = dict(kind="backend", size=8, alignment=8, arguments=[])
        if code in SCALARS:
            name, size = SCALARS[code]
            item.update(kind="builtin", name=name, size=size, alignment=size or 1)
        elif code in ("7", "8", "9"):
            item.update(kind={"7": "in", "8": "ref", "9": "Vector"}[code], arguments=["1"])
        elif code[0] in UNARY and len(code) > 1:
            item.update(kind=UNARY[code[0]], arguments=[code[1:]])
        elif re.fullmatch(r"p[0-7]", code):
            item.update(kind="parameter", index=int(code[1]))
        elif code[0] in "cesun" and "." in code:
            short = code[1:].partition(".")[0].partition("$")[0]
            if short in identities:
                item.update(kind="nominal", identity=identities[short])
        if item["kind"] in ("in", "ref"):
            item.update(borrowed=True, mutable=item["kind"] == "ref")
        for child in item["arguments"]:
            add(child)

    for t in record["types"]:
        for field in t.get("fields", []):
            add(field["type"])
        for variant in t.get("variants", []):
            for field in variant["payload"]:
                add(field["type"])
    for f in record["functions"]:
        add(f["result"])
        for parameter in f["parameters"]:
            add(parameter)
        for local in f["locals"]:
            add(local["type"])
    for value in record["data"]:
        add(value["type"])
    return graph


def unit(host, package, assembly, contracts):
    """Use resolved compiler records, including signatures of private functions.
    Keep the exact projection used by the startup verifier in the same unit.
    """
    module = contracts[0].split()[-1]
    code = assembly.decode("ascii").splitlines()
    public = {line[9:] for line in code if line.startswith("; public ")}
    reference = {line.split()[1] for line in code if line.startswith("sl_reference_enter ")}
    layouts = {}
    imports = {}
    symbols = {}
    for line in contracts[1:]:
        if line.startswith("="):
            continue
        symbol, signature = line[1:].split()
        if line.startswith("-"):
            imports[symbol] = signature
        elif symbol.endswith("/layout"):
            layouts[symbol[:-7]] = signature
        else:
            symbols[symbol] = signature

    kinds, functions, data, conformances = {}, [], [], []
    locals_by_node, effects, declarations = {}, {}, []
    for line in code:
        if not line.startswith("; md "):
            continue
        key, name, *args = line[5:].split()
        identity = module + "." + name
        if key in ("class", "enum", "interface"):
            kinds[identity] = nominal(identity, key, args[0], identity in layouts)
        elif key == "data":
            value, index, stored = args
            data.append(dict(name=identity, public=identity in public, type=value,
                             native="sl_" + module + ".g" + index if stored == "1" else None))
        elif key == "implements":
            conformances.append(dict(type=identity, interface=args[0], slots=args[1:]))
        elif key == "local":
            locals_by_node.setdefault(name, []).append(
                dict(name=args[0], type=args[1], mutable=args[2] == "1"))
        elif key == "effect":
            effects[name] = args[0] == "1"
        elif key == "function":
            declarations.append((name, args))

    for name, layout in layouts.items():
        if name not in kinds:
            kind = "enum" if re.match(r"E\d{3}_V", layout) else "interface"
            kinds[name] = nominal(name, kind, layout, True)
    for name, args in declarations:
        node, result, origin, *params = args
        entries = ["sl_" + name]
        if name in reference:
            entries.extend(("sl_ref." + name, "sl_async." + name))
        functions.append(dict(name=name, public=name in public, native=entries, result=result,
                              contract=symbols[name], parameters=params, locals=locals_by_node.get(node, []),
                              origin=origin, suspends=effects[node], convention="stack16",
                              success="rax", failure="runtime"))
    record = dict(target=host + "-x86_64", abi="slurb-stack16-" + host + "-1",
                  package=package, module=module, types=list(kinds.values()), functions=functions,
                  data=data, conformances=conformances,
                  imports=[dict(name=s, contract=c) for s, c in sorted(imports.items())],
                  contracts=contracts)
    record["typeGraph"] = type_graph(record)
    return record


def validate(record, host):
    if not isinstance(record, dict) or record.get("target") != host + "-x86_64" or \
            record.get("abi") != "slurb-stack16-" + host + "-1":
        raise ValueError("incompatible SLMD target or ABI")
    if not all(isinstance(record.get(k), str) and record[k] for k in ("module", "package")):
        raise ValueError("missing SLMD identity")
    module = record["module"]
    if not all(isinstance(record.get(k), list) and all(isinstance(x, dict) for x in record[k])
               for k in TABLES):
        raise ValueError("invalid SLMD tables")
    contracts = record.get("contracts")
    header = "SLM1 " + host + "-app-x64 stack16 i32 b32 str64 sync " + module
    if not contracts or not isinstance(contracts, list) or contracts[0] != header or not all(
            isinstance(line, str) and "\n" not in line for line in contracts):
        raise ValueError("inconsistent SLMD profile")
    definitions, imports = {}, {}
    for line in contracts[1:]:
        if line.startswith("="):
            continue
        if not line.startswith(("+", "-")):
            raise ValueError("invalid SLMD contract")
        name, value = line[1:].split()
        if line[0] == "+":
            if name in definitions or not name.startswith(module + "."):
                raise ValueError("invalid SLMD definition " + name)
            definitions[name] = value
        elif imports.setdefault(name, value) != value:
            raise ValueError("inconsistent SLMD import " + name)
    requested = record["imports"]
    if len(requested) != len(imports) or any(not isinstance(i.get("name"), str) or
            i.get("contract") != imports.get(i["name"]) for i in requested) or \
            {i["name"] for i in requested} != set(imports):
        raise ValueError("inconsistent SLMD imports")
    for table in ("types", "functions", "data"):
        seen = set()
        for item in record[table]:
            name = item.get("name")
            if not isinstance(name, str) or not name.startswith(module + ".") or name in seen:
                raise ValueError("duplicate or invalid SLMD identity")
            seen.add(name)
    for item in record["types"]:
        name = item["name"]
        if item.get("public") and definitions.get(name + "/layout") != item.get("contract"):
            raise ValueError("inconsistent layout for " + name)
        if item.get("kind") not in ("class", "interface", "enum") or not isinstance(item.get("contract"), str):
            raise ValueError("invalid type " + name)
        if item != nominal(name, item["kind"], item["contract"], item.get("public")):
            raise ValueError("invalid representation for " + name)
    functions = {f["name"]: f for f in record["functions"]}
    for name, function in functions.items():
        if (function.get("contract") != definitions.get(name) or
                not isinstance(function.get("native"), list) or not function["native"] or
                function["native"][0] != "sl_" + name or
                not isinstance(function.get("parameters"), list) or
                not isinstance(function.get("locals"), list) or
                not all(isinstance(x, dict) and isinstance(x.get("type"), str)
                        for x in function["locals"]) or
                not isinstance(function.get("result"), str) or
                type(function.get("public")) is not bool or
                type(function.get("suspends")) is not bool):
            raise ValueError("invalid SLMD function " + name)
    for data in record["data"]:
        if not isinstance(data.get("type"), str) or type(data.get("public")) is not bool:
            raise ValueError("invalid SLMD data definition")
    for c in record["conformances"]:
        if c.get("type") not in {t["name"] for t in record["types"]} or not isinstance(c.get("slots"), list) or \
                any(not isinstance(method, str) or method not in functions for method in c["slots"]):
            raise ValueError("unresolved SLMD conformance")
    if record.get("typeGraph") != type_graph(record):
        raise ValueError("unresolved SLMD type reference")


def encode(record, host):
    validate(record, host)
    payload = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return HEADER.pack(b"SLMD", 1, len(payload)) + payload + bytes(-len(payload) % 8)


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate SLMD member")
    return result


def decode(blob, host):
    units = {}
    cursor = 0
    while cursor < len(blob):
        if len(blob) - cursor < HEADER.size:
            raise ValueError("truncated SLMD header")
        magic, schema, size = HEADER.unpack_from(blob, cursor)
        start = cursor + HEADER.size
        end = start + size
        cursor = end + (-size % 8)
        if magic != b"SLMD" or schema != 1 or cursor > len(blob) or any(blob[end:cursor]):
            raise ValueError("invalid SLMD record or padding")
        record = json.loads(blob[start:end].decode("utf-8"), object_pairs_hook=unique)
        validate(record, host)
        if record["module"] in units:
            raise ValueError("duplicate SLMD unit")
        units[record["module"]] = record
    if not units:
        raise ValueError("missing SLMD metadata")
    return units
