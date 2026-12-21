#!/usr/bin/env python3
"""
Build the OncoTree criterion of the catalogue from the OncoTree tree.

    python3 scripts/generate-oncotree-criteria.py --write
    npx prettier --write src/config/catalogue-test.json

For now only the test catalogue contains the criterion; pass --catalogue
src/config/catalogue.json to add it to the production catalogue after acceptance.

The tree is read from scripts/data/oncotree_tree.csv (override with --tree). It is exported
from the PoDeSt database (table "nctPot_diagnoses".oncotree: OncoTree 2021-11-02 plus the
custom nodes marked MASTER in the column "version"), e.g. in psql:

    \copy (SELECT "code", "text", "breadcrumb" FROM "nctPot_diagnoses"."oncotree"
            ORDER BY "breadcrumb") TO 'scripts/data/oncotree_tree.csv' CSV HEADER

The CSV has the columns code, text, breadcrumb. The breadcrumb is the path
from the root to the node joined by ">" (e.g. SOLID>SOFT_TISSUE>LIPO>DDLS); the parent of
a node is its breadcrumb without the last element.
"""
import argparse
import csv
import json
import sys
from pathlib import Path


MAX_GROUP_SIZE = 400
CRITERION_KEY = "oncotree"
AFTER_KEY = "morphology"
INFO = (
    "Die OncoTree-Klassifikation (MSK) ist hierarchisch. Die Auswahl eines Eintrags "
    "mit % schließt alle Untergruppen ein, z.B. SOFT_TISSUE% sucht nach allen "
    "Weichteiltumoren."
)


def read_tree(path):
    nodes = {}
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            nodes[row["breadcrumb"]] = {
                "code": row["code"],
                "text": row["text"],
                "breadcrumb": row["breadcrumb"],
                "children": [],
            }
    roots = []
    for crumb, node in sorted(nodes.items()):
        parent = crumb.rsplit(">", 1)[0] if ">" in crumb else None
        if parent is None:
            roots.append(node)
        elif parent in nodes:
            nodes[parent]["children"].append(node)
        else:
            sys.exit(f"parent of {crumb} is not in the tree")
    codes = [n["code"] for n in nodes.values()]
    if len(codes) != len(set(codes)):
        sys.exit("OncoTree codes are not unique")
    return roots, len(nodes)


def descendants(node):
    for child in node["children"]:
        yield child
        yield from descendants(child)


def description(node):
    parents = node["breadcrumb"].split(">")[:-1]
    return f'{node["text"]} ({" > ".join(parents)})' if parents else node["text"]


def criteria(roots):
    """One entry per node, in tree order, all on the top level (see docstring)."""
    entries = []

    def visit(node):
        code = node["code"]
        size = 1 + len(list(descendants(node)))
        if size > MAX_GROUP_SIZE:
            print(f"skipped {code}%: {size} codes (limit {MAX_GROUP_SIZE})")
        elif not node["children"]:
            entries.append({"key": code, "name": code, "description": description(node)})
        else:
            hidden = [{"visible": False, "key": n["code"], "name": n["code"], "description": ""}
                      for n in [node, *descendants(node)]]
            entries.append({"key": f"{code}%", "name": f"{code}%", "description": description(node),
                            "subgroup": hidden})
        for child in node["children"]:
            visit(child)

    for root in roots:
        visit(root)
    return entries


def find_group(node, key):
    if isinstance(node, dict):
        for child in node.get("childCategories", []):
            if child.get("key") == key:
                return node.get("childCategories")
            found = find_group(child, key)
            if found is not None:
                return found
    elif isinstance(node, list):
        for item in node:
            found = find_group(item, key)
            if found is not None:
                return found
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tree", default=str(Path(__file__).parent / "data" / "oncotree_tree.csv"),
                   help="CSV with code, text, breadcrumb (default: scripts/data/oncotree_tree.csv)")
    p.add_argument("--catalogue", default="src/config/catalogue-test.json")
    p.add_argument("--write", action="store_true", help="write the catalogue (default: only print a summary)")
    args = p.parse_args()

    roots, count = read_tree(args.tree)
    entry = {
        "key": CRITERION_KEY,
        "name": "OncoTree",
        "fieldType": "autocomplete",
        "type": "EQUALS",
        "infoButtonText": [INFO],
        "criteria": criteria(roots),
    }

    path = Path(args.catalogue)
    catalogue = json.loads(path.read_text(encoding="utf-8"))
    siblings = find_group(catalogue, AFTER_KEY)
    if siblings is None:
        sys.exit(f"criterion {AFTER_KEY} not found in {path}")
    siblings[:] = [s for s in siblings if s.get("key") != CRITERION_KEY]
    index = next(i for i, s in enumerate(siblings) if s.get("key") == AFTER_KEY)
    siblings.insert(index + 1, entry)

    print(f"{count} OncoTree nodes, {len(roots)} roots")
    if args.write:
        path.write_text(json.dumps(catalogue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"written {path}")


if __name__ == "__main__":
    main()
