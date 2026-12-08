#!/usr/bin/env python3
import argparse
import ipaddress
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

from update_rules import DOMAIN, DOMAIN_RULES, ROOT, covers, parse_rules

ALIASES = {
    "DOMAIN": "HOST",
    "DOMAIN-SUFFIX": "HOST-SUFFIX",
    "DOMAIN-KEYWORD": "HOST-KEYWORD",
    "IP-CIDR6": "IP6-CIDR",
}
NETWORK_RULES = {"IP-CIDR", "IP6-CIDR"}


def normalize(text, domain_only=False):
    rules = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";", "//")):
            continue
        fields = [field.strip() for field in re.split(r"\s+(?://|#)", line, maxsplit=1)[0].split(",")]
        if len(fields) < 2:
            raise ValueError(f"规则缺少域名或地址 {line!r}")
        kind = ALIASES.get(fields[0].upper(), fields[0].upper())
        value = fields[1].lower().rstrip(".")
        if domain_only and kind not in DOMAIN_RULES:
            continue
        if kind in DOMAIN_RULES:
            single_label_suffix = kind == "HOST-SUFFIX" and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", value)
            if not DOMAIN.fullmatch(value) and not single_label_suffix:
                raise ValueError(f"无效域名 {line!r}")
        elif kind in NETWORK_RULES:
            network = ipaddress.ip_network(value, strict=False)
            if network.version != (4 if kind == "IP-CIDR" else 6):
                raise ValueError(f"规则类型与地址版本不符 {line!r}")
            value = str(network)
        elif kind != "HOST-KEYWORD" or not value:
            raise ValueError(f"不支持的规则 {line!r}")
        rules.add((kind, value))
    return rules


def download(source, source_dir):
    try:
        if source_dir:
            text = (source_dir / source["file"]).read_text(encoding="utf-8-sig")
        else:
            request = Request(source["url"], headers={"User-Agent": "AiAccelerate-RuleUpdater/1.0"})
            with urlopen(request, timeout=20) as response:
                text = response.read().decode("utf-8-sig")
        rules = normalize(text, source.get("domain_only", False))
        if not rules:
            raise ValueError("有效规则为空")
        return rules
    except (OSError, ValueError) as error:
        raise ValueError(f"{source['file']}：{error}") from error


def main():
    parser = argparse.ArgumentParser(description="更新 QX 国内直连、全球加速和 Google 服务订阅")
    parser.add_argument("--dry-run", action="store_true", help="预览统计，跳过文件写入")
    parser.add_argument("--source-dir", type=Path, help="从本地规则快照读取")
    args = parser.parse_args()
    config = json.loads((ROOT / "network-sources.json").read_text(encoding="utf-8"))
    destination = ROOT / "rules"
    with ThreadPoolExecutor(max_workers=6) as executor:
        pending = {
            name: [executor.submit(download, source, args.source_dir) for source in group["sources"]]
            for name, group in config.items()
        }
        generated = {
            name: set().union(*(task.result() for task in tasks))
            for name, tasks in pending.items()
        }

    ai_rules = set()
    for name in ("openai", "anthropic", "google-ai", "ai-other"):
        ai_file = destination / f"{name}.list"
        rules, _ = parse_rules(ai_file.read_text(encoding="utf-8").splitlines())
        if not rules:
            raise ValueError(f"{ai_file.name} 为空，请先运行 update_rules.py")
        ai_rules.update(rules)

    for name, rules in generated.items():
        settings = config[name]
        rules.update(normalize("\n".join(settings.get("add", []))))
        excluded = {("HOST-SUFFIX", domain) for domain in settings.get("exclude_suffixes", [])}
        if excluded:
            hosted = {rule for rule in rules if any(covers(suffix, rule) for suffix in excluded)}
            rules.difference_update(hosted)
            print(f"{name} 跳过共享托管域名规则 {len(hosted)} 条")
        covered = {rule for rule in rules if rule[0] in DOMAIN_RULES and any(covers(ai, rule) for ai in ai_rules)}
        rules.difference_update(covered)
        print(f"{name} 跳过已由 AI 专用组覆盖的规则 {len(covered)} 条")
        if not rules:
            raise ValueError(f"{name} 的结果为空，保留原产物")

    domestic_overrides = generated["domestic"] & generated["global"]
    generated["global"].difference_update(domestic_overrides)
    if domestic_overrides:
        print(f"global 对相同匹配项保留国内直连策略 {len(domestic_overrides)} 条")

    changes = {}
    for name, rules in generated.items():
        policy = config[name]["policy"]
        lines = [
            f"{kind},{value},{policy}" + (",no-resolve" if kind in NETWORK_RULES else "")
            for kind, value in sorted(rules)
        ]
        path = destination / f"{name}.list"
        previous = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        print(f"{path.name} 共 {len(lines)} 条，新增 {len(set(lines) - set(previous))}，删除 {len(set(previous) - set(lines))}")
        if lines != previous:
            changes[path] = "\n".join(lines) + "\n"
    if changes and not args.dry_run:
        with TemporaryDirectory(dir=destination) as staging:
            for path, content in changes.items():
                (Path(staging) / path.name).write_text(content, encoding="utf-8")
            for path in changes:
                (Path(staging) / path.name).replace(path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(str(error))
