#!/usr/bin/env python3
"""Build files.json, graph.json, and search.json for the UPSC reader."""

import datetime as dt
import json
import os
import posixpath
import re
import sys

FILE_EXT_RE = re.compile(r"\.(md|png|jpe?g|webp|gif|svg|avif)$", re.I)
IMAGE_EXT_RE = re.compile(r"\.(png|jpe?g|webp|gif|svg|avif)$", re.I)
SKIP_DIRS = {".git", ".github", "skills", "scripts", "node_modules"}

WIKILINK_RE = re.compile(r"(!?)\[\[([^\[\]\n]+?)\]\]")
MDLINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
INLINE_TAG_RE = re.compile(r"(?:^|[\s,(])#([A-Za-z][A-Za-z0-9_/-]{0,40})(?=$|[\s,.;:!?)\]])")


def collect_files(root_dir: str) -> list[str]:
    files: list[str] = []
    for root, dirs, filenames in os.walk(root_dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(filenames):
            if FILE_EXT_RE.search(fn):
                rel = os.path.relpath(os.path.join(root, fn), root_dir).replace(os.sep, "/")
                files.append(rel)
    return files


def strip_code(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`\n]+`", "", text)
    return text


def parse_frontmatter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---"):
        return {}, raw
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", raw, flags=re.S)
    if not m:
        return {}, raw
    fm_text = m.group(1)
    body = raw[m.end():]
    meta: dict = {"tags": []}
    lines = fm_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m_kv = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if m_kv:
            key = m_kv.group(1).strip().lower()
            val = m_kv.group(2).strip()
            if key == "tags":
                if val.startswith("[") and val.endswith("]"):
                    items = [x.strip().strip("'\"") for x in val[1:-1].split(",")]
                    meta["tags"].extend(x.lstrip("#") for x in items if x)
                elif val:
                    items = [x.strip().strip("'\"") for x in re.split(r"[,\s]+", val)]
                    meta["tags"].extend(x.lstrip("#") for x in items if x)
                else:
                    i += 1
                    while i < len(lines) and re.match(r"^\s*-\s+(.+)$", lines[i]):
                        item = re.match(r"^\s*-\s+(.+)$", lines[i]).group(1).strip().strip("'\"")
                        if item:
                            meta["tags"].append(item.lstrip("#"))
                        i += 1
                    continue
            else:
                meta[key] = val.strip("'\"")
        i += 1
    return meta, body


def nice_title_from_path(rel_path: str) -> str:
    name = posixpath.basename(rel_path)
    stem = re.sub(r"\.[^.]+$", "", name)
    m = re.match(r"^(\d{4}-\d{2}-\d{2})_(.+?)_(\d+)$", stem)
    if m:
        return m.group(2).replace("-", " ").capitalize()
    return stem.replace("_", " ").replace("-", " ")


def extract_title(body: str, meta: dict, rel_path: str) -> str:
    if meta.get("title"):
        return str(meta["title"]).strip()
    for line in body.splitlines():
        m = re.match(r"^\s*#\s+(.+?)\s*$", line)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip()
    return nice_title_from_path(rel_path)


def extract_group(rel_path: str) -> str:
    parts = rel_path.split("/")
    return parts[0] if len(parts) > 1 else "root"


def build_resolution_maps(all_files: list[str]) -> tuple[set[str], dict[str, str], dict[str, list[str]]]:
    file_set = set(all_files)
    lower_map: dict[str, str] = {}
    stem_map: dict[str, list[str]] = {}
    for path in all_files:
        lower_map[path.lower()] = path
        no_ext = re.sub(r"\.md$", "", path, flags=re.I)
        lower_map[no_ext.lower()] = path
        base = posixpath.basename(path).lower()
        base_no_ext = posixpath.basename(no_ext).lower()
        stem_map.setdefault(base, []).append(path)
        if base_no_ext != base:
            stem_map.setdefault(base_no_ext, []).append(path)
    return file_set, lower_map, stem_map


def resolve_target(
    raw_target: str,
    source_path: str,
    file_set: set[str],
    lower_map: dict[str, str],
    stem_map: dict[str, list[str]],
) -> str | None:
    target = raw_target.split("|", 1)[0].split("#", 1)[0].strip()
    if not target or re.match(r"^(https?:|mailto:|data:|javascript:)", target, re.I):
        return None
    target = target.lstrip("./")
    if target.startswith("/"):
        target = target.lstrip("/")

    # 1. Exact or lowercase path from repo root
    if target in file_set:
        return target
    if target.lower() in lower_map:
        return lower_map[target.lower()]

    # 2. Relative to current file directory
    src_dir = posixpath.dirname(source_path)
    if src_dir:
        rel_candidate = posixpath.normpath(posixpath.join(src_dir, target))
        if rel_candidate in file_set:
            return rel_candidate
        if rel_candidate.lower() in lower_map:
            return lower_map[rel_candidate.lower()]

    # 3. Suffix / basename match (Obsidian shortest-path resolution)
    target_lower = target.lower()
    if "/" in target_lower:
        matches = [
            p for p in file_set
            if p.lower().endswith("/" + target_lower)
            or re.sub(r"\.md$", "", p, flags=re.I).lower().endswith("/" + target_lower)
        ]
        if len(matches) == 1:
            return matches[0]
        if matches:
            return sorted(matches, key=len)[0]
    else:
        cands = stem_map.get(target_lower, [])
        if len(cands) == 1:
            return cands[0]
        if cands:
            # Prefer same top-level folder, else shortest path
            src_group = extract_group(source_path)
            same_group = [c for c in cands if extract_group(c) == src_group]
            return sorted(same_group or cands, key=len)[0]

    return None


def make_snippet(line: str, max_len: int = 180) -> str:
    s = line.strip()
    s = re.sub(r"^[-*+]\s+", "", s)
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        s = s[: max_len - 1].rstrip() + "…"
    return s


def clean_line_for_search(line: str) -> str:
    s = line.strip()
    if not s or re.fullmatch(r"[-*_]{3,}", s) or re.fullmatch(r"\|[\s:|\-]+\|", s):
        return ""
    if s.startswith("```"):
        return ""
    s = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", s)
    s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = re.sub(r"^>\s*", "", s)
    s = re.sub(r"^[-*+]\s+", "", s)
    s = re.sub(r"^\d+\.\s+", "", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"__(.+?)__", r"\1", s)
    s = re.sub(r"(?<!\w)\*([^*\n]+?)\*(?!\w)", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    if s.startswith("|") and s.endswith("|"):
        s = " · ".join(c.strip() for c in s.strip("|").split("|") if c.strip())
    s = re.sub(r"\s+", " ", s).strip()
    return s


def build_index(root_dir: str) -> tuple[dict, dict, dict]:
    all_files = collect_files(root_dir)
    md_files = [f for f in all_files if f.lower().endswith(".md")]
    file_set, lower_map, stem_map = build_resolution_maps(all_files)

    nodes_map: dict[str, dict] = {}
    aliases: dict[str, str] = {}
    tag_nodes: dict[str, list[str]] = {}
    backlinks: dict[str, list[dict]] = {}
    edges_seen: set[tuple[str, str]] = set()
    edges: list[dict] = []
    search_docs: list[dict] = []

    for path in md_files:
        full_path = os.path.join(root_dir, path)
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()

        meta, body = parse_frontmatter(raw)
        title = extract_title(body, meta, path)
        group = extract_group(path)

        clean_body = strip_code(body)
        tags_set: list[str] = []
        seen_t: set[str] = set()
        for t in meta.get("tags", []):
            tl = t.strip()
            if tl and tl.lower() not in seen_t:
                seen_t.add(tl.lower())
                tags_set.append(tl)
        for line in clean_body.splitlines():
            if re.match(r"^\s*#", line):
                # Skip leading heading hashes; still scan rest of heading line after space
                line_scan = re.sub(r"^\s*#+\s+", "", line)
            else:
                line_scan = line
            for m in INLINE_TAG_RE.finditer(line_scan):
                tag = m.group(1)
                if tag.lower() not in seen_t:
                    seen_t.add(tag.lower())
                    tags_set.append(tag)

        for tag in tags_set:
            tag_nodes.setdefault(tag, []).append(path)

        nodes_map[path] = {
            "id": path,
            "title": title,
            "group": group,
            "tags": tags_set,
            "inCount": 0,
            "outCount": 0,
            "type": "note",
        }

        search_lines = [cl for cl in (clean_line_for_search(ln) for ln in body.splitlines()) if cl]
        search_docs.append({
            "id": path,
            "title": title,
            "tags": tags_set,
            "lines": search_lines,
        })

        # Populate resolution alias hints for frontend
        no_ext = re.sub(r"\.md$", "", path, flags=re.I)
        aliases[path.lower()] = path
        aliases[no_ext.lower()] = path
        base_no_ext = posixpath.basename(no_ext).lower()
        if base_no_ext not in aliases:
            aliases[base_no_ext] = path

    # Second pass: resolve links and build backlinks
    for path in md_files:
        full_path = os.path.join(root_dir, path)
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read()
        _, body = parse_frontmatter(raw)
        clean_body = strip_code(body)

        seen_backlink_from_src: set[str] = set()
        for line in clean_body.splitlines():
            targets: list[str] = []
            for m in WIKILINK_RE.finditer(line):
                is_embed, inner = m.group(1), m.group(2)
                if is_embed and IMAGE_EXT_RE.search(inner.split("|")[0]):
                    continue
                resolved = resolve_target(inner, path, file_set, lower_map, stem_map)
                if resolved and resolved.lower().endswith(".md"):
                    targets.append(resolved)

            for m in MDLINK_RE.finditer(line):
                is_img, href = m.group(1), m.group(3)
                if is_img:
                    continue
                resolved = resolve_target(href, path, file_set, lower_map, stem_map)
                if resolved and resolved.lower().endswith(".md"):
                    targets.append(resolved)

            for target in targets:
                if target == path:
                    continue
                pair = (path, target)
                if pair not in edges_seen:
                    edges_seen.add(pair)
                    edges.append({"source": path, "target": target, "kind": "link"})
                    if path in nodes_map:
                        nodes_map[path]["outCount"] += 1
                    if target in nodes_map:
                        nodes_map[target]["inCount"] += 1

                if target not in seen_backlink_from_src:
                    seen_backlink_from_src.add(target)
                    backlinks.setdefault(target, []).append(
                        {
                            "source": path,
                            "sourceTitle": nodes_map[path]["title"],
                            "snippet": make_snippet(line),
                        }
                    )

    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    files_payload = {"files": all_files}
    graph_payload = {
        "generated_at": now_iso,
        "files": all_files,
        "nodes": list(nodes_map.values()),
        "edges": edges,
        "backlinks": backlinks,
        "tagNodes": {k: sorted(v) for k, v in sorted(tag_nodes.items())},
        "aliases": aliases,
    }
    search_payload = {
        "generated_at": now_iso,
        "docs": search_docs,
    }
    return files_payload, graph_payload, search_payload


def main() -> int:
    root_dir = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.getcwd()
    files_payload, graph_payload, search_payload = build_index(root_dir)

    with open(os.path.join(root_dir, "files.json"), "w", encoding="utf-8") as f:
        json.dump(files_payload, f, indent=2, ensure_ascii=False)

    with open(os.path.join(root_dir, "graph.json"), "w", encoding="utf-8") as f:
        json.dump(graph_payload, f, indent=2, ensure_ascii=False)

    with open(os.path.join(root_dir, "search.json"), "w", encoding="utf-8") as f:
        json.dump(search_payload, f, indent=2, ensure_ascii=False)

    print(
        f"Indexed {len(files_payload['files'])} files, "
        f"{len(graph_payload['nodes'])} notes, "
        f"{len(graph_payload['edges'])} links, "
        f"{len(graph_payload['tagNodes'])} tags, "
        f"{len(search_payload['docs'])} searchable docs"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
