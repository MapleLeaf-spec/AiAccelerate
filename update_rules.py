#!/usr/bin/env python3
import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DOMAIN_RULES = {"HOST", "HOST-SUFFIX"}
OTHER_RULES = {"HOST-KEYWORD", "HOST-WILDCARD", "HOST-REGEX", "IP-CIDR", "IP6-CIDR", "IP-ASN", "USER-AGENT"}
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def parse_rules(lines):
    rules, skipped = set(), set()
    for line in lines:
        line = line.strip()
        if not line or line.startswith(("#", ";", "//")):
            continue
        kind, separator, tail = line.partition(",")
        kind = kind.strip().upper()
        value = tail.partition(",")[0].strip().lower().rstrip(".")
        if separator and value and kind in OTHER_RULES:
            skipped.add((kind, value))
        elif separator and kind in DOMAIN_RULES and DOMAIN.fullmatch(value):
            rules.add((kind, value))
        else:
            raise ValueError(f"无法解析规则 {line!r}")
    return rules, skipped


def read_source(base, name, source_dir):
    try:
        if source_dir:
            content = (source_dir / f"{name}.list").read_text(encoding="utf-8-sig")
        else:
            with urlopen(f"{base}{name}.list", timeout=20) as response:
                content = response.read().decode("utf-8-sig")
        rules, skipped = parse_rules(content.splitlines())
        if not rules:
            raise ValueError("没有有效域名规则")
        return rules, skipped
    except (OSError, ValueError) as error:
        raise ValueError(f"上游 {name}：{error}") from error


def overlaps(left, right):
    left_kind, left_domain = left
    right_kind, right_domain = right
    return (
        left_domain == right_domain
        or (left_kind == "HOST-SUFFIX" and right_domain.endswith(f".{left_domain}"))
        or (right_kind == "HOST-SUFFIX" and left_domain.endswith(f".{right_domain}"))
    )


def covers(parent, child):
    parent_kind, parent_domain = parent
    child_kind, child_domain = child
    return parent == child or (
        parent_kind == "HOST-SUFFIX"
        and (parent_domain == child_domain or child_domain.endswith(f".{parent_domain}"))
    )


def describe(rules):
    return ", ".join(f"{kind}:{value}" for kind, value in sorted(rules))


def generate(config, inputs):
    shared = {("HOST", host) for host in config["shared_hosts"]}
    omitted, _ = parse_rules(config["omit_rules"])
    categories = {}
    for name, settings in config["categories"].items():
        rules = set().union(*(inputs[source][0] for source in settings["sources"]))
        added, skipped = parse_rules(settings.get("add", []))
        if skipped:
            raise ValueError(f"{name} 的手工规则仅支持精确域名和域名后缀")
        rules.update(added)
        removed = {rule for rule in rules if rule in omitted or any(overlaps(rule, item) for item in shared)}
        if removed:
            print(f"{name} 排除共享规则 {describe(removed)}")
        categories[name] = rules - removed

    dedicated = [(name, rules) for name, rules in categories.items() if name != "ai-other"]
    conflicts = {name: set() for name, _ in dedicated}
    for index, (name, rules) in enumerate(dedicated):
        for other_name, other_rules in dedicated[index + 1:]:
            for rule in rules:
                for other_rule in other_rules:
                    if overlaps(rule, other_rule):
                        conflicts[name].add(rule)
                        conflicts[other_name].add(other_rule)
    for name, rules in conflicts.items():
        if rules:
            print(f"{name} 跨组冲突，留待确认 {describe(rules)}")
            categories[name].difference_update(rules)

    reserved = set().union(shared, omitted, *(rules for _, rules in dedicated), *conflicts.values())
    other = categories["ai-other"]
    withheld = {rule for rule in other if any(overlaps(rule, item) for item in reserved)}
    if withheld:
        print(f"ai-other 与专用组或共享域名重叠 {describe(withheld)}")
    other.difference_update(withheld)

    for name, rules in categories.items():
        if not rules:
            raise ValueError(f"{name} 的结果为空，保留原产物")

    published = set().union(*categories.values())
    review = inputs[config["review_source"]][0]
    pending = {rule for rule in review if not any(covers(item, rule) for item in published)}
    print(f"全量源中尚未发布的域名规则 {len(pending)} 条")
    if pending:
        print(describe(pending))
    return categories


def main():
    parser = argparse.ArgumentParser(description="从公开上游生成四份 QX AI 规则")
    parser.add_argument("--dry-run", action="store_true", help="预览差异，跳过文件写入")
    parser.add_argument("--source-dir", type=Path, help="从本地规则快照读取，用于离线复现")
    args = parser.parse_args()
    config = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    sources = {config["review_source"]}
    for settings in config["categories"].values():
        sources.update(settings["sources"])
    with ThreadPoolExecutor(max_workers=8) as pool:
        downloads = {name: pool.submit(read_source, config["upstream"], name, args.source_dir) for name in sorted(sources)}
        inputs = {name: future.result() for name, future in downloads.items()}
    skipped = set().union(*(items for _, items in inputs.values()))
    if skipped:
        print(f"仅生成域名规则，跳过上游的宽泛匹配和网络规则 {describe(skipped)}")
    categories = generate(config, inputs)
    destination = ROOT / "rules"
    changed = {}
    for name, rules in categories.items():
        policy = config["categories"][name]["policy"]
        lines = [f"{kind},{value},{policy}" for kind, value in sorted(rules)]
        path = destination / f"{name}.list"
        previous = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        added, removed = set(lines) - set(previous), set(previous) - set(lines)
        print(f"{path.name} 共 {len(lines)} 条，新增 {len(added)}，删除 {len(removed)}")
        for line in sorted(added):
            print(f"  + {line}")
        for line in sorted(removed):
            print(f"  - {line}")
        if lines != previous:
            changed[path] = "\n".join(lines) + "\n"
    if changed and not args.dry_run:
        destination.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=destination) as staging:
            for path, content in changed.items():
                (Path(staging) / path.name).write_text(content, encoding="utf-8")
            for path in changed:
                (Path(staging) / path.name).replace(path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(str(error))
