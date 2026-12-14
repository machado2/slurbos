"""Hosted SLMD schema 1. The stack16-4 grammar is shared by layout,
signature, descriptor and startup records. No compiler-local type numbers
are used to decide compatibility.
"""
import json
import re
from struct import Struct

HEADER = Struct("<4sIQ")
IDENT = r"[a-zA-Z_][a-zA-Z_0-9]*"
SYMBOL = re.compile(rf"{IDENT}(?:\.{IDENT})+(?:\$[pm]?\d+)?")
SCALARS = {
    "1": ("int", 4), "2": ("bool", 1), "3": ("string", 8), "4": ("char", 4),
    "5": ("void", 0), "6": ("byte", 1), "a": ("sbyte", 1), "b": ("short", 2),
    "c": ("ushort", 2), "d": ("uint", 4), "e": ("ulong", 8), "f": ("long", 8),
    "g": ("float", 4), "h": ("double", 8), "x": ("TextSlice", 8), "y": ("Bytes", 8),
    "A": ("AnyError", 8), "P": ("Pipe", 8), "Y": ("CancellationToken", 8),
    "U": ("UnhandledError", 8), "z": ("never", 0),
}
UNARY = {"v": "Vector", "B": "Box", "o": "Option", "w": "Result", "l": "Iterator",
         "X": "Mutex", "i": "in", "r": "ref", "I": "Slice", "J": "SliceMut",
         "G": "Guard", "N": "pointer", "T": "Task", "H": "Thread", "R": "Root"}
NOMINAL = {"C": "class", "s": "class", "E": "enum", "u": "enum", "n": "interface"}


def require(ok, message):
    if not ok:
        raise ValueError("invalid SLMD " + message)


def words(types, start=0):
    return [dict(offset=start + index * 8, type=t) for index, t in enumerate(types)]


def hidden(parameters):
    args = [dict(kind="descriptor", parameter=p["index"]) for p in parameters]
    for p in parameters:
        args.extend(dict(kind="table", parameter=p["index"], interface=bound)
                    for bound in p["bounds"] if bound.startswith("n"))
    return args


class Reader:
    """Read one prefix-encoded contract. Names, argument lists and tuple
    elements can themselves contain delimiters, so never split on them.
    """
    def __init__(self, text, graph):
        require(isinstance(text, str) and text and text.isascii(), "type or signature")
        self.text, self.graph, self.pos = text, graph, 0

    def take(self, token):
        if self.text.startswith(token, self.pos):
            self.pos += len(token)
            return True
        return False

    def need(self, token):
        require(self.take(token), f"contract {self.text} at {self.pos}, expected {token}")

    def read(self, pattern):
        match = re.compile(pattern).match(self.text, self.pos)
        require(match, f"contract {self.text} at {self.pos}")
        self.pos = match.end()
        return match[0]

    def end(self):
        require(self.pos == len(self.text), f"trailing contract data in {self.text}")

    def sequence(self, depth):
        args = []
        while not self.take("."):
            args.append(self.type(depth + 1))
        return args

    def type(self, depth=0):
        require(depth < 100, "type nesting")
        start = self.pos
        c = self.read(".")
        args = []
        item = dict(size=8, alignment=8, arguments=args, ownership="owned",
                    nullable=c == "o", mutable=c in "8rJ", borrowed=c in "78irIJ")
        if item["borrowed"]:
            item["ownership"] = "exclusive" if item["mutable"] else "shared"
        if c in SCALARS:
            name, size = SCALARS[c]
            item.update(kind="builtin", name=name, size=size, alignment=size or 1)
        elif c == "p":
            item.update(kind="parameter", index=int(self.read("[0-7]")))
        elif c in "789":
            item["kind"] = {"7": "in", "8": "ref", "9": "Vector"}[c]
            args.append(Reader("1", self.graph).type())
        elif c in UNARY:
            item["kind"] = UNARY[c]
            args.append(self.type(depth + 1))
        elif c in "DW":
            item["kind"] = "Dictionary" if c == "D" else "Result"
            args.extend((self.type(depth + 1), self.type(depth + 1)))
        elif c in "tj":
            if c == "j":
                args.append(self.type(depth + 1))
                item.update(kind="function", result=args[0])
            else:
                item["kind"] = "tuple"
            args.extend(self.sequence(depth))
            if c == "j":
                item["parameters"] = args[1:]
            else:
                require(len(args) >= 2, "tuple arity")
                item["fields"] = words(args)
                item["storageSize"] = len(args) * 8
        elif c in NOMINAL:
            identity = self.read(IDENT + "@" + IDENT).replace("@", ".")
            item.update(kind="nominal", identity=identity, declaration=NOMINAL[c])
            if c == "n":
                while self.take("$"):
                    args.append(self.type(depth + 1))
            self.need(".")
            if c in "su":
                args.extend(self.sequence(depth))
                require(args, "empty generic instance")
        else:
            raise ValueError("unknown SLMD type code " + self.text[start:])
        if item["kind"] == "Vector":
            item.update(elementStride=8, storageSize=24, countOffset=0, capacityOffset=8, bufferOffset=16)
        elif item["kind"] == "Dictionary":
            item.update(storageSize=16, entryStride=24, keyOffset=8, valueOffset=16)
        elif item["kind"] == "Result":
            item.update(storageSize=24 if c == "W" else 16, valueOffset=0, errorOffset=8)
            if c == "W":
                item["payloadOffset"] = 16
        elif item["kind"] in ("Option", "Box"):
            item.update(storageSize=16, valueOffset=0)
        code = self.text[start:self.pos]
        self.graph[code] = item
        return code

    def reference(self):
        code = self.type()
        self.end()
        return code

    def parameters(self, count, first=0):
        require(0 <= first <= first + count <= 8, "generic arity")
        params = [dict(index=p, bounds=[]) for p in range(first, first + count)]
        while self.text[self.pos:self.pos+1] in ("K", "Q", "I"):
            kind = self.read(".")
            n = int(self.read("[0-7]")) - first
            require(0 <= n < count, "constraint parameter")
            if kind == "I":
                nested = Reader("n" + self.text[self.pos:], self.graph)
                bound = nested.type()
                self.pos += nested.pos - 1
            else:
                bound = "Clone" if kind == "K" else "Equatable"
            require(bound not in params[n]["bounds"], "duplicate bound")
            params[n]["bounds"].append(bound)
        return params

    def slots(self):
        params = []
        if re.match(r"G[1-4]_", self.text):
            self.need("G")
            params = self.parameters(int(self.read("[1-4]")))
            self.need("_")
        slots = []
        if not self.take("0"):
            while self.pos < len(self.text):
                mut = self.take("$")
                name = self.read(IDENT)
                self.need(".")
                result = self.type()
                self.need("m")
                args = []
                while self.text[self.pos:self.pos+1] not in ("_", "Z"):
                    args.append(self.type())
                own = self.parameters(int(self.read("[1-8]")), len(params)) if self.take("Z") else []
                self.need("_")
                slots.append(dict(index=len(slots), offset=8 * (len(slots) + 1), name=name,
                                  mutable=mut, result=result, parameters=args,
                                  typeParameters=own, hidden=hidden(own)))
        self.end()
        return params, slots

    def nominal(self, name, kind, public):
        item = dict(name=name, kind=kind, public=public, contract=self.text, alignment=8)
        params = []
        if kind == "class":
            fields = []
            if not self.take("0"):
                while self.pos < len(self.text) and self.text[self.pos] != "_":
                    t = self.type()
                    self.need("_F")
                    offset = int(self.read(r"\d+"))
                    require(offset == 8 * len(fields), "field offset in " + name)
                    self.need(".")
                    visible = self.read("[01]") == "1"
                    field = self.read(IDENT)
                    self.need(".")
                    fields.append(dict(name=field, type=t, offset=offset, public=visible))
            flags = ""
            if self.take("_"):
                flags = self.read("T?C?D?L?E?H?")
                if self.take("G"):
                    params = self.parameters(int(self.read("[1-8]")))
                require(flags or params, "class qualifiers")
            extra = hidden(params)
            for i, arg in enumerate(extra):
                word = len(params)-1-i if i < len(params) else i
                arg["offset"] = (len(fields) + word) * 8
            item.update(fields=fields, size=8 * (len(fields) + len(extra) + 1), hidden=extra,
                        traits=[v for k, v in zip("TCDLEH", ("ThreadBound", "Copy", "Drop",
                                                            "Clone", "Equatable", "Hashable")) if k in flags])
        elif kind == "enum":
            self.need("E")
            params = self.parameters(int(self.read("[0-8]")))
            item.update(equatable=self.read("[01]") == "1", hashable=self.read("[01]") == "1")
            variants = []
            while self.take("_V"):
                tag = int(self.read(r"\d+"))
                require(tag == len(variants), "enum discriminant in " + name)
                self.need(".")
                variant = self.read(IDENT)
                self.need(".")
                types = []
                while self.take("$"):
                    types.append(self.type())
                variants.append(dict(name=variant, tag=tag, payload=words(types, 8),
                                     size=8 + 8 * len(types)))
            require(variants, "empty enum")
            boxed = bool(params) or any(v["payload"] for v in variants)
            item.update(variants=variants, tagOffset=0, boxed=boxed, tagSize=8 if boxed else 4,
                        size=max(v["size"] for v in variants) if boxed else 4, alignment=8 if boxed else 4)
        else:
            require(kind == "interface", "nominal kind")
            params, slots = self.slots()
            require(len({s["name"] for s in slots}) == len(slots), "duplicate interface method")
            item.update(slots=slots, size=16, tableSize=8 + len(slots) * 8)
        self.end()
        item.update(parameters=len(params), typeParameters=params)
        for table in ("fields", "variants"):
            entries = item.get(table, [])
            require(len({f["name"] for f in entries}) == len(entries), "duplicate member of " + name)
        return item

    def signature(self, owner):
        if owner is None:
            self.need("g")
            params = self.parameters(int(self.read("[0-8]")))
            self.need("_")
            types = []
            while self.pos < len(self.text):
                types.append(self.type())
            return types, params, None, hidden(params)
        self.need("m")
        types = []
        while self.pos < len(self.text) and self.text[self.pos] != "_":
            types.append(self.type())
        params = [dict(index=p["index"], bounds=p["bounds"][:]) for p in owner["typeParameters"]]
        mutable = static = False
        outer = len(params)
        if self.take("_"):
            mutable, static = self.take("M"), self.take("S")
            for p, more in zip(params, self.parameters(outer)):
                p["bounds"].extend(b for b in more["bounds"] if b not in p["bounds"])
            if self.take("G"):
                params.extend(self.parameters(int(self.read("[1-8]")), outer))
        self.end()
        receiver = dict(identity=owner["name"], mutable=mutable, static=static)
        return types, params, receiver, hidden(params) if static or len(params) > outer else []


def nominal_refs(item):
    refs = [f["type"] for f in item.get("fields", [])]
    for variant in item.get("variants", []):
        refs.extend(f["type"] for f in variant["payload"])
    for slot in item.get("slots", []):
        refs += slot["parameters"] + [slot["result"]] + bounds(slot)
    return refs + bounds(item)


def bounds(item):
    return [b for p in item["typeParameters"] for b in p["bounds"] if b.startswith("n")]


def projection(lines, module, host):
    header = "SLM1 " + host + "-app-x64 stack16 i32 b32 str64 sync " + module
    require(isinstance(lines, list) and lines and lines[0] == header, "profile")
    definitions, imports = {}, {}
    for line in lines[1:]:
        require(isinstance(line, str) and line.isascii() and line.isprintable()
                and line.startswith(("=", "+", "-")), "contract")
        name, value = line[1:].split()
        symbol, _, suffix = name.partition("/")
        require(SYMBOL.fullmatch(symbol) and suffix in ("", "layout", "effect", "shape"), "symbol " + name)
        if line.startswith("="):
            require(bytes.fromhex(value), "empty public declaration")
        elif line[0] == "+":
            require(name not in definitions and name.startswith(module + "."), "definition " + name)
            definitions[name] = value
        else:
            require(imports.setdefault(name, value) == value, "import " + name)
    return definitions, imports


def check_params(graph, refs, count):
    pending = list(refs)
    seen = set()
    while pending:
        code = pending.pop()
        if code not in seen:
            seen.add(code)
            node = graph[code]
            if node["kind"] == "parameter":
                require(node["index"] < count, "unbound type parameter " + code)
            pending.extend(node["arguments"])
    return sorted(graph[code]["index"] for code in seen if graph[code]["kind"] == "parameter")


def fn_record(raw, types, definitions, graph, target):
    name, result = raw["name"], raw["result"]
    owner = None
    if name.count(".") == 2:
        owner = types[name.rsplit(".", 1)[0]]
        require(owner["kind"] == "class", "method owner " + name)
    signature = raw["signature"]
    params, generic, receiver, extra = Reader(signature, graph).signature(owner)
    require(params == raw["parameters"], "signature of " + name)
    Reader(result, graph).reference()
    transfer = raw["transfer"]
    require(type(transfer) is int and 0 <= transfer < (1 << 42) and
            ((transfer >> 26) & 255) < (1 << len(generic)) and
            ((transfer >> 34) & 255) < (1 << len(generic)) and
            (transfer & 255) < (1 << len(generic)) and ((transfer >> 8) & 255) < (1 << len(params)) and
            ((transfer >> 17) & 255) < (1 << len(params)),
            "thread transfer contract of " + name)
    origin = raw["origin"]
    if graph[result]["borrowed"]:
        exclusive = graph[result]["mutable"]
        lenders = [str(i) for i, p in enumerate(params, 1)
                   if graph[p]["borrowed"] and (not exclusive or graph[p]["mutable"])]
        if receiver and not receiver["static"] and (not exclusive or receiver["mutable"]):
            lenders.insert(0, "receiver")
        # A body can use a proper subset. Require receiver first, ascending
        # indices, no duplicates and a unique spelling for the entire set.
        if origin == "all":
            valid = len(lenders) > 1
        else:
            chosen = origin.split(",")
            valid = (chosen == [i for i in lenders if i in chosen]
                     and (len(chosen) == 1 or chosen != lenders))
        require(valid, "returned loan origin of " + name)
    else:
        require(origin == "0", "unexpected loan origin of " + name)
    public, effect = raw["public"], raw["suspends"]
    require(type(public) is bool and type(effect) is bool, "function flags")
    if public and not owner:
        require(definitions.get(name + "/effect") == str(int(effect)), "effect of " + name)
    contract = definitions[name]
    if owner or contract.startswith("g"):
        require(contract == signature + (">" + result if result != "1" else ""), "contract of " + name)
    elif public:
        # Plain reference entries retain the original compact numeric ABI.
        returns = dict(zip("123456789abcdefgh", (1, 2, 3, 4, 5, 6, 51, 52, 9, 14, 15, 16, 17, 18, 13, 19, 50)))
        digits = "".join(params) or "0"
        if not digits.isdigit():
            digits = "x" + digits
        require(not generic and result in returns and contract == digits +
                (">" + str(returns[result]) if result != "1" else ""), "reference contract of " + name)
    entries = ["sl_" + name]
    if public and not owner and not contract.startswith("g"):
        entries += ["sl_ref." + name, "sl_async." + name]
    require(raw["native"] == entries, "entry list of " + name)
    reference = None
    if len(entries) == 3:
        windows = target == "windows-x86_64"
        locations = (["rcx", "rdx", "r8", "r9", "rsp+40"] if windows
                     else ["rdi", "rsi", "rdx", "rcx", "r8"])
        reference = dict(sync=entries[1], asynchronous=entries[2], status="eax",
                         inputs=dict(zip(("call", "slots", "generic", "success", "failure"), locations)),
                         slots=[dict(type=t, offset=i * 8, ownership=graph[t]["ownership"])
                                for i, t in enumerate(params)],
                         successSize=graph[result]["size"], failureSize=8,
                         continuation=["rsp+48", "rsp+56"] if windows else ["rsp+8", "rsp+16"])
    locals_ = raw["locals"]
    for local in locals_:
        require(re.fullmatch(IDENT, local["name"]) and type(local["mutable"]) is bool, "local of " + name)
        Reader(local["type"], graph).reference()
    args = ([dict(kind="receiver" if not receiver["static"] else "reserved")] if receiver else [])
    args += [dict(kind="argument", type=t, index=i) for i, t in enumerate(params)]
    args += extra
    for i, arg in enumerate(args):
        arg["offset"] = (len(args) - i) * 16
    check_params(graph, params + [result] + [local["type"] for local in locals_] +
                 [b for p in generic for b in p["bounds"] if b.startswith("n")], len(generic))
    return dict(name=name, result=result, origin=origin, transfer=transfer, parameters=params, typeParameters=generic,
                receiver=receiver, locals=locals_, public=public, signature=signature, contract=contract,
                native=entries, reference=reference, convention="stack16", slotSize=16, arguments=args, hidden=extra,
                success="rax", failure="runtime", suspends=effect, scheduler="executor" if effect else "plain")


def verify_slots(owner, interface, methods, functions, types, graph, imports):
    """Match a concrete implementation against the instantiated interface.
    Walk type nodes so substitution never rewrites digits in nominal names.
    """
    target = graph[interface]["identity"]
    arguments = graph[interface]["arguments"]
    formal = graph
    if target in types:
        declaration = types[target]
    else:
        formal = {}
        declaration = Reader(imports[target + "/layout"], formal).nominal(target, "interface", True)
    require(len(arguments) == declaration["parameters"], "interface arity " + interface)

    outer = types[owner]["parameters"]

    def matches(expected, actual):
        left, right = formal[expected], graph[actual]
        if left["kind"] == "parameter":
            index = left["index"]
            if index < len(arguments):
                return arguments[index] == actual
            # Method parameters follow the interface's parameters at the call
            # site and the class's parameters in the implementation.
            return right["kind"] == "parameter" and right["index"] == outer + index - len(arguments)
        return (all(left.get(k) == right.get(k) for k in ("kind", "identity", "name", "declaration"))
                and len(left["arguments"]) == len(right["arguments"])
                and all(matches(a, b) for a, b in zip(left["arguments"], right["arguments"])))

    def same_bounds(expected, actual):
        if len(expected) != len(actual):
            return False
        for p, q in zip(expected, actual):
            remaining = q["bounds"][:]
            if len(p["bounds"]) != len(remaining):
                return False
            for a in p["bounds"]:
                for b in remaining:
                    nominal = a.startswith("n") and b.startswith("n")
                    if (matches(a, b) if nominal else a == b):
                        remaining.remove(b)
                        break
                else:
                    return False
        return True

    slots = declaration["slots"]
    require(len(slots) == len(methods), "conformance slot count")
    for slot, method in zip(slots, methods):
        require(method.split("$")[0] == owner + "." + slot["name"], "conformance order")
        function = functions[method]
        receiver = function["receiver"]
        require(not receiver["static"] and receiver["mutable"] == slot["mutable"]
                and function["typeParameters"][:outer] == types[owner]["typeParameters"]
                and same_bounds(slot["typeParameters"], function["typeParameters"][outer:])
                and len(function["parameters"]) == len(slot["parameters"])
                and all(matches(a, b) for a, b in zip(slot["parameters"], function["parameters"]))
                and matches(slot["result"], function["result"]), "conformance of " + method)


def type_graph(record):
    return resolve(record)["typeGraph"]


def resolve(record):
    """Reconstruct all derived fields. A reader verifies the original tables
    against this result, including nested arguments and concrete slot order.
    """
    module = record["module"]
    definitions, imports = projection(record["contracts"], module, record["target"].split("-")[0])
    graph, types, functions, data, conformances, descriptors = {}, {}, {}, [], [], []
    for table in ("types", "functions", "data"):
        names = set()
        for raw in record[table]:
            name = raw["name"]
            require(SYMBOL.fullmatch(name) and name.startswith(module + ".") and name not in names,
                    "duplicate or invalid identity " + name)
            names.add(name)
    for raw in record["types"]:
        name, layout = raw["name"], raw["contract"]
        public = name + "/layout" in definitions
        if public:
            require(layout == definitions[name + "/layout"], "layout for " + name)
        types[name] = Reader(layout, graph).nominal(name, raw["kind"], public)
    for name in definitions:
        if name.endswith("/layout"):
            require(name[:-7] in types, "missing layout " + name)
    for t in types.values():
        if t["kind"] == "interface":
            for slot in t["slots"]:
                check_params(graph, slot["parameters"] + [slot["result"]] + bounds(slot),
                             t["parameters"] + len(slot["typeParameters"]))
        else:
            check_params(graph, nominal_refs(t), t["parameters"])
    for raw in record["functions"]:
        functions[raw["name"]] = fn_record(raw, types, definitions, graph, record["target"])
    for raw in record["data"]:
        name, t, native = raw["name"], raw["type"], raw["native"]
        Reader(t, graph).reference()
        check_params(graph, [t], 0)
        public = name in definitions
        if public:
            require(definitions[name] == "s" + t and native == "sl_" + name, "data contract " + name)
        elif native:
            require(re.fullmatch(r"sl_" + module + r"\.g\d+", native), "data symbol " + name)
        data.append(dict(name=name, type=t, public=public, native=native))
    symbols = set(functions) | {item["name"] for item in data if item["public"]}
    require({key for key in definitions if "/" not in key} == symbols, "missing symbol record")
    descriptor_symbols = set()
    descriptor_types = set()
    for raw in record["descriptors"]:
        t, native = raw["type"], raw["native"]
        Reader(t, graph).reference()
        template = check_params(graph, [t], 8)
        require(re.fullmatch("sl_desc_[0-9]+", native), "descriptor symbol")
        require(t not in descriptor_types and native not in descriptor_symbols, "duplicate descriptor")
        descriptor_types.add(t)
        descriptor_symbols.add(native)
        entries = raw["entries"]
        require(set(entries) == {"drop", "clone", "equality"} and
                re.fullmatch(r"sl_(?:nothing|unsharer|unerrorer|glue_\d+)", entries["drop"]) and
                (entries["clone"] is None or re.fullmatch(r"sl_(?:nothing|keeper|clone_\d+)", entries["clone"])) and
                entries["equality"] in (None, native.replace("desc", "eqfn")), "descriptor entries")
        descriptors.append(dict(type=t, native=native, entries=entries, size=40, alignment=8,
                                context=[dict(parameter=i, offset=-8 * (i + 1)) for i in template],
                                operations=dict(drop=0, clone=8, equality=16, name=24, identity=32)))
    for raw in record["conformances"]:
        owner, interface, methods = raw["type"], raw["interface"], raw["slots"]
        Reader(interface, graph).reference()
        require(types[owner]["kind"] == "class" and graph[interface].get("declaration") == "interface",
                "conformance of " + owner)
        require(not any(c["type"] == owner and c["interface"] == interface for c in conformances),
                "duplicate conformance")
        check_params(graph, [interface], types[owner]["parameters"])
        verify_slots(owner, interface, methods, functions, types, graph, imports)
        conformances.append(dict(type=owner, interface=interface, slots=methods,
                                 typeParameters=types[owner]["typeParameters"],
                                 effects=[functions[m]["suspends"] for m in methods]))
    for code, node in graph.items():
        if node["kind"] != "nominal":
            continue
        name = node["identity"]
        target = types.get(name)
        if target is None:
            require(name + "/layout" in imports, "unresolved type " + name)
            target = Reader(imports[name + "/layout"], {}).nominal(name, node["declaration"], True)
        require(node["declaration"] == target["kind"], "nominal kind for " + name)
        require(len(node["arguments"]) == target["parameters"], "generic arity for " + name)
        node["storageSize"] = target["size"]
        if node["declaration"] == "enum" and not target["boxed"]:
            node.update(size=4, alignment=4)
    return dict(types=list(types.values()), functions=list(functions.values()), data=data,
                conformances=conformances, descriptors=descriptors, typeGraph=graph,
                imports=[dict(name=s, contract=c) for s, c in sorted(imports.items())])


def shapes(record, available=None):
    """Finite, stable, per-export projections of reachable nominal graphs.
    References stop at qualified identities. Sorting the visited definitions
    removes traversal order while retaining layout and argument order.
    """
    graph = record["typeGraph"]
    types = {item["name"]: item for item in record["types"]}
    external = {i["name"][:-7]: i["contract"] for i in record["imports"] if i["name"].endswith("/layout")}
    if available is None:
        available = {i["name"]: i["contract"] for i in record["imports"] if i["name"].endswith("/shape")}
    implementations = {}
    for c in record["conformances"]:
        implementations.setdefault(c["type"], []).append(c)
    out = {}

    def export(name, signature, refs, roots=()):
        pending = list(refs)
        queue = list(roots)
        seen, layouts = set(), {}
        while pending or queue:
            if pending:
                code = pending.pop()
                if code in seen:
                    continue
                seen.add(code)
                node = graph[code]
                pending.extend(node["arguments"])
                if "identity" in node:
                    queue.append(node["identity"])
                continue
            key = queue.pop()
            if key in layouts:
                continue
            if key in external:
                # Merge the provider's closed set of nominal definitions.
                # During binding a sibling can still be awaiting its inputs.
                shape = available.get(key + "/shape")
                if shape is None:
                    continue
                version, signature, *members = shape.split("|")
                require(version == "stack16-4" and signature == "layout", "layout projection of " + key)
                for member in members:
                    identity, value = member.split("=", 1)
                    require(SYMBOL.fullmatch(identity) and layouts.setdefault(identity, value) == value,
                            "conflicting layout of " + identity)
                require(layouts.get(key, "").split(":")[1:2] == [external[key]], "imported layout of " + key)
                continue
            item = types[key]
            layouts[key] = item["kind"] + ":" + item["contract"]
            pending.extend(nominal_refs(item))
            for c in sorted(implementations.get(key, []), key=lambda c: c["interface"]):
                pending.append(c["interface"])
                layouts[key] += ":" + c["interface"] + ":" + ":".join(
                    m + "=" + str(int(e)) for m, e in zip(c["slots"], c["effects"]))
        parts = ["stack16-4", signature] + [k + "=" + layouts[k] for k in sorted(layouts)]
        out[name + "/shape"] = "|".join(parts)

    for item in types.values():
        if item["public"]:
            export(item["name"], "layout", [], [item["name"]])
    for fn in record["functions"]:
        if fn["public"]:
            signature = ":".join((fn["signature"], fn["result"], fn["origin"],
                                  str(int(fn["suspends"])), str(len(fn["native"])), str(fn["transfer"])))
            export(fn["name"], signature, fn["parameters"] + [fn["result"]] + bounds(fn),
                   [fn["receiver"]["identity"]] if fn["receiver"] else [])
    for value in record["data"]:
        if value["public"]:
            export(value["name"], value["type"], [value["type"]])
    return out


def transfer_mask(words):
    """Join the two bounded compiler words into one public effect mask."""
    require(len(words) in (1, 2), "transfer word count")
    low = int(words[0])
    high = int(words[1]) if len(words) == 2 else 0
    require(0 <= low < 1 << 26 and 0 <= high < 1 << 16, "transfer word")
    return low | high << 26


def unit(host, package, assembly, contracts):
    """Build one record from resolved compiler output and object contracts."""
    module = contracts[0].split()[-1]
    definitions, _ = projection(contracts, module, host)
    code = assembly.decode("ascii").splitlines()
    operations = {}
    for line in code:
        if line.startswith("sl_desc_"):
            symbol, _, words = line.partition(": dq ")
            drop, clone, equality, label, identity = words.split(",")
            require(label == ".name" and identity == ".identity" and symbol not in operations, "descriptor definition")
            operations[symbol] = dict(drop=drop, clone=None if clone == "0" else clone,
                                      equality=None if equality == "0" else equality)
    public = {line[9:] for line in code if line.startswith("; public ")}
    reference = {line.split()[1] for line in code if line.startswith("sl_reference_enter ")}
    types, functions, data, conformances, descriptors = {}, [], [], [], []
    locals_by_node, effects, signatures, transfers, declarations = {}, {}, {}, {}, []
    for line in code:
        if not line.startswith("; md "):
            continue
        key, name, *args = line[5:].split()
        identity = module + "." + name
        if key in ("class", "enum", "interface"):
            require(identity not in types, "duplicate type " + identity)
            types[identity] = dict(name=identity, kind=key, contract=args[0])
        elif key == "data":
            value, index, stored = args
            native = "sl_" + module + ".g" + index if stored == "1" else None
            if identity in public:
                native = "sl_" + identity
            data.append(dict(name=identity, type=value, native=native))
        elif key == "implements":
            conformances.append(dict(type=identity, interface=args[0], slots=args[1:]))
        elif key == "descriptor":
            descriptors.append(dict(type=name, native=args[0], entries=operations.pop(args[0])))
        elif key == "local":
            locals_by_node.setdefault(name, []).append(
                dict(name=args[0], type=args[1], mutable=args[2] == "1"))
        elif key == "transfer":
            transfers[name] = transfer_mask(args)
        elif key == "effect":
            effects[name] = args[0] == "1"
        elif key == "signature":
            signatures[name] = args[0]
        elif key == "function":
            declarations.append((name, args))
        else:
            raise ValueError("unknown SLMD declaration " + key)
    require(not operations, "missing descriptor record")
    for symbol, layout in definitions.items():
        if symbol.endswith("/layout") and symbol[:-7] not in types:
            kind = "enum" if re.match(r"E\d{3}_V", layout) else "interface"
            types[symbol[:-7]] = dict(name=symbol[:-7], kind=kind, contract=layout)
    for name, args in declarations:
        node, result, origin, *params = args
        entries = ["sl_" + name]
        if name in reference:
            entries.extend(("sl_ref." + name, "sl_async." + name))
        functions.append(dict(name=name, public=name in public, native=entries, result=result,
                              signature=signatures[node], parameters=params, locals=locals_by_node.get(node, []),
                              origin=origin, transfer=transfers.get(node, 0), suspends=effects[node]))
    record = dict(target=host + "-x86_64", abi="slurb-stack16-" + host + "-4",
                  package=package, module=module, types=list(types.values()), functions=functions,
                  data=data, conformances=conformances, descriptors=descriptors, contracts=list(contracts))
    record.update(resolve(record))
    record["contracts"].extend("+" + name + " " + value for name, value in sorted(shapes(record).items()))
    return record


def required_shapes(record):
    return {item["name"].partition("/")[0] + "/shape" for item in record["imports"]
            if not item["name"].endswith("/shape") and item["name"] not in ("Console.Print", "Platform.Abort")}


def bind(records, providers):
    """Pin the exact representation dependencies of each imported symbol."""
    available = {}
    for record in providers + records:
        for name, contract in shapes(record).items():
            require(name not in available, "duplicate provider of " + name)
            available[name] = contract
    # Each pass can add only reachable nominal identities. Recursive and
    # mutually dependent modules converge once no new layout is reached.
    while True:
        changed = False
        for record in records:
            for name, value in shapes(record, available).items():
                if available[name] != value:
                    changed = True
                    available[name] = value
        if not changed:
            break
    for record in records:
        for i, line in enumerate(record["contracts"]):
            if line.startswith("+") and line.split()[0].endswith("/shape"):
                symbol = line[1:].split()[0]
                record["contracts"][i] = "+" + symbol + " " + available[symbol]
        for name in sorted(required_shapes(record)):
            require(name in available, "missing typed provider of " + name)
            record["contracts"].append("-" + name + " " + available[name])
            record["imports"].append(dict(name=name, contract=available[name]))
        record["imports"].sort(key=lambda item: item["name"])


def validate(record, host):
    try:
        require(isinstance(record, dict) and record.get("target") == host + "-x86_64" and
                record.get("abi") == "slurb-stack16-" + host + "-4", "target or ABI")
        require(re.fullmatch(IDENT, record["module"]) and isinstance(record["package"], str)
                and record["package"], "unit identity")
        for table in ("types", "functions", "data", "conformances", "descriptors", "imports"):
            require(isinstance(record[table], list) and all(isinstance(x, dict) for x in record[table]),
                    "table " + table)
        derived = resolve(record)
        for key, expected in derived.items():
            require(json.dumps(record[key], sort_keys=True, allow_nan=False) ==
                    json.dumps(expected, sort_keys=True, allow_nan=False), "inconsistent " + key)
        definitions, imports = projection(record["contracts"], record["module"], host)
        required = required_shapes(record)
        require({key for key in imports if key.endswith("/shape")} == required
                and all(imports[key].startswith("stack16-4|") for key in required),
                "missing or invalid typed import")
        require({k: v for k, v in definitions.items() if k.endswith("/shape")} == shapes(record),
                "structural contracts for " + record["module"])
    except (TypeError, IndexError, KeyError, AttributeError, RecursionError) as exc:
        raise ValueError("invalid SLMD unit or unresolved reference") from exc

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
        try:
            record = json.loads(blob[start:end].decode("utf-8"), object_pairs_hook=unique,
                                parse_constant=lambda _: require(False, "JSON numeric constant"))
        except RecursionError as exc:
            raise ValueError("invalid SLMD nesting") from exc
        validate(record, host)
        if record["module"] in units:
            raise ValueError("duplicate SLMD unit")
        units[record["module"]] = record
    if not units:
        raise ValueError("missing SLMD metadata")
    # Sibling imports must still agree when reading a previously linked
    # image. External imports are checked against resident dependencies.
    projections = {name: projection(unit["contracts"], name, host) for name, unit in units.items()}
    for _, imports in projections.values():
        for key, expected in imports.items():
            module = key.partition(".")[0]
            if module in projections:
                require(projections[module][0].get(key) == expected, "provider contract of " + key)
    return units
