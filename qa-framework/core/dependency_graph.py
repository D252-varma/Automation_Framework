import json
from pathlib import Path
from typing import Any, Dict, List

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("dependency_graph")


class DependencyGraph:
    """Dependency Graph for Generated Artifacts (changes2.md "Missing Enterprise Features").

    Answers "what depends on this file, and what does it depend on" for a feature's generated
    artifacts, combining two sources of truth:
      1. The static pipeline chain (requirement analysis -> business flow -> element repository ->
         page objects -> test script -> test data), inferred from the same file-naming
         conventions orchestrator.py itself writes to for every UI feature.
      2. Real, runtime-observed test -> [page object, element repository file] edges recorded by
         Smart Rerun (core/impact_analyzer.py's test_dependency_map.json) — what a test actually
         loaded when it ran, not just what the naming convention implies.

    Output: a JSON node/edge graph plus a Mermaid diagram under
    artifacts/ui/dependency_graph/, so "what breaks if I touch this file" doesn't have to be
    worked out by hand.
    """

    _root_dir = Path(__file__).parent.parent

    @classmethod
    def build_for_feature(cls, feature: str) -> Dict[str, Any]:
        nodes: Dict[str, Dict[str, Any]] = {}
        edges: List[Dict[str, str]] = []

        def add_node(rel_path: str, kind: str) -> str:
            if rel_path not in nodes:
                nodes[rel_path] = {
                    "id": rel_path,
                    "kind": kind,
                    "exists": (cls._root_dir / rel_path).exists(),
                }
            return rel_path

        def add_edge(src: str, dst: str, kind: str = "produces") -> None:
            edge = {"from": src, "to": dst, "kind": kind}
            if edge not in edges:
                edges.append(edge)

        req = add_node(f"artifacts/ui/requirement_analysis/requirement_analysis_{feature}.md", "requirement_analysis")
        biz = add_node(f"artifacts/ui/business_flow/business_flow_{feature}.md", "business_flow")
        repo = add_node(f"element_repository/{feature}.json", "element_repository")
        page_gen = add_node(f"pages/{feature}_generated.py", "page_object_generated")
        page_custom = add_node(f"pages/{feature}_custom.py", "page_object_custom")
        page_main = add_node(f"pages/{feature}_page.py", "page_object_main")
        script = add_node(f"tests/ui/test_{feature}.py", "test_script")
        data = add_node(f"test_data/test_data_{feature}.json", "test_data")

        add_edge(req, biz)
        add_edge(biz, repo)
        add_edge(repo, page_gen)
        add_edge(page_gen, page_custom)
        add_edge(page_custom, page_main)
        add_edge(page_main, script)
        add_edge(repo, script)  # the generated test script also loads the repository directly via BasePage
        add_edge(data, script)

        # Runtime-observed edges: actual test -> dependency-file links recorded by Smart Rerun,
        # scoped to this feature's own test script so a shared page object used by multiple
        # features doesn't pull in unrelated tests.
        try:
            from core.impact_analyzer import ImpactAnalyzer
            dep_map = ImpactAnalyzer.load_dependency_map()
        except Exception as e:
            logger.warning(f"Failed to load Smart Rerun dependency map for graph building: {e}")
            dep_map = {}

        for test_nodeid, entry in dep_map.items():
            script_rel = entry.get("script")
            if script_rel != script:
                continue
            add_node(test_nodeid, "test_case")
            add_edge(script, test_nodeid, kind="executes")
            for dep_file in entry.get("dependency_files", []) or []:
                kind = "element_repository" if dep_file.startswith("element_repository/") else "page_object_generated"
                add_node(dep_file, kind)
                add_edge(test_nodeid, dep_file, kind="loads_at_runtime")

        return {"feature": feature, "nodes": list(nodes.values()), "edges": edges}

    @classmethod
    def _to_mermaid(cls, graph: Dict[str, Any]) -> str:
        lines = ["```mermaid", "graph TD"]
        safe_ids = {}
        for i, node in enumerate(graph["nodes"]):
            safe_ids[node["id"]] = f"n{i}"
            label = node["id"].split("/")[-1]
            marker = "" if node["exists"] else ":::missing"
            lines.append(f'    {safe_ids[node["id"]]}["{label}"]{marker}')
        for edge in graph["edges"]:
            src = safe_ids.get(edge["from"])
            dst = safe_ids.get(edge["to"])
            if src and dst:
                lines.append(f'    {src} -->|{edge["kind"]}| {dst}')
        lines.append("    classDef missing stroke:#c00,stroke-dasharray: 5 5")
        lines.append("```")
        return "\n".join(lines)

    @classmethod
    def write_artifacts(cls, feature: str, dest_dir: Path) -> List[str]:
        graph = cls.build_for_feature(feature)
        dest_dir.mkdir(parents=True, exist_ok=True)

        json_path = dest_dir / f"dependency_graph_{feature}.json"
        json_path.write_text(json.dumps(graph, indent=2), encoding="utf-8")

        missing = [n["id"] for n in graph["nodes"] if not n["exists"]]
        md_lines = [
            f"# Dependency Graph: {feature}",
            "",
            f"{len(graph['nodes'])} artifacts, {len(graph['edges'])} dependency edges.",
            "",
        ]
        if missing:
            md_lines += [
                "## ⚠️ Missing Artifacts",
                "",
                "Referenced by the pipeline chain but not currently present on disk:",
                "",
            ] + [f"- `{m}`" for m in missing] + [""]
        md_lines.append(cls._to_mermaid(graph))
        md_path = dest_dir / f"dependency_graph_{feature}.md"
        md_path.write_text("\n".join(md_lines), encoding="utf-8")

        root_resolved = cls._root_dir.resolve()
        try:
            return [
                str(json_path.resolve().relative_to(root_resolved)),
                str(md_path.resolve().relative_to(root_resolved)),
            ]
        except ValueError:
            # dest_dir was outside the framework root (e.g. an absolute path elsewhere) — fall
            # back to absolute paths rather than raising, since the artifacts were still written.
            return [str(json_path.resolve()), str(md_path.resolve())]

    @classmethod
    def find_dependents(cls, feature: str, target_rel_path: str) -> List[str]:
        """Reverse lookup: everything that (directly) depends on target_rel_path in this
        feature's graph — e.g. "if I touch element_repository/X.json, what else moves?"."""
        graph = cls.build_for_feature(feature)
        return [e["to"] for e in graph["edges"] if e["from"] == target_rel_path]
